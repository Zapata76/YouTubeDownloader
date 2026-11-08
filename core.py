"""Download engine. No GUI dependencies; yt-dlp runs in a cancellable process."""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import unicodedata
from urllib.parse import parse_qs, urlsplit

from authentication import AuthConfig, authentication_error
from catalog import record_download
from transcripts import json3_to_text, select_original


ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
TOOLS = ROOT / "tools"
QUALITY = {
    "Massima qualità (MKV)": ("bv+ba/b", "mkv"),
    "MP4 compatibile (H264 + AAC)": (
        "bv[vcodec^=avc1]+ba[acodec^=mp4a]/b[ext=mp4][vcodec^=avc1][acodec^=mp4a]", "mp4"
    ),
}
AUDIO_QUALITY = {
    "Solo audio (qualità originale)": "best",
    "Solo audio (MP3 320 kbps)": "mp3",
}
DOWNLOAD_CHOICES = (*QUALITY, *AUDIO_QUALITY)


def download_options(quality: str) -> list[str]:
    if quality in AUDIO_QUALITY:
        options = ["--format", "ba", "--extract-audio", "--audio-format", AUDIO_QUALITY[quality]]
        if AUDIO_QUALITY[quality] == "mp3":
            options += ["--audio-quality", "320K"]
        return options
    if quality not in QUALITY:
        raise ValueError("Scegli un formato di download valido.")
    formats, container = QUALITY[quality]
    return ["--format", formats, "--merge-output-format", container, "--remux-video", container]


class Cancelled(Exception):
    pass


class DownloadForbidden(RuntimeError):
    """YouTube rejected the media request even after refreshing its download URLs."""
    pass


def normalize_url(value: str) -> str:
    value = value.strip()
    if "://" not in value:
        value = "https://" + value
    try:
        url = urlsplit(value)
        if url.scheme not in ("http", "https") or url.username or url.password or url.port:
            raise ValueError()
        host = (url.hostname or "").lower()
        parts = url.path.strip("/").split("/")
        if host in ("youtu.be", "www.youtu.be") and len(parts) == 1:
            video_id = parts[0]
        elif host in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"):
            if url.path == "/watch":
                video_id = parse_qs(url.query).get("v", [""])[0]
            elif len(parts) == 2 and parts[0] in ("shorts", "live", "embed"):
                video_id = parts[1]
            else:
                raise ValueError()
        else:
            raise ValueError()
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            raise ValueError()
    except ValueError:
        raise ValueError("Inserisci il link di un singolo video YouTube valido.") from None
    return "https://www.youtube.com/watch?v=" + video_id


def clean_name(value: str, fallback: str = "Video") -> str:
    # Preserve accented letters; remove symbols, emoji, variation selectors and punctuation.
    value = unicodedata.normalize("NFC", value)
    result = []
    for char in value:
        category = unicodedata.category(char)
        if category[0] in ("L", "N"):
            result.append(char)
        elif category == "Mn" and char not in ("\ufe0f", "\ufe0e", "\u20e3"):
            result.append(char)
        elif char.isspace() or category in ("Pd", "Pc"):
            result.append(" ")
    return " ".join("".join(result).split()) or fallback


def filename_stem(info: dict, directory: Path) -> str:
    channel = clean_name(info.get("channel") or info.get("uploader") or "Canale")
    title = clean_name(info.get("title") or "Video")
    # Leave room for extension and a numeric suffix, including on legacy Windows paths.
    budget = min(190, 240 - len(str(directory.resolve())))
    if budget < 35:
        raise ValueError("La cartella ha un percorso troppo lungo. Scegli una cartella più vicina a C:\\.")
    channel = channel[:min(70, budget // 2)].rstrip()
    title = title[:budget - len(channel) - 3].rstrip()
    return f"{channel} - {title}"


def publish_file(source: Path, directory: Path, stem: str) -> Path:
    """Exclusive creation prevents overwriting another video with the same clean name."""
    for number in range(1, 10000):
        suffix = "" if number == 1 else f" {number}"
        target = directory / f"{stem}{suffix}{source.suffix}"
        try:
            # Both paths are on the same volume; Windows rename never replaces a file.
            if os.name == "nt":
                source.rename(target)
            else:
                os.link(source, target)
                source.unlink()
            return target
        except FileExistsError:
            continue
    raise OSError("Troppi file con lo stesso nome nella cartella.")


class Engine:
    def __init__(self, emit=lambda kind, data: None, tools: Path = TOOLS, auth=None):
        self.emit = emit
        self.tools = tools
        self.auth = auth or AuthConfig()
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.process = None

    def check_tools(self):
        missing = [name for name in ("yt-dlp.exe", "ffmpeg.exe", "ffprobe.exe", "deno.exe")
                   if not (self.tools / name).is_file()]
        if missing:
            raise RuntimeError("Componenti mancanti: " + ", ".join(missing) +
                               ". Esegui Prepara app.cmd nella cartella del progetto.")

    def command(self) -> list[str]:
        self.check_tools()
        return [str(self.tools / "yt-dlp.exe"), "--ignore-config", "--no-playlist",
                "--no-colors", "--encoding", "utf-8", "--no-cache-dir",
                "--socket-timeout", "20", "--retries", "3", "--fragment-retries", "3",
                "--abort-on-unavailable-fragments", "--ffmpeg-location", str(self.tools),
                "--js-runtimes", "deno:" + str(self.tools / "deno.exe")]

    def cancel(self):
        self.cancelled.set()
        with self.lock:
            process = self.process
            if process is not None and process.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                   capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
                    if process.poll() is None:
                        process.kill()
                else:
                    process.terminate()

    def run(self, args: list[str], on_line=None, use_auth=True) -> list[str]:
        if not use_auth:
            return self._run(args, on_line)
        if self.cancelled.is_set():
            raise Cancelled()
        with self.auth.arguments() as options:
            return self._run([args[0], *options, *args[1:]], on_line)

    def _run(self, args: list[str], on_line=None) -> list[str]:
        lines = []
        with self.lock:
            if self.cancelled.is_set():
                raise Cancelled()
            process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding="utf-8", errors="replace",
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            self.process = process
        try:
            for line in process.stdout:
                line = line.strip()
                lines.append(line)
                if on_line:
                    on_line(line)
            code = process.wait()
            if self.cancelled.is_set():
                raise Cancelled()
            if code:
                errors = [line for line in lines if "ERROR:" in line]
                detail = "\n".join(errors or lines[-6:])
                access_error = authentication_error(detail)
                if access_error:
                    raise access_error
                raise RuntimeError(detail or f"Download interrotto (codice {code}).")
            return lines
        finally:
            if process.poll() is None:
                self.cancel()
                process.wait()
            process.stdout.close()
            with self.lock:
                self.process = None

    def inspect(self, url: str) -> dict:
        self.emit("status", "Lettura delle informazioni del video…")
        lines = self.run(self.command() + ["--dump-single-json", "--skip-download", "--", normalize_url(url)])
        for line in reversed(lines):
            if line.startswith("{"):
                info = json.loads(line)
                if info.get("is_live") or info.get("live_status") == "is_upcoming":
                    raise ValueError("Questo video è in diretta o deve ancora iniziare. Riprova quando sarà terminato.")
                return info
        raise RuntimeError("YouTube non ha restituito le informazioni del video.")

    def transcript(self, url: str, directory: Path, info=None, video_path=None) -> Path:
        url = normalize_url(url)
        info = self.inspect(url) if info is None else info
        selected = select_original(info)
        if selected is None:
            raise ValueError('Trascrizione nella lingua originale non disponibile o lingua non identificabile. Nessuna traduzione scaricata.')
        language, source, track = selected
        if not re.fullmatch(r'[A-Za-z0-9-]+', language):
            raise ValueError('Codice lingua della trascrizione non valido.')
        directory = directory.expanduser().resolve()
        directory.mkdir(parents=True, exist_ok=True)
        stem = video_path.stem if video_path is not None else filename_stem(info, directory)
        self.emit('status', f'Download della trascrizione originale ({language.removesuffix("-orig")})…')
        with tempfile.TemporaryDirectory(prefix='.yt-transcript-', dir=directory) as temp:
            temporary = Path(temp)
            # Freeze the selected, untranslated URL; re-extraction could select a translation.
            selected_info = dict(info)
            selected_info['subtitles'] = {language: [track]}
            selected_info['automatic_captions'] = {}
            selected_info.pop('requested_subtitles', None)
            metadata = temporary / 'info.json'
            metadata.write_text(json.dumps(selected_info), encoding='utf-8')
            self.run(self.command() + [
                '--skip-download', '--no-simulate', '--write-subs', '--no-write-auto-subs',
                '--sub-langs', re.escape(language), '--sub-format', 'json3',
                '--output', str(temporary / 'transcript.%(ext)s'), '--load-info-json', str(metadata),
            ])
            if self.cancelled.is_set():
                raise Cancelled()
            captions = temporary / f'transcript.{language}.json3'
            text = json3_to_text(json.loads(captions.read_text(encoding='utf-8-sig')))
            staged = temporary / 'transcript.txt'
            staged.write_text(text, encoding='utf-8-sig')
            if video_path is None:
                result = publish_file(staged, directory, stem)
            else:
                result = directory / f'{stem}.txt'
                if os.name == 'nt':
                    staged.rename(result)
                else:
                    os.link(staged, result)
                    staged.unlink()
        origin = 'fornita dall’autore' if source == 'manual' else 'automatica di YouTube'
        self.emit('transcript_done', {'path': str(result), 'language': language.removesuffix('-orig'), 'source': origin})
        return result

    def download(self, url: str, directory: Path, quality: str, include_transcript=True) -> Path:
        download_options(quality)  # Validate before making any network requests.
        url = normalize_url(url)
        info = self.inspect(url)
        directory = directory.expanduser().resolve()
        directory.mkdir(parents=True, exist_ok=True)
        stem = filename_stem(info, directory)
        self.emit("video", {"title": info.get("title", "Video"),
                            "channel": info.get("channel") or info.get("uploader", "Canale"),
                            "filename": stem})
        self.emit("status", "Preparazione del download…")
        for attempt in range(2):
            if self.cancelled.is_set():
                raise Cancelled()
            try:
                result = self._download_media(url, directory, stem, quality)
                break
            except RuntimeError as error:
                if not re.search(r'\bHTTP(?: Error)? 403\b', str(error), re.IGNORECASE):
                    raise
                if self.cancelled.is_set():
                    raise Cancelled() from error
                if attempt:
                    raise DownloadForbidden(
                        'YouTube ha rifiutato il download (HTTP 403) anche dopo un nuovo tentativo.\n\n'
                        'Può essere un blocco temporaneo o un problema del motore con i collegamenti '
                        'forniti da YouTube. Riprova più tardi e verifica che il video si riproduca nel browser. '
                        'Se richiede un account, seleziona la sessione corretta in «Accesso YouTube».\n\n'
                        'Nessun file incompleto è stato aggiunto al catalogo.'
                    ) from error
                # A new yt-dlp invocation re-extracts URLs, preserving format and explicit auth.
                self.emit('warning', 'YouTube ha risposto HTTP 403. Nuovo tentativo con collegamenti aggiornati…')
                self.emit('status', 'Rinnovo dei collegamenti YouTube e nuovo tentativo di download…')
        transcript_warning = None
        if include_transcript:
            try:
                self.transcript(url, directory, info=info, video_path=result)
            except Cancelled:
                transcript_warning = 'File salvato. Download della trascrizione annullato.'
            except (OSError, ValueError, RuntimeError) as error:
                transcript_warning = f'File salvato. Trascrizione non scaricata: {error}'
        try:
            catalog = record_download(directory, info, url)
        except (OSError, ValueError, csv.Error) as error:
            self.emit("done", str(result))
            self.emit("catalog_error", f"Il file è stato salvato in {result}, ma la tabella non è stata aggiornata.\n\n"
                      f"Dettaglio: {error}\n\nControlla che catalogo.csv non sia aperto in Excel e che la cartella sia scrivibile.")
        else:
            self.emit("log", f"Tabella aggiornata: {catalog}")
            self.emit("done", str(result))
        if transcript_warning:
            self.emit('transcript_warning', transcript_warning)
        return result

    def _download_media(self, url: str, directory: Path, stem: str, quality: str) -> Path:
        options = download_options(quality)
        audio_only = quality in AUDIO_QUALITY
        # Temporary files stay on the destination volume and are cleaned on failure/cancel.
        with tempfile.TemporaryDirectory(prefix=".yt-download-", dir=directory) as temp:
            temp_path = Path(temp)
            completed = []

            def on_line(line):
                if line.startswith("PROGRESS:"):
                    try:
                        self.emit("progress", json.loads(line[len("PROGRESS:"):]))
                    except (ValueError, TypeError):
                        pass
                elif line.startswith("FILE:"):
                    completed.append(Path(json.loads(line[len("FILE:"):])))
                elif line.startswith("POST:"):
                    status = ("Conversione dell’audio in MP3…" if AUDIO_QUALITY.get(quality) == "mp3"
                              else "Preparazione del file audio…") if audio_only else "Unione di video e audio, senza ricompressione…"
                    self.emit("status", status)
                elif line.startswith("WARNING:"):
                    self.emit("warning", line)

            self.run(self.command() + options + [
                "--no-mtime", "--newline", "--progress",
                "--progress-delta", "0.4", "--progress-template", "download:PROGRESS:%(progress)j",
                "--progress-template", "postprocess:POST:%(progress.status)s",
                "--print", "after_move:FILE:%(filepath)j", "--no-simulate",
                "--output", str(temp_path / "media.%(ext)s"), "--", url,
            ], on_line)
            if self.cancelled.is_set():
                raise Cancelled()
            if not completed:
                raise RuntimeError("Il download non ha prodotto un file completo.")
            source = completed[-1].resolve()
            if source.parent != temp_path.resolve() or not source.is_file() or source.stat().st_size == 0:
                raise RuntimeError("Il file scaricato non è valido.")
            return publish_file(source, directory, stem)

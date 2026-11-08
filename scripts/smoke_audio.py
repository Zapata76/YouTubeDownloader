"""Verify audio selection, real postprocessing and transcripts using local media only."""
import csv
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core import AUDIO_QUALITY, Engine, TOOLS


def run(*args):
    return subprocess.check_output([str(arg) for arg in args], stderr=subprocess.PIPE, text=True)


def main():
    requests = []

    class Handler(SimpleHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            super().do_GET()

        def log_message(self, *args):
            pass

    scratch = ROOT / '.test-output'
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='audio-smoke-', dir=scratch) as temporary:
        folder = Path(temporary)
        original = folder / 'best.webm'
        run(TOOLS / 'ffmpeg.exe', '-hide_banner', '-loglevel', 'error',
            '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2',
            '-c:a', 'libopus', '-b:a', '160k', original)
        captions = folder / 'captions.json3'
        captions.write_text(json.dumps({'events': [{'tStartMs': 0, 'segs': [{'utf8': 'Testo originale.'}]}]}), encoding='utf-8')
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(folder)))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f'http://127.0.0.1:{server.server_port}'
            info = {
                'id': 'fh1Sj_zsSnI', 'title': 'Audio locale!', 'channel': 'Canale test',
                'extractor': 'generic', 'extractor_key': 'Generic', 'language': 'it',
                'webpage_url': 'https://www.youtube.com/watch?v=fh1Sj_zsSnI',
                'formats': [
                    {'format_id': 'video', 'url': base + '/video-must-not-be-requested.mp4',
                     'ext': 'mp4', 'vcodec': 'avc1', 'acodec': 'none', 'height': 1080},
                    {'format_id': 'audio', 'url': base + '/best.webm', 'ext': 'webm',
                     'vcodec': 'none', 'acodec': 'opus', 'abr': 160,
                     'language': 'it', 'language_preference': 10},
                ],
                'subtitles': {'it': [{'url': base + '/captions.json3', 'ext': 'json3'}]},
                'automatic_captions': {},
            }
            metadata = folder / 'info.json'
            metadata.write_text(json.dumps(info), encoding='utf-8')

            class LocalEngine(Engine):
                def inspect(self, url):
                    return info

                def run(self, args, on_line=None, use_auth=True):
                    if '--' in args:
                        args = args[:args.index('--')] + ['--load-info-json', str(metadata)]
                    return super().run(args, on_line, use_auth)

            def packet_hashes(path):
                packets = json.loads(run(TOOLS / 'ffprobe.exe', '-v', 'error', '-show_packets',
                                         '-show_data_hash', 'sha256', '-show_entries',
                                         'packet=data_hash', '-of', 'json', path))['packets']
                # Container-specific padding/side data may change during remuxing.
                return [packet['data_hash'] for packet in packets]

            for choice, codec in AUDIO_QUALITY.items():
                events = []
                engine = LocalEngine(lambda kind, data: events.append((kind, data)))
                destination = folder / codec
                result = engine.download(info['webpage_url'], destination, choice)
                probe = json.loads(run(TOOLS / 'ffprobe.exe', '-v', 'error', '-show_streams', '-of', 'json', result))
                streams = probe['streams']
                assert len(streams) == 1 and streams[0]['codec_type'] == 'audio', probe
                assert streams[0]['codec_name'] == ('mp3' if codec == 'mp3' else 'opus'), probe
                if codec == 'mp3':
                    assert int(streams[0]['bit_rate']) == 320000, probe
                else:
                    assert packet_hashes(original) == packet_hashes(result), 'Audio was recompressed'
                assert result.with_suffix('.txt').read_text(encoding='utf-8-sig') == 'Testo originale.\n'
                with (destination / 'catalogo.csv').open(encoding='utf-8-sig', newline='') as table:
                    assert len(list(csv.DictReader(table, delimiter=';'))) == 1
                assert not any(kind in ('transcript_warning', 'catalog_error') for kind, _ in events), events
                assert len(list(destination.iterdir())) == 3
                print(f'{codec}: audio only, codec verified, transcript and catalog OK', flush=True)
            assert not any('video-must-not' in path for path in requests), requests
            assert requests.count('/best.webm') == 2, requests
            print('Only audio and captions requested; original audio packets preserved.')
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == '__main__':
    main()

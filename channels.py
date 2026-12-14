"""Read channel listings without fetching media or inspecting each video separately."""
import csv
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
from urllib.parse import quote, unquote, urlsplit

from catalog import CATALOG_NAME
from core import normalize_url


def channel_url(text):
    text = text.strip()
    if not text or len(text.splitlines()) != 1:
        return None
    try:
        u = urlsplit(text if '://' in text else 'https://' + text)
        if (u.scheme not in ('http', 'https') or u.netloc.lower() not in
                ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com')):
            return None
        path = unquote(u.path).strip('/')
    except ValueError:
        return None
    match = re.fullmatch(r'(@[\w.\-·]+|(?:user|c)/[\w.\-·]+|channel/UC[\w-]{22})'
                         r'(?:/(videos|shorts|streams|featured))?', path)
    if not match:
        return None
    tab = match[2]
    suffix = '/' + tab if tab and tab != 'featured' else ''
    return 'https://www.youtube.com/' + quote(match[1], safe='/@') + suffix


@dataclass(frozen=True)
class Video:
    url: str
    title: str
    channel: str
    kind: str
    published: date | None
    duration: int | None


def listing(engine, url, localized, report):
    args = engine.command()
    args.remove('--no-playlist')
    args += ['--flat-playlist', '--skip-download', '--lazy-playlist',
             '--extractor-args', 'youtubetab:approximate_date',
             '--print', '%(.{id,title,duration,upload_date,live_status,availability,channel,'
                        'playlist_id,playlist_channel,playlist_webpage_url,url})j']
    if localized:
        args += ['--extractor-args', 'youtube:lang=it']
    rows = {}

    def on_line(line):
        if line.startswith('{'):
            row = json.loads(line)
            key = row.get('id', '')
            if key and re.fullmatch(r'[A-Za-z0-9_-]{11}', key):
                rows[key] = row
                if len(rows) % 25 == 0:
                    report(len(rows))

    engine.run(args + ['--', url], on_line=on_line)
    return rows


def read_channel(engine, address, report):
    url = channel_url(address)
    if not url:
        raise ValueError('Link del canale non valido.')
    report('Lettura del canale…')
    rows = listing(engine, url, True, lambda n: report(f'Lettura del canale · {n} contenuti'))
    if not rows:
        raise ValueError('Nessun video disponibile per questo canale.')
    # The Shorts tab often omits dates and durations. Join by ID only, never
    # expand a requested tab with unrelated items from the uploads playlist.
    uploads = {}
    notice = ''
    channel_id = next((r['playlist_id'] for r in rows.values()
                       if re.fullmatch(r'UC[A-Za-z0-9_-]{22}', r.get('playlist_id') or '')), None)
    if channel_id and any(not r.get('duration') or not r.get('upload_date') for r in rows.values()):
        report(f'{len(rows)} contenuti · Recupero date e durate…')
        try:
            uploads = listing(engine, 'https://www.youtube.com/playlist?list=UU' + channel_id[2:],
                              False, lambda n: report(f'Recupero date e durate · {n} contenuti letti'))
        except RuntimeError as exc:
            notice = 'Dati parziali. Alcune date o durate non sono disponibili.'
            engine.emit('warning', f'{notice} {exc}')
    videos = []
    for key, row in rows.items():
        extra = uploads.get(key, {})
        if any(r.get('live_status') in ('is_live', 'is_upcoming') or
               r.get('availability') == 'private' for r in (row, extra)):
            continue
        tab = (row.get('playlist_webpage_url') or url).rstrip('/').split('/')[-1]
        if tab == 'shorts' or '/shorts/' in (row.get('url') or ''):
            kind = 'Shorts'
        elif tab == 'streams' or row.get('live_status') == 'was_live':
            kind = 'Dirette concluse'
        else:
            kind = 'Video'
        try:
            published = datetime.strptime(extra.get('upload_date') or row.get('upload_date') or '', '%Y%m%d').date()
        except ValueError:
            published = None
        duration = row.get('duration') or extra.get('duration')
        videos.append(Video(normalize_url('youtu.be/' + key), row.get('title') or extra.get('title') or key,
                            (row.get('playlist_channel') or row.get('channel') or extra.get('channel') or address).strip(),
                            kind, published, int(duration) if duration else None))
    if not videos:
        raise ValueError('Nessun video disponibile. Le dirette in corso o programmate sono escluse.')
    # Upload order breaks ties when YouTube rounds several dates to the same day.
    rank = {key: i for i, key in enumerate(uploads)}
    videos.sort(key=lambda v: (-((v.published or date.min).toordinal()), rank.get(v.url[-11:], len(rank))))
    return videos, notice


def catalog_urls(folder):
    try:
        with (Path(folder) / CATALOG_NAME).open(encoding='utf-8-sig', newline='') as source:
            reader = csv.DictReader(source, delimiter=';', strict=True)
            if reader.fieldnames and 'URL' not in reader.fieldnames:
                raise ValueError('Colonna URL mancante.')
            return {normalize_url(row['URL']) for row in reader if row.get('URL')}
    except FileNotFoundError:
        return set()


PERIODS = {'Qualsiasi data': None, 'Ultimi 7 giorni': 7, 'Ultimi 30 giorni': 30,
           'Ultimi 90 giorni': 90, 'Ultimi 180 giorni': 180, 'Ultimi 365 giorni': 365}


def filtered(videos, kind, period, minimum, maximum, title, excluded, today=None):
    if any(v.strip() and not re.fullmatch('[0-9]{1,6}', v.strip()) for v in (minimum, maximum)):
        raise ValueError('Inserisci la durata in minuti interi, oppure lascia il campo vuoto.')
    low = int(minimum.strip() or 0) * 60
    high = int(maximum) * 60 if maximum.strip() else None
    if high is not None and low > high:
        raise ValueError('La durata massima deve essere almeno pari alla minima.')
    days = PERIODS[period]
    since = (today or date.today()) - timedelta(days=days - 1) if days else None
    query = title.strip().casefold()
    matches = []
    unknown = 0
    for v in videos:
        if v.url in excluded or (kind != 'Tutti' and v.kind != kind) or query not in v.title.casefold():
            continue
        if (since and not v.published) or ((low or high is not None) and v.duration is None):
            unknown += 1
            continue
        if since and v.published < since:
            continue
        if v.duration is not None and (v.duration < low or (high is not None and v.duration > high)):
            continue
        matches.append(v)
    return matches, unknown

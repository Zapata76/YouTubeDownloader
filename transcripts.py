"""Select an untranslated YouTube caption track and render its JSON3 as plain text."""
from urllib.parse import parse_qs, urlsplit


def _language(code):
    return code.removesuffix('-orig').replace('_', '-').lower()


def select_original(info):
    """Return (language, source, track), or None when the original is uncertain."""
    candidates = {'manual': {}, 'automatic': {}}
    for source, field in (('manual', 'subtitles'), ('automatic', 'automatic_captions')):
        for code, tracks in (info.get(field) or {}).items():
            if code == 'live_chat':
                continue
            for track in tracks:
                query = parse_qs(urlsplit(track.get('url', '')).query, keep_blank_values=True)
                if track.get('ext') != 'json3' or not track.get('url') or 'tlang' in query:
                    continue
                # A translated track must never masquerade as the source language.
                actual = query.get('lang', [None])[-1]
                if actual and _language(actual) != _language(code):
                    continue
                candidates[source].setdefault(code, track)

    automatic = candidates['automatic']
    originals = {_language(code) for code in automatic if code.endswith('-orig')}
    # YouTube can expose ASR captions labelled "-orig" for automatic dubs too.
    # yt-dlp marks the actual original audio with language_preference=10;
    # 5 means only the default playback language, which may be a dub.
    audio_originals = {_language(fmt['language']) for fmt in (info.get('formats') or [])
                       if fmt.get('language') and fmt.get('language_preference') == 10
                       and fmt.get('acodec') != 'none'}
    if len(audio_originals) == 1:
        original = audio_originals.pop()
    elif audio_originals:
        return None
    elif len(originals) == 1:
        original = originals.pop()
    elif originals:
        return None
    else:
        # Untranslated ASR URLs also identify the source language on older extractors.
        asr_languages = {_language(code) for code, track in automatic.items()
                         if parse_qs(urlsplit(track['url']).query).get('kind') == ['asr']}
        if len(asr_languages) == 1:
            original = asr_languages.pop()
        elif asr_languages:
            return None
        else:
            original = _language(info.get('language') or '')
    if not original or original == 'und':
        return None

    for source in ('manual', 'automatic'):
        tracks = candidates[source]
        exact = [code for code in tracks if _language(code) == original]
        matches = exact or [code for code in tracks
                            if _language(code).split('-')[0] == original.split('-')[0]]
        # Different regional tracks are ambiguous; do not choose an arbitrary one.
        if len({_language(code) for code in matches}) > 1:
            continue
        if matches:
            code = next((code for code in matches if code.endswith('-orig')), matches[0])
            return code, source, tracks[code]
    return None


def json3_to_text(data):
    if not isinstance(data, dict) or not isinstance(data.get('events'), list):
        raise ValueError('La trascrizione ricevuta non ha un formato valido.')
    lines = []
    seen = set()
    for event in data['events']:
        text = ''.join(segment.get('utf8', '') for segment in event.get('segs', []))
        text = ' '.join(text.split())
        if not text:
            continue
        # Only remove exact duplicate events, never repetitions spoken at different times.
        key = (event.get('tStartMs'), event.get('dDurationMs'), text)
        if key in seen:
            continue
        seen.add(key)
        lines.append(text)
    if not lines:
        raise ValueError('YouTube ha restituito una trascrizione vuota.')
    return '\n'.join(lines) + '\n'

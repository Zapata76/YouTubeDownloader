import json
from pathlib import Path
import tempfile
import unittest

from core import Cancelled, Engine, QUALITY
from transcripts import json3_to_text, select_original


def track(lang, translated=None, automatic=True):
    url = f'https://www.youtube.com/api/timedtext?lang={lang}'
    if automatic:
        url += '&kind=asr'
    if translated is not None:
        url += '&tlang=' + translated
    return {'ext': 'json3', 'url': url}


def metadata():
    return {'id': 'fh1Sj_zsSnI', 'channel': 'Canale', 'title': 'Titolo!', 'language': 'it',
            'automatic_captions': {'en': [track('it', 'en')], 'it-orig': [track('it')]}}


class SelectionTests(unittest.TestCase):
    def test_original_audio_resolves_captions_from_automatic_dubs(self):
        # Regression: DQm4Zn4ArSo exposes both en-US-orig and it-orig.
        for selected_language in ('it', 'en-US'):
            with self.subTest(selected_language=selected_language):
                info = {'language': selected_language, 'formats': [
                    {'language': 'en-US', 'language_preference': 5, 'acodec': 'opus'},
                    {'language': 'it', 'language_preference': 10, 'acodec': 'mp4a.40.2'},
                ], 'automatic_captions': {
                    'en-US-orig': [track('en-US')],
                    'it': [track('en-US', 'it')],
                    'it-orig': [track('it')],
                }}
                language, source, selected = select_original(info)
                self.assertEqual((language, source), ('it-orig', 'automatic'))
                self.assertEqual(selected, track('it'))

    def test_default_audio_does_not_resolve_ambiguous_originals(self):
        info = {'language': 'en', 'formats': [
            {'language': 'en', 'language_preference': 5, 'acodec': 'opus'},
        ], 'automatic_captions': {'en-orig': [track('en')], 'it-orig': [track('it')]}}
        self.assertIsNone(select_original(info))

    def test_dubbed_caption_is_not_a_fallback_for_missing_original_caption(self):
        info = {'formats': [{'language': 'it', 'language_preference': 10, 'acodec': 'opus'}],
                'automatic_captions': {'en-orig': [track('en')]}}
        self.assertIsNone(select_original(info))

    def test_original_audio_keeps_manual_captions_preferred(self):
        info = {'formats': [{'language': 'it', 'language_preference': 10, 'acodec': 'opus'}],
                'automatic_captions': {'en-orig': [track('en')], 'it-orig': [track('it')]},
                'subtitles': {'it': [track('it', automatic=False)]}}
        self.assertEqual(select_original(info)[:2], ('it', 'manual'))

    def test_conflicting_original_audio_markers_are_not_guessed(self):
        info = {'formats': [
            {'language': 'it', 'language_preference': 10, 'acodec': 'opus'},
            {'language': 'en', 'language_preference': 10, 'acodec': 'opus'},
        ], 'automatic_captions': {'it-orig': [track('it')]}}
        self.assertIsNone(select_original(info))

    def test_original_wins_over_translation_and_dubbed_audio(self):
        info = metadata()
        info['language'] = 'en'
        language, source, selected = select_original(info)
        self.assertEqual((language, source), ('it-orig', 'automatic'))
        self.assertNotIn('tlang', selected['url'])

    def test_manual_original_preferred_over_automatic(self):
        info = metadata()
        info['subtitles'] = {'it': [track('it', automatic=False)], 'en': [track('en', automatic=False)]}
        self.assertEqual(select_original(info)[:2], ('it', 'manual'))

    def test_translated_tracks_alone_are_rejected(self):
        info = {'language': 'it', 'automatic_captions': {'it': [track('en', 'it')]}}
        self.assertIsNone(select_original(info))
        info['automatic_captions'] = {'it-orig': [track('it', 'it')]}
        self.assertIsNone(select_original(info))

    def test_old_extractor_can_identify_untranslated_asr(self):
        info = {'automatic_captions': {'en': [track('en')], 'it': [track('en', 'it')]}}
        self.assertEqual(select_original(info)[:2], ('en', 'automatic'))

    def test_unknown_original_and_multiple_originals_are_not_guessed(self):
        self.assertIsNone(select_original({'subtitles': {'it': [track('it', automatic=False)]}}))
        self.assertIsNone(select_original({'automatic_captions': {
            'it-orig': [track('it')], 'en-orig': [track('en')]}}))

    def test_manual_original_with_language_metadata(self):
        info = {'language': 'it-IT', 'subtitles': {'it': [track('it', automatic=False)]}}
        self.assertEqual(select_original(info)[:2], ('it', 'manual'))

    def test_language_code_cannot_hide_a_different_source(self):
        info = {'language': 'it', 'subtitles': {'it': [track('en', automatic=False)]}}
        self.assertIsNone(select_original(info))


class TextTests(unittest.TestCase):
    def test_json3_preserves_words_and_repeated_speech_without_timestamps(self):
        event = {'tStartMs': 1000, 'dDurationMs': 300, 'segs': [{'utf8': 'Caffè, '}, {'utf8': 'sì sì!'}]}
        data = {'events': [{'wpWinPosId': 1}, event, dict(event),
                           {'tStartMs': 2000, 'segs': [{'utf8': 'Caffè, sì sì!'}]},
                           {'tStartMs': 3000, 'segs': [{'utf8': '\n'}]}]}
        self.assertEqual(json3_to_text(data), 'Caffè, sì sì!\nCaffè, sì sì!\n')

    def test_empty_or_unexpected_payload_fails(self):
        for data in ({'events': []}, {}, [], {'events': [{'segs': [{'utf8': '  '}]}]}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                json3_to_text(data)


class FakeEngine(Engine):
    def __init__(self, info=None, failure=None):
        self.events = []
        super().__init__(lambda kind, data: self.events.append((kind, data)))
        self.info = metadata() if info is None else info
        self.failure = failure
        self.calls = []

    def inspect(self, url):
        return self.info

    def command(self):
        return ['yt-dlp.exe']

    def run(self, args, on_line=None):
        self.calls.append(args)
        if '--load-info-json' in args:
            if self.failure:
                raise self.failure
            saved = json.loads(Path(args[args.index('--load-info-json') + 1]).read_text(encoding='utf-8'))
            assert not saved['automatic_captions']
            assert len(saved['subtitles']) == 1
            language, tracks = next(iter(saved['subtitles'].items()))
            assert 'tlang' not in tracks[0]['url']
            output = Path(args[args.index('--output') + 1].replace('%(ext)s', language + '.json3'))
            output.write_text(json.dumps({'events': [{'tStartMs': 0, 'segs': [{'utf8': 'Testo originale.'}]}]}), encoding='utf-8')
        else:
            output = Path(args[args.index('--output') + 1].replace('%(ext)s', 'mkv'))
            output.write_bytes(b'video completato')
            on_line('FILE:' + json.dumps(str(output)))
        return []


class TranscriptIntegrationTests(unittest.TestCase):
    url = 'https://www.youtube.com/watch?v=fh1Sj_zsSnI'

    def test_video_text_and_catalog_complete_with_matching_collision_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            old = directory / 'Canale - Titolo.mkv'
            old.write_bytes(b'video precedente')
            engine = FakeEngine()
            video = engine.download(self.url, directory, next(iter(QUALITY)))
            self.assertEqual(video.name, 'Canale - Titolo 2.mkv')
            self.assertEqual(video.with_suffix('.txt').read_text(encoding='utf-8-sig'), 'Testo originale.\n')
            self.assertTrue((directory / 'catalogo.csv').exists())
            self.assertEqual(old.read_bytes(), b'video precedente')
            self.assertFalse(any(path.name.startswith('.') for path in directory.iterdir()))

    def test_standalone_does_not_download_video_or_overwrite_existing_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            engine = FakeEngine()
            first = engine.transcript(self.url, directory)
            second = engine.transcript(self.url, directory)
            self.assertNotEqual(first, second)
            self.assertEqual(len(list(directory.iterdir())), 2)
            self.assertTrue(all('--skip-download' in call for call in engine.calls))

    def test_absent_or_failed_transcript_keeps_video_and_catalog(self):
        variants = (FakeEngine(info={'channel': 'Canale', 'title': 'Titolo'}),
                    FakeEngine(failure=RuntimeError('HTTP 429')), FakeEngine(failure=Cancelled()))
        for engine in variants:
            with self.subTest(failure=engine.failure), tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                video = engine.download(self.url, directory, next(iter(QUALITY)))
                self.assertTrue(video.is_file())
                self.assertTrue((directory / 'catalogo.csv').is_file())
                self.assertFalse(video.with_suffix('.txt').exists())
                self.assertEqual(engine.events[-1][0], 'transcript_warning')

    def test_disabled_option_does_not_fetch_transcript(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = FakeEngine()
            video = engine.download(self.url, Path(tmp), next(iter(QUALITY)), include_transcript=False)
            self.assertFalse(video.with_suffix('.txt').exists())
            self.assertFalse(any('--load-info-json' in call for call in engine.calls))

    def test_existing_text_is_not_replaced_by_video_companion(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            text = directory / 'Canale - Titolo.txt'
            text.write_text('Testo precedente', encoding='utf-8')
            engine = FakeEngine()
            video = engine.download(self.url, directory, next(iter(QUALITY)))
            self.assertTrue(video.exists())
            self.assertEqual(text.read_text(encoding='utf-8'), 'Testo precedente')
            self.assertEqual(engine.events[-1][0], 'transcript_warning')

import json
from pathlib import Path
import csv
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from core import AUDIO_QUALITY, Cancelled, Engine, QUALITY, clean_name, filename_stem, normalize_url, publish_file
from catalog import CATALOG_NAME


class UrlTests(unittest.TestCase):
    def test_supported_links_select_only_one_video(self):
        for value in (
            'https://www.youtube.com/watch?v=fh1Sj_zsSnI',
            'https://www.youtube.com/watch?v=fh1Sj_zsSnI&list=PL123&index=3&t=100',
            'youtu.be/fh1Sj_zsSnI?si=tracking',
            'https://m.youtube.com/shorts/fh1Sj_zsSnI',
            'https://www.youtube.com/live/fh1Sj_zsSnI',
            'https://www.youtube.com/embed/fh1Sj_zsSnI',
        ):
            with self.subTest(value=value):
                self.assertEqual(normalize_url(value), 'https://www.youtube.com/watch?v=fh1Sj_zsSnI')
        self.assertEqual(normalize_url('https://www.youtube.com/watch?v=lv_12iDon1U&list=PL8rNFbue8NwuRqHGQYw6aN6hnope_jdNi'),
                         'https://www.youtube.com/watch?v=lv_12iDon1U')

    def test_rejects_non_video_and_host_spoofing(self):
        for value in ('', 'https://youtube.com.evil.com/watch?v=fh1Sj_zsSnI',
                      'https://youtube.com/playlist?list=PL123', 'file:///video',
                      'https://evil.com@youtube.com/watch?v=fh1Sj_zsSnI',
                      'https://youtube.com/watch?v=../../bad', '--exec calc.exe'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_url(value)


class FilenameTests(unittest.TestCase):
    def test_requested_filename_and_unicode(self):
        info = {'channel': 'Scattacoltrend in Borsa',
                'title': '🔴 BIG TECH IN CADUTA! A QUESTO PREZZO SI COMPRA? 📉'}
        self.assertEqual(filename_stem(info, Path('Video')),
                         'Scattacoltrend in Borsa - BIG TECH IN CADUTA A QUESTO PREZZO SI COMPRA')
        self.assertEqual(clean_name('Caffè: più qualità! 🚀❤️'), 'Caffè più qualità')
        self.assertEqual(clean_name('  Uno—due / tre  '), 'Uno due tre')
        self.assertEqual(clean_name('🔥'), 'Video')

    def test_collision_preserves_both_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'Canale - Titolo.mkv').write_bytes(b'first video')
            source = folder / 'source.mkv'
            source.write_bytes(b'second video')
            actual = publish_file(source, folder, 'Canale - Titolo')
            self.assertEqual(actual.name, 'Canale - Titolo 2.mkv')
            self.assertEqual((folder / 'Canale - Titolo.mkv').read_bytes(), b'first video')
            self.assertEqual(actual.read_bytes(), b'second video')

    def test_long_names_are_bounded(self):
        result = filename_stem({'channel': 'A' * 400, 'title': 'B' * 400}, Path('Video'))
        self.assertLessEqual(len(result), 190)
        self.assertIn(' - ', result)


class DownloadTests(unittest.TestCase):
    def engine(self, folder, mode='success'):
        fake = folder / 'fake.py'
        fake.write_text('''import json, pathlib, sys, time
args = sys.argv
if '--dump-single-json' in args:
    print(json.dumps({'channel':'Canale', 'title':'Titolo! 🔥'}))
elif '--output' in args:
    extension = 'mkv'
    if '--extract-audio' in args:
        assert args[args.index('--format')+1] == 'ba'
        assert '--merge-output-format' not in args and '--remux-video' not in args
        extension = 'mp3' if args[args.index('--audio-format')+1] == 'mp3' else 'opus'
    target = pathlib.Path(args[args.index('--output')+1].replace('%(ext)s',extension))
    target.write_bytes(b'completed media')
    print('PROGRESS:' + json.dumps({'total_bytes': 100, 'downloaded_bytes': 50}), flush=True)
    if 'cancel' in args:
        time.sleep(60)
    if 'failure' in args:
        print('ERROR: Network disconnected')
        sys.exit(1)
    print('FILE:' + json.dumps(str(target)))
''', encoding='utf-8')
        events = []
        engine = Engine(lambda kind, data: events.append((kind, data)))
        engine.command = lambda: [sys.executable, str(fake), mode]
        return engine, events

    def test_end_to_end_process_output_publish_and_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine, events = self.engine(root)
            output = root / 'videos'
            actual = engine.download('youtu.be/fh1Sj_zsSnI', output, next(iter(QUALITY)), include_transcript=False)
            self.assertEqual(actual.name, 'Canale - Titolo.mkv')
            self.assertEqual(actual.read_bytes(), b'completed media')
            self.assertEqual(set(output.iterdir()), {actual, output / CATALOG_NAME})
            with (output / CATALOG_NAME).open(encoding='utf-8-sig', newline='') as table:
                rows = list(csv.DictReader(table, delimiter=';'))
            self.assertEqual(rows, [{'Nome canale': 'Canale', 'Titolo del video': 'Titolo! 🔥',
                                     'URL': 'https://www.youtube.com/watch?v=fh1Sj_zsSnI'}])
            self.assertTrue(any(kind == 'progress' for kind, data in events))
            self.assertEqual(events[-1], ('done', str(actual)))

    def test_catalog_failure_keeps_completed_video_and_reports_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine, events = self.engine(root)
            with patch('core.record_download', side_effect=PermissionError('CSV aperto in Excel')):
                actual = engine.download('youtu.be/fh1Sj_zsSnI', root / 'videos', next(iter(QUALITY)), include_transcript=False)
            self.assertEqual(actual.read_bytes(), b'completed media')
            self.assertIn(('done', str(actual)), events)
            self.assertEqual(events[-1][0], 'catalog_error')
            self.assertIn('CSV aperto in Excel', events[-1][1])

    def test_audio_modes_publish_files_preserve_collisions_and_share_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine, events = self.engine(root)
            output = root / 'media'
            video = engine.download('youtu.be/fh1Sj_zsSnI', output, next(iter(QUALITY)), include_transcript=False)
            for quality, codec in AUDIO_QUALITY.items():
                with self.subTest(quality=quality):
                    first = engine.download('youtu.be/fh1Sj_zsSnI', output, quality, include_transcript=False)
                    second = engine.download('youtu.be/fh1Sj_zsSnI', output, quality, include_transcript=False)
                    extension = 'mp3' if codec == 'mp3' else 'opus'
                    self.assertEqual(first.name, f'Canale - Titolo.{extension}')
                    self.assertEqual(second.name, f'Canale - Titolo 2.{extension}')
                    self.assertEqual(first.read_bytes(), b'completed media')
                    self.assertEqual(second.read_bytes(), b'completed media')
            self.assertTrue(video.is_file())
            with (output / CATALOG_NAME).open(encoding='utf-8-sig', newline='') as table:
                self.assertEqual(len(list(csv.DictReader(table, delimiter=';'))), 1)
            self.assertFalse(any(path.name.startswith('.') for path in output.iterdir()))

    def test_audio_transcript_failure_keeps_audio_and_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine, events = self.engine(root)
            with patch.object(engine, 'transcript', side_effect=RuntimeError('Trascrizione non disponibile')) as transcript:
                actual = engine.download('youtu.be/fh1Sj_zsSnI', root / 'audio', next(iter(AUDIO_QUALITY)))
            self.assertEqual(transcript.call_args.kwargs['video_path'], actual)
            self.assertTrue(actual.is_file())
            self.assertTrue((actual.parent / CATALOG_NAME).is_file())
            self.assertEqual(events[-1][0], 'transcript_warning')
            self.assertIn('File salvato', events[-1][1])

    def test_failed_download_does_not_publish_partial_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine, events = self.engine(root, 'failure')
            output = root / 'videos'
            with self.assertRaisesRegex(RuntimeError, 'Network disconnected'):
                engine.download('youtu.be/fh1Sj_zsSnI', output, next(iter(QUALITY)), include_transcript=False)
            self.assertEqual(list(output.iterdir()), [])
            self.assertFalse(any(kind == 'done' for kind, data in events))

    def test_cancel_terminates_and_removes_partial_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine, events = self.engine(root, 'cancel')
            output = root / 'videos'
            exceptions = []
            def run():
                try:
                    engine.download('youtu.be/fh1Sj_zsSnI', output, next(iter(QUALITY)), include_transcript=False)
                except Exception as error:
                    exceptions.append(error)
            worker = threading.Thread(target=run)
            worker.start()
            deadline = time.monotonic() + 10
            while not any(kind == 'progress' for kind, data in events) and time.monotonic() < deadline:
                time.sleep(0.02)
            engine.cancel()
            worker.join(timeout=10)
            self.assertFalse(worker.is_alive())
            self.assertIsInstance(exceptions[0], Cancelled)
            self.assertEqual(list(output.iterdir()), [])

    def test_cancellation_before_process_start(self):
        engine = Engine()
        engine.cancel()
        with self.assertRaises(Cancelled):
            engine.run([sys.executable, '-c', 'print(1)'])


if __name__ == '__main__':
    unittest.main()

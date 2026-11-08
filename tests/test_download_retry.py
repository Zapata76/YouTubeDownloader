import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from authentication import AuthConfig, AuthenticationRequired
from core import Cancelled, DOWNLOAD_CHOICES, DownloadForbidden, Engine


FORBIDDEN = 'ERROR: unable to download video data: HTTP Error 403: Forbidden'
URL = 'https://www.youtube.com/watch?v=3tBKAIkmDyg'


class DownloadRetryTests(unittest.TestCase):
    def engine(self, failures, cancel_on_retry=False):
        events, commands, staged = [], [], []

        def emit(kind, data):
            events.append((kind, data))
            if cancel_on_retry and kind == 'warning':
                engine.cancel()

        engine = Engine(emit, auth=AuthConfig(browser='firefox'))
        engine.command = lambda: ['yt-dlp.exe']

        def process(args, on_line=None):
            # Exercise the real auth argument injection without accessing a browser.
            self.assertEqual(args[1:3], ['--cookies-from-browser', 'firefox'])
            if '--dump-single-json' in args:
                return [json.dumps({'title': 'Titolo', 'channel': 'Canale'})]
            self.assertEqual(args[-2:], ['--', URL])
            self.assertTrue(all(not path.parent.exists() for path in staged))
            commands.append(args)
            target = Path(args[args.index('--output') + 1].replace('%(ext)s', 'mp4'))
            staged.append(target)
            target.write_bytes(b'partial' if failures else b'completed')
            on_line('FILE:' + json.dumps(str(target)))
            if failures:
                raise failures.pop(0)
            return []

        return engine, process, events, commands, staged

    def test_refreshes_urls_preserving_format_auth_and_catalog_once(self):
        for quality in DOWNLOAD_CHOICES:
            with self.subTest(quality=quality), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                engine, process, events, commands, staged = self.engine([RuntimeError(FORBIDDEN)])
                with patch.object(engine, '_run', side_effect=process):
                    result = engine.download(URL, directory, quality, include_transcript=False)
                self.assertEqual(result.read_bytes(), b'completed')
                self.assertEqual(len(commands), 2)
                self.assertNotEqual(staged[0].parent, staged[1].parent)
                first, second = [args[:args.index('--output')] for args in commands]
                self.assertEqual(first, second)
                self.assertEqual(sum(kind == 'done' for kind, _ in events), 1)
                with (directory / 'catalogo.csv').open(encoding='utf-8-sig', newline='') as table:
                    self.assertEqual(len(list(csv.DictReader(table, delimiter=';'))), 1)
                self.assertEqual(set(directory.iterdir()), {result, directory / 'catalogo.csv'})

    def test_persistent_403_stops_after_two_attempts_and_keeps_existing_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            existing = directory / 'Canale - Titolo.mp4'
            existing.write_bytes(b'existing')
            engine, process, events, commands, _ = self.engine([RuntimeError(FORBIDDEN)] * 2)
            with patch.object(engine, '_run', side_effect=process), self.assertRaises(DownloadForbidden):
                engine.download(URL, directory, DOWNLOAD_CHOICES[1], include_transcript=False)
            self.assertEqual(len(commands), 2)
            self.assertEqual(existing.read_bytes(), b'existing')
            self.assertEqual(list(directory.iterdir()), [existing])
            self.assertFalse(any(kind == 'done' for kind, _ in events))

    def test_other_errors_and_authentication_are_not_retried(self):
        for error in (RuntimeError('HTTP Error 500'), AuthenticationRequired('Sign in to confirm your age')):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                engine, process, _, commands, _ = self.engine([error])
                with patch.object(engine, '_run', side_effect=process), self.assertRaises(type(error)) as raised:
                    engine.download(URL, directory, DOWNLOAD_CHOICES[1], include_transcript=False)
                self.assertIs(raised.exception, error)
                self.assertEqual(len(commands), 1)
                self.assertEqual(list(directory.iterdir()), [])

    def test_cancel_between_attempts_prevents_new_request(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            engine, process, _, commands, _ = self.engine([RuntimeError(FORBIDDEN)], cancel_on_retry=True)
            with patch.object(engine, '_run', side_effect=process), self.assertRaises(Cancelled):
                engine.download(URL, directory, DOWNLOAD_CHOICES[1], include_transcript=False)
            self.assertEqual(len(commands), 1)
            self.assertEqual(list(directory.iterdir()), [])


if __name__ == '__main__':
    unittest.main()

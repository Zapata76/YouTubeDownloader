import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from authentication import AuthConfig, AuthenticationError, AuthenticationRequired, authentication_error
from core import Engine


class AuthenticationTests(unittest.TestCase):
    def test_no_authentication_by_default(self):
        with AuthConfig().arguments() as options:
            self.assertEqual(options, [])

    def test_browser_requires_explicit_supported_selection(self):
        with AuthConfig(browser='firefox').arguments() as options:
            self.assertEqual(options, ['--cookies-from-browser', 'firefox'])
        with self.assertRaises(ValueError):
            AuthConfig(browser='arbitrary:profile')
        with self.assertRaises(ValueError):
            AuthConfig(browser='chrome', cookies_file=Path('cookie.txt'))

    def test_cookie_copy_preserves_original_and_is_removed_on_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'cookies.txt'
            # Synthetic fixture only; never read the browser or real account cookies in tests.
            source.write_text('# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tTEST\tdummy\n', encoding='utf-8-sig')
            original = source.read_bytes()
            copied = None
            with self.assertRaises(RuntimeError):
                with AuthConfig(cookies_file=source).arguments() as options:
                    copied = Path(options[1])
                    self.assertNotEqual(copied, source)
                    self.assertTrue(copied.read_bytes().startswith(b'# Netscape'))
                    copied.write_text('rewritten jar', encoding='utf-8')
                    raise RuntimeError('download failed')
            self.assertEqual(source.read_bytes(), original)
            self.assertFalse(copied.exists())

    def test_invalid_file_error_does_not_expose_content(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'cookies.txt'
            path.write_text('PRIVATE_TEST_VALUE', encoding='utf-8')
            with self.assertRaises(AuthenticationError) as error:
                with AuthConfig(cookies_file=path).arguments():
                    self.fail('invalid input accepted')
            self.assertNotIn('PRIVATE_TEST_VALUE', str(error.exception))

    def test_missing_file_has_clear_error(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(AuthenticationError):
                with AuthConfig(cookies_file=Path(temp) / 'missing.txt').arguments():
                    pass

    def test_age_error_uses_account_instructions_not_update_hint(self):
        error = authentication_error('ERROR: [youtube] VWcA3Tm291Q: Sign in to confirm your age.')
        self.assertIsInstance(error, AuthenticationRequired)
        self.assertIn('Accesso YouTube', str(error))
        self.assertIn('riprodurlo nel browser', str(error))
        self.assertNotIn('prova Aggiorna motore', str(error))

    def test_cookie_error_does_not_expose_raw_log(self):
        error = authentication_error('ERROR: invalid Netscape format cookies file: PRIVATE_TEST_VALUE')
        self.assertIsInstance(error, AuthenticationError)
        self.assertNotIn('PRIVATE_TEST_VALUE', str(error))
        self.assertIsNone(authentication_error('ERROR: HTTP Error 403: Forbidden'))

    def test_auth_options_precede_url_separator_and_update_skips_them(self):
        engine = Engine(auth=AuthConfig(browser='firefox'))
        with patch.object(engine, '_run', return_value=[]) as run:
            engine.run(['yt-dlp.exe', '--skip-download', '--', 'https://www.youtube.com/watch?v=VWcA3Tm291Q'])
            self.assertEqual(run.call_args.args[0][:3], ['yt-dlp.exe', '--cookies-from-browser', 'firefox'])
            engine.run(['yt-dlp.exe', '-U'], use_auth=False)
            self.assertEqual(run.call_args.args[0], ['yt-dlp.exe', '-U'])

    def test_authentication_error_propagates_from_process(self):
        engine = Engine()
        with self.assertRaises(AuthenticationRequired):
            engine.run([sys.executable, '-c', "import sys; print('ERROR: Sign in to confirm your age.'); sys.exit(1)"])


if __name__ == '__main__':
    unittest.main()

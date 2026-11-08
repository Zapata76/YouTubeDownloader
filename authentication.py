"""Explicit, session-only authentication settings for yt-dlp."""
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import tempfile

BROWSERS = {'Firefox': 'firefox', 'Chrome': 'chrome', 'Edge': 'edge'}


class AuthenticationRequired(RuntimeError):
    pass


class AuthenticationError(RuntimeError):
    pass


def authentication_error(detail):
    text = detail.lower()
    if any(marker in text for marker in ('sign in to confirm your age', 'age-restricted', 'age restricted')):
        return AuthenticationRequired(
            'YouTube richiede un account autorizzato a vedere questo video per confermare l’età.\n\n'
            'Apri il video su YouTube, accedi e completa l’eventuale verifica richiesta. '
            'Quando riesci a riprodurlo nel browser, usa «Accesso YouTube» nell’app per selezionare '
            'la stessa sessione, poi riprova.\n\n'
            'Se hai già selezionato una sessione, potrebbe essere scaduta o appartenere a un altro profilo. '
            'Il solo aggiornamento del motore non sostituisce l’accesso.')
    if any(marker in text for marker in ('sign in to confirm you', 'login required', 'login_required', 'sign in to view')):
        return AuthenticationRequired(
            'YouTube richiede l’accesso a un account. Apri il video nel browser e verifica di poterlo riprodurre, '
            'poi seleziona quella sessione in «Accesso YouTube» e riprova.')
    if any(marker in text for marker in ('failed to decrypt', 'could not copy chrome cookie',
                                        'could not find chrome cookies', 'could not find firefox cookies',
                                        'failed to load cookies', 'invalid netscape format cookies file', 'dpapi', 'does not look like a netscape')):
        return AuthenticationError(
            'Non è stato possibile leggere la sessione selezionata.\n\n'
            'Verifica di aver scelto il browser e il profilo con cui riproduci il video. '
            'Se il database è occupato, chiudi il browser e riprova. '
            'Se i cookie sono protetti dalla cifratura del browser, seleziona un file cookies.txt '
            'valido tramite «Accesso YouTube».')
    return None


@dataclass(frozen=True)
class AuthConfig:
    browser: str | None = None
    cookies_file: Path | None = None

    def __post_init__(self):
        if self.browser and self.cookies_file:
            raise ValueError('Seleziona una sola modalità di accesso.')
        if self.browser is not None and self.browser not in BROWSERS.values():
            raise ValueError('Browser non supportato.')

    @contextmanager
    def arguments(self):
        if self.browser:
            yield ['--cookies-from-browser', self.browser]
        elif self.cookies_file:
            source = Path(self.cookies_file)
            try:
                # Strip an optional UTF-8 BOM and normalize Windows newlines in the copy.
                contents = source.read_text(encoding='utf-8-sig')
                header = contents.splitlines()[0].strip() if contents else ''
                if header not in ('# Netscape HTTP Cookie File', '# HTTP Cookie File'):
                    raise AuthenticationError('Scegli un file cookies.txt in formato Netscape, esportato dalla tua sessione YouTube.')
            except (OSError, UnicodeError) as error:
                raise AuthenticationError('Impossibile leggere il file dei cookie selezionato. Verifica che esista e sia leggibile.') from error
            # yt-dlp rewrites its cookie jar: preserve the user-selected source file.
            with tempfile.TemporaryDirectory(prefix='youtube-downloader-auth-') as temporary:
                copied = Path(temporary) / 'cookies.txt'
                copied.write_text(contents, encoding='utf-8')
                yield ['--cookies', str(copied)]
        else:
            yield []

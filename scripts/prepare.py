"""Fetch Windows x64 tools from upstream GitHub releases and build the GUI."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'


def fetch(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'YoutubeDownloader-setup'}), timeout=90)


def install(repo, asset_name, wanted):
    if all((TOOLS / name).exists() for name in wanted):
        print(f'{repo}: già presente', flush=True)
        return
    with fetch(f'https://api.github.com/repos/{repo}/releases/latest') as response:
        release = json.load(response)
    asset = next(a for a in release['assets'] if a['name'] == asset_name)
    print(f"Download {repo} {release['tag_name']}…", flush=True)
    with tempfile.TemporaryDirectory(dir=TOOLS) as temporary:
        archive = Path(temporary) / asset_name
        with fetch(asset['browser_download_url']) as response, archive.open('wb') as output:
            shutil.copyfileobj(response, output)
        if archive.stat().st_size != asset['size']:
            raise RuntimeError(f'Download incompleto: {asset_name}')
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        expected = asset.get('digest')
        if expected and expected != 'sha256:' + digest:
            raise RuntimeError(f'Checksum non valido: {asset_name}')
        staged = Path(temporary) / 'staged'
        staged.mkdir()
        if asset_name.endswith('.zip'):
            with zipfile.ZipFile(archive) as bundle:
                for name in wanted:
                    member = next(item for item in bundle.namelist() if Path(item).name == name)
                    with bundle.open(member) as source, (staged / name).open('wb') as output:
                        shutil.copyfileobj(source, output)
        else:
            shutil.copy2(archive, staged / wanted[0])
        for name in wanted:
            (staged / name).replace(TOOLS / name)
        (TOOLS / (repo.split('/')[-1] + '-release.json')).write_text(json.dumps({
            'repository': repo, 'version': release['tag_name'], 'url': asset['browser_download_url'],
            'sha256': digest, 'upstream_digest_verified': bool(expected),
        }, indent=2), encoding='utf-8')


def main():
    TOOLS.mkdir(exist_ok=True)
    install('yt-dlp/yt-dlp-nightly-builds', 'yt-dlp.exe', ['yt-dlp.exe'])
    install('denoland/deno', 'deno-x86_64-pc-windows-msvc.zip', ['deno.exe'])
    install('yt-dlp/FFmpeg-Builds', 'ffmpeg-master-latest-win64-gpl.zip', ['ffmpeg.exe', 'ffprobe.exe'])
    if '--tools-only' in sys.argv:
        return
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--onefile',
                    '--windowed', '--name', 'Youtube Downloader',
                    '--icon', 'assets/youtube-downloader.ico', '--add-data', 'assets;assets',
                    '--version-file', 'assets/windows-version.txt', 'app.py'], cwd=ROOT, check=True)
    shutil.copy2(ROOT / 'dist' / 'Youtube Downloader.exe', ROOT / 'Youtube Downloader.exe')
    print("Pronto: apri Youtube Downloader.exe. Mantieni la cartella tools accanto all'eseguibile.")


if __name__ == '__main__':
    main()

"""Persistent FIFO. All mutations happen on the Tk thread."""
from dataclasses import asdict, dataclass
import json
from pathlib import Path

from core import DOWNLOAD_CHOICES, normalize_url


@dataclass(eq=False)
class Job:
    url: str
    folder: str
    quality: str
    transcript: bool
    state: str = 'waiting'
    title: str = ''
    channel: str = ''
    filename: str = ''
    error: str = ''


class DownloadQueue:
    def __init__(self, path):
        self.path = Path(path)
        self.jobs = []
        try:
            records = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return
        if not isinstance(records, list):
            raise ValueError('Elenco non valido')
        for record in records:
            job = Job(**record)
            if (not all(isinstance(v, str) for k, v in vars(job).items() if k != 'transcript')
                    or not isinstance(job.transcript, bool) or job.quality not in DOWNLOAD_CHOICES
                    or not Path(job.folder).is_absolute()
                    or job.state not in ('waiting', 'active', 'error')):
                raise ValueError('Elemento della coda non valido')
            job.url = normalize_url(job.url)
            self.jobs.append(job)
        # Stable partition. Retain the previous diagnostic until the next attempt.
        self.jobs.sort(key=lambda job: job.state != 'error')
        for job in self.jobs:
            job.state = 'waiting'

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        records = [asdict(job) for job in self.jobs if job.state != 'ok']
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(self.path)

    def add(self, lines, folder, quality, transcript):
        seen = {(j.url, j.quality) for j in self.jobs}
        invalid, duplicates = [], 0
        for line in lines.splitlines():
            if not line.strip():
                continue
            try:
                url = normalize_url(line)
            except ValueError:
                invalid.append(line)
                continue
            if (url, quality) in seen:
                duplicates += 1
                continue
            seen.add((url, quality))
            self.jobs.append(Job(url, folder, quality, transcript))
        return invalid, duplicates

    def next_job(self):
        if any(j.state == 'active' for j in self.jobs):
            return None
        return next((j for j in self.jobs if j.state == 'waiting'), None)

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from core import DOWNLOAD_CHOICES
from download_queue import DownloadQueue


class QueueTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'coda.json'
        self.queue = DownloadQueue(self.path)
        self.links = ['https://youtu.be/abcdefghij' + str(i) for i in range(6)]
        self.options = (tmp.name, DOWNLOAD_CHOICES[0], True)

    def test_duplicates_and_settings(self):
        lines = '\n'.join([self.links[0], 'https://youtube.com/watch?v=abcdefghij0&list=x', 'bad'])
        self.assertEqual(self.queue.add(lines, *self.options), (['bad'], 1))
        self.queue.add(self.links[0], str(self.path.parent), DOWNLOAD_CHOICES[-1], False)
        self.queue.save()
        a, b = DownloadQueue(self.path).jobs
        self.assertEqual(a.url, b.url)
        self.assertNotEqual(a.quality, b.quality)
        self.assertTrue(a.transcript)
        self.assertFalse(b.transcript)

    def test_restart(self):
        self.queue.add('\n'.join(self.links), *self.options)
        jobs = self.queue.jobs
        for job, state in zip(jobs, ['ok', 'waiting', 'error', 'error', 'active', 'waiting']):
            job.state = state
        jobs[2].error = '403\nDettagli'
        self.assertIsNone(self.queue.next_job())
        self.queue.save()
        recovered = DownloadQueue(self.path)
        self.assertEqual([j.url for j in recovered.jobs], [jobs[i].url for i in [2, 3, 1, 4, 5]])
        self.assertEqual(recovered.next_job().error, jobs[2].error)
        self.assertTrue(all(j.state == 'waiting' for j in recovered.jobs))
        recovered.next_job().state = 'error'
        self.assertEqual(recovered.next_job().url, jobs[3].url)

    def test_corrupt_file_preserved(self):
        self.path.write_text('{', encoding='utf8')
        with self.assertRaises(ValueError):
            DownloadQueue(self.path)
        self.assertEqual(self.path.read_text(), '{')

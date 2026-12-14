from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from channels import Video, catalog_urls, channel_url, filtered, read_channel
from core import Cancelled, normalize_url


ADDRESS = 'https://www.youtube.com/@nome_canale'
CHANNEL = 'UCabcdefghijklmnopqrstuv'
VIDEO = 'video-00001'
SHORT = 'short_00001'


class ChannelTest(unittest.TestCase):
    def test_recognize(self):
        for value in (ADDRESS, ADDRESS + '/?si=123', 'm.youtube.com/@nome_canale/featured'):
            self.assertEqual(channel_url(value), ADDRESS)
        for path in ('channel/' + CHANNEL, 'user/NomeCanale/videos', 'c/NomeCanale/streams', '@test/shorts'):
            self.assertEqual(channel_url('youtube.com/' + path), 'https://www.youtube.com/' + path)
        for url in ('https://youtube.com.evil/@nome_canale', 'youtu.be/' + VIDEO, ADDRESS + '/playlists',
                    'https://other@youtube.com/@other', ADDRESS + '\n' + ADDRESS, 'youtube.com/watch?v=' + VIDEO):
            self.assertIsNone(channel_url(url))

    def test_read_and_join(self):
        engine = Mock()
        engine.command.side_effect = lambda: ['yt-dlp', '--no-playlist']
        def run(args, on_line):
            self.assertNotIn('--no-playlist', args)
            self.assertIn('--skip-download', args)
            if args[-1] == ADDRESS:
                for key, tab, state in [(VIDEO, 'videos', None), (SHORT, 'shorts', None),
                                        (VIDEO, 'videos', None), ('abcdefghij1', 'streams', 'is_live'),
                                        ('abcdefghij2', 'streams', 'is_upcoming')]:
                    on_line(json.dumps(dict(id=key, playlist_id=CHANNEL, live_status=state,
                                            playlist_channel='Canale di esempio', title='Titolo ' + key,
                                            playlist_webpage_url=ADDRESS + '/' + tab)))
            else:
                self.assertEqual(args[-1], 'https://www.youtube.com/playlist?list=UU' + CHANNEL[2:])
                for key in ['01234567890', VIDEO, SHORT]:
                    on_line(json.dumps(dict(id=key, title='Translated', duration=92, upload_date='20261102')))
        engine.run.side_effect = run
        videos, warning = read_channel(engine, ADDRESS, lambda _: None)
        self.assertFalse(warning)
        self.assertEqual([v.kind for v in videos], ['Video', 'Shorts'])
        self.assertEqual(videos[1].title, 'Titolo ' + SHORT)
        self.assertEqual(videos[1].published, date(2026, 11, 2))
        self.assertEqual(videos[1].duration, 92)

    def test_missing_data_or_cancel(self):
        engine = Mock()
        engine.command.side_effect = lambda: ['yt-dlp', '--no-playlist']
        def run(args, on_line):
            if args[-1] == ADDRESS:
                on_line(json.dumps(dict(id=VIDEO, playlist_id=CHANNEL)))
            else:
                raise RuntimeError('unavailable')
        engine.run.side_effect = run
        videos, warning = read_channel(engine, ADDRESS, lambda _: None)
        self.assertTrue(warning)
        self.assertIsNone(videos[0].duration)
        engine.run.side_effect = Cancelled()
        with self.assertRaises(Cancelled):
            read_channel(engine, ADDRESS, lambda _: None)

    def test_filters(self):
        videos = [Video(str(i), 'Caffè', 'Test', 'Video', date(2026, 12, day), length)
                  for i, (day, length) in enumerate([(7, 900), (6, 900), (8, 1200), (9, 899), (10, 1201)])]
        videos.append(Video('x', 'Caffè', 'Test', 'Video', None, None))
        def find(minimum, maximum, excluded=()):
            return filtered(videos, 'Video', 'Ultimi 7 giorni', minimum, maximum, 'CAFFÈ',
                            excluded, date(2026, 12, 13))
        self.assertEqual(find('15', '20'), ([videos[0], videos[2]], 1))
        self.assertEqual(find('15', '20', {'0'}), ([videos[2]], 1))
        self.assertEqual(filtered(videos, 'Tutti', 'Qualsiasi data', '', '', '', set()), (videos, 0))
        for low, high in [('20', '15'), ('bad', ''), ('', '-2')]:
            with self.assertRaises(ValueError):
                find(low, high)

    def test_catalog(self):
        with TemporaryDirectory() as folder:
            self.assertEqual(catalog_urls(folder), set())
            path = Path(folder) / 'catalogo.csv'
            path.write_text('Nome canale;Titolo del video;URL\nCanale;Titolo;https://youtu.be/' + VIDEO,
                            encoding='utf-8-sig')
            self.assertEqual(catalog_urls(folder), {normalize_url('youtu.be/' + VIDEO)})

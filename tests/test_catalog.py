import csv
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from catalog import CATALOG_NAME, COLUMNS, record_download


class CatalogTests(unittest.TestCase):
    def read(self, path):
        with path.open(encoding='utf-8-sig', newline='') as stream:
            return list(csv.DictReader(stream, delimiter=';'))

    def test_unicode_and_csv_characters_survive_reopening(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            info = {'channel': 'Caffè; finanza', 'title': 'Novità "oggi"; più qualità! 🚀\nParte 2'}
            path = record_download(directory, info, 'https://www.youtube.com/watch?v=fh1Sj_zsSnI')
            record_download(directory, {'uploader': 'Altro canale', 'title': 'Altro video'},
                            'https://www.youtube.com/watch?v=lv_12iDon1U')
            rows = self.read(path)
            self.assertEqual(list(rows[0]), list(COLUMNS))
            self.assertEqual(rows[0]['Nome canale'], info['channel'])
            self.assertEqual(rows[0]['Titolo del video'], info['title'])
            self.assertEqual(rows[1]['Nome canale'], 'Altro canale')
            self.assertTrue(path.read_bytes().startswith(b'\xef\xbb\xbf'))
            self.assertEqual(list(directory.iterdir()), [path])

    def test_repeat_download_updates_same_video_without_duplicate(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            url = 'https://www.youtube.com/watch?v=fh1Sj_zsSnI'
            path = record_download(directory, {'title': 'Prima versione'}, url)
            record_download(directory, {'title': 'Titolo aggiornato'}, url)
            rows = self.read(path)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['Titolo del video'], 'Titolo aggiornato')

    def test_replace_failure_preserves_previous_catalog(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            path = record_download(directory, {'title': 'Video già salvato'}, 'url1')
            before = path.read_bytes()
            with patch.object(Path, 'replace', side_effect=PermissionError('Excel')):
                with self.assertRaises(PermissionError):
                    record_download(directory, {'title': 'Altro video'}, 'url2')
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(list(directory.iterdir()), [path])

    def test_malformed_existing_table_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            path = directory / CATALOG_NAME
            for content in ('Colonne;diverse\r\n', 'Nome canale;Titolo del video;URL\r\nIncompleta\r\n'):
                path.write_text(content, encoding='utf-8-sig')
                before = path.read_bytes()
                with self.assertRaises(ValueError):
                    record_download(directory, {'title': 'Nuovo video'}, 'url')
                self.assertEqual(path.read_bytes(), before)

    def test_excel_formula_like_titles_remain_text(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = record_download(Path(temporary), {'channel': '+Canale', 'title': '=1+2'}, 'url')
            row = self.read(path)[0]
            self.assertEqual(row['Nome canale'], "'+Canale")
            self.assertEqual(row['Titolo del video'], "'=1+2")

"""Round-trip checks for the plain-text Anki export using only fictional exercises."""
import csv
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


CLI = Path(__file__).resolve().parents[1] / 'skills/series-english/scripts/course.py'
spec = importlib.util.spec_from_file_location('export_course', CLI)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class ExportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.library = self.root / 'library'
        self.out = self.root / 'exports'
        m.init_library(self.library, demo=True)
        self.catalog = m.read_json(self.library / 'catalog.json')

    def test_anki_roundtrip_for_two_courses(self):
        sentence = '#1\tHe said, "Please wait."\nThen he waved.'
        for course in self.catalog['courses']:
            first = course['words'][0]
            first.update(sentence=sentence, translation='“等一下”，他说。\r\n然后挥手。', meaning='等候\t片刻')
            course['words'][1]['sentence'] = '#2 Try a different route.'
        m.write_json(self.library / 'catalog.json', self.catalog)
        for course in self.catalog['courses']:
            with self.subTest(course=course['id']):
                m.export_course(self.library, course['id'], self.out)
                path = self.out / (course['id'] + '.csv')
                with path.open(encoding='utf-8', newline='') as f:
                    self.assertEqual([f.readline().strip() for _ in range(4)],
                                     ['#separator:Comma', '#html:false', '#notetype:Basic', '#columns:Front,Back'])
                    raw = f.read()
                    self.assertNotIn('\n#2 ', raw, 'A card beginning with # must not look like a comment')
                    f.seek(0)
                    for _ in range(4):
                        next(f)
                    rows = list(csv.reader(f, strict=True))
                self.assertEqual(len(rows), len(course['words']))
                self.assertTrue(all(len(row) == 2 for row in rows))
                for row, word in zip(rows, course['words']):
                    self.assertEqual(row[0], word['sentence'])
                    self.assertEqual(row[1], f'{word["translation"]}（{word["term"]}：{word["meaning"]} /{word["ipa"]}/）')

    def test_late_invalid_word_cannot_truncate_previous_export(self):
        course = self.catalog['courses'][0]
        m.export_course(self.library, course['id'], self.out)
        before = {p.name: p.read_bytes() for p in self.out.iterdir()}
        del course['words'][-1]['tip']
        m.write_json(self.library / 'catalog.json', self.catalog)
        with self.assertRaisesRegex(ValueError, 'tip'):
            m.export_course(self.library, course['id'], self.out)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.out.iterdir()})

    def test_episode_mode_preserves_repeat_cards_without_changing_notes(self):
        fronts = set()
        for course in self.catalog['courses']:
            cid = course['id']
            m.export_course(self.library, cid, self.out)
            notes = (self.out / (cid + '.md')).read_bytes()
            m.export_course(self.library, cid, self.out, anki_by_episode=True)
            self.assertEqual(notes, (self.out / (cid + '.md')).read_bytes())
            with (self.out / (cid + '.csv')).open(encoding='utf8', newline='') as f:
                for _ in range(4):
                    next(f)
                rows = list(csv.reader(f))
            self.assertEqual(len(rows), len(course['words']))
            for (front, _), word in zip(rows, course['words']):
                self.assertEqual(front, f'{word["sentence"]}\n[{cid} / {word["key"]}]')
                self.assertNotIn(front, fronts)
                fronts.add(front)
        self.assertEqual(len(fronts), 15)

    def test_failure_during_first_replacement_leaves_no_partial_files(self):
        cid = self.catalog['courses'][0]['id']
        m.export_course(self.library, cid, self.out)
        before = {p.name: p.read_bytes() for p in self.out.iterdir()}
        with patch.object(m.os, 'replace', side_effect=OSError('storage full')):
            with self.assertRaises(OSError):
                m.export_course(self.library, cid, self.out)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.out.iterdir()})

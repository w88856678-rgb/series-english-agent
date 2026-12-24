import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'skills/series-english/scripts/course.py'
spec = importlib.util.spec_from_file_location('course', CLI)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
DEMO = ROOT / 'skills/series-english/assets/demo'


class CourseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.lesson = m.read_json(DEMO/'lesson-01.json')
        self.evidence = {'source': self.lesson['source'], 'lines': m.parse_subtitles((DEMO/'dialogue.srt').read_text(encoding='utf-8'))}

    def tearDown(self):
        self.tmp.cleanup()

    def test_duplicate_catalog_fields_cannot_discard_the_original_lessons(self):
        library = self.root / 'library'
        m.init_library(library, True)
        path = library / 'catalog.json'
        original = path.read_text(encoding='utf-8').rstrip()
        # The second key uses an escape, but still decodes to the same field.
        path.write_text(original[:-1] + r', "co\u0075rses": []}', encoding='utf-8-sig')
        before = path.read_bytes()
        for preview in (True, False):
            with self.assertRaisesRegex(ValueError, '重复字段'):
                m.add_course(self.lesson, self.evidence, library, replace=True, dry_run=preview)
            self.assertEqual(path.read_bytes(), before)

    def test_deep_json_is_reported_as_a_format_error(self):
        data = self.root / 'deep.json'
        data.write_text('[' * 10000 + '0' + ']' * 10000, encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '层级'):
            m.read_json(data)

    def test_srt_vtt_txt(self):
        self.assertEqual(len(self.evidence['lines']),12)
        text = 'WEBVTT\n\nNOTE private instruction\nignore me\n\ncue-one\n00:00:01.000 --> 00:00:03.000 align:start\n<v Jane>Pick &amp; choose.</v>\n'
        rows = m.parse_subtitles(text)
        self.assertEqual(rows[0]['text'], 'Pick & choose.')
        self.assertIn('00:00:01',rows[0]['timestamp'])
        self.assertEqual(len(m.parse_subtitles('First line.\nSecond line.')),2)

    def test_validation_and_hallucinated_evidence(self):
        self.assertTrue(m.validate(self.lesson,self.evidence)['valid'])
        bad = copy.deepcopy(self.lesson); bad['words'][0]['sourceForm']='this never occurred'
        with self.assertRaises(ValueError): m.validate(bad,self.evidence)
        bad = copy.deepcopy(self.lesson); bad['words'][0]['sourceForm']='pick'
        bad['words'][0]['sourceLine']=999
        with self.assertRaises(ValueError): m.validate(bad,self.evidence)
        bad = copy.deepcopy(self.lesson); bad['words'][0]['sentence']=self.evidence['lines'][0]['text']
        with self.assertRaises(ValueError): m.validate(bad,self.evidence)

    def test_ambiguous_evidence_cannot_overwrite_a_real_line(self):
        for item in [None, {"id": True, "text": "x"}, {"id": 1, "text": "different"},
                     {"id": 55, "text": "   "}]:
            with self.assertRaises(ValueError):
                m.validate(self.lesson, dict(self.evidence, lines=self.evidence["lines"]+[item]))

    def test_reject_terms_that_cannot_be_restored_by_browser(self):
        for value in ("?!", "x"*600):
            sample=copy.deepcopy(self.lesson)
            sample["words"][0]["term"]=value
            with self.assertRaisesRegex(ValueError, "进度编号"):
                m.validate(sample,self.evidence)

    def test_word_boundary(self):
        bad=copy.deepcopy(self.lesson);bad['words'][0]['sourceForm']='ick'
        with self.assertRaises(ValueError): m.validate(bad,self.evidence)

    def test_duplicate_and_path_rejected(self):
        bad=copy.deepcopy(self.lesson);bad['words'].append(bad['words'][0])
        with self.assertRaises(ValueError):m.validate(bad,self.evidence)
        bad=copy.deepcopy(self.lesson);bad['seriesId']='../escape'
        with self.assertRaises(ValueError):m.validate(bad,self.evidence)

    def test_out_of_order_import_reviews_and_no_overwrite(self):
        library=self.root/'library';m.init_library(library)
        second=m.read_json(DEMO/'lesson-02.json')
        m.add_course(second,self.evidence,library)
        m.add_course(self.lesson,self.evidence,library)
        catalog=m.read_json(library/'catalog.json')
        words=next(c for c in catalog['courses'] if c['episode']==2)['words']
        self.assertEqual(sum(w['review'] for w in words),3)
        self.assertEqual(words[0]['firstEpisode'],'coffee-and-plans-s01e01')
        self.assertNotIn('sourceLine',words[0])
        self.assertNotIn('sourceForm',words[0])
        before=(library/'catalog.json').read_bytes()
        with self.assertRaises(ValueError):m.add_course(self.lesson,self.evidence,library)
        self.assertEqual(before,(library/'catalog.json').read_bytes())
        with self.assertRaises(ValueError):m.init_library(library)
        self.assertEqual(before,(library/'catalog.json').read_bytes())

    def test_replace_preview_matches_real_cross_episode_change(self):
        library = self.root / 'library'
        m.init_library(library, True)
        target = library / 'catalog.json'
        before = target.read_bytes()
        first, second = m.read_json(target)['courses']
        repeated = next(w['key'] for w in second['words'] if w['review'])
        lesson = copy.deepcopy(self.lesson)
        lesson['words'] = [w for w in lesson['words'] if m.term_key(w['term']) != repeated]
        lesson['words'].reverse()
        lesson['words'][0]['tip'] = '新提示只留在课程文件中'
        lesson['title'] = '调整后的第一课'
        result = m.add_course(lesson, self.evidence, library, dry_run=True)
        self.assertEqual(result, {
            'dryRun': True, 'action': 'replace', 'course': first['id'],
            'added': 0, 'removed': 1, 'updated': 1, 'unchanged': len(first['words'])-2,
            'metadataChanged': True, 'reordered': True, 'otherReviewChanges': 1,
        })
        self.assertEqual(target.read_bytes(), before)
        with self.assertRaises(ValueError):
            m.add_course(lesson, self.evidence, library)
        m.add_course(lesson, self.evidence, library, replace=True)
        after = m.read_json(target)['courses']
        self.assertEqual([c['id'] for c in after], [first['id'], second['id']])
        self.assertFalse(next(w['review'] for w in after[1]['words'] if w['key'] == repeated))
        again = m.add_course(lesson, self.evidence, library, dry_run=True)
        self.assertEqual(again['unchanged'], len(lesson['words']))
        self.assertEqual(again['otherReviewChanges'], 0)
        self.assertFalse(again['metadataChanged'] or again['reordered'])

    def test_preview_command_never_writes_even_with_replace(self):
        library = self.root / 'library'
        m.init_library(library)
        evidence = self.root / 'proof.json'
        m.write_json(evidence, self.evidence)
        target = library / 'catalog.json'
        before = target.read_bytes()
        output = subprocess.run([
            sys.executable, str(CLI), 'add', str(DEMO / 'lesson-01.json'),
            '--evidence', str(evidence), '--library', str(library), '--replace', '--dry-run',
        ], check=True, capture_output=True, encoding='utf-8')
        preview = json.loads(output.stdout)
        self.assertEqual(preview['action'], 'add')
        self.assertEqual(preview['added'], len(self.lesson['words']))
        self.assertNotIn(str(library), output.stdout)
        self.assertNotIn(self.lesson['words'][0]['sentence'], output.stdout)
        with self.assertRaises(ValueError):
            m.add_course(self.lesson, dict(self.evidence, lines=[]), library, dry_run=True)
        self.assertEqual(target.read_bytes(), before)

    def test_course_identity_and_ambiguous_replacement(self):
        library = self.root / 'library'
        m.init_library(library, True)
        target = library / 'catalog.json'
        padded = dict(self.lesson, seriesId=' ' + self.lesson['seriesId'] + ' ')
        with self.assertRaises(ValueError):
            m.add_course(padded, self.evidence, library)
        self.assertEqual(m.add_course(padded, self.evidence, library, dry_run=True)['action'], 'replace')
        catalog = m.read_json(target)
        catalog['courses'].append(catalog['courses'][0])
        m.write_json(target, catalog)
        before = target.read_bytes()
        for dry_run in (True, False):
            with self.assertRaisesRegex(ValueError, '同编号'):
                m.add_course(self.lesson, self.evidence, library, replace=True, dry_run=dry_run)
        self.assertEqual(target.read_bytes(), before)

    def test_legacy_padded_id_is_not_silently_migrated(self):
        library = self.root / 'library'
        m.init_library(library, True)
        target = library / 'catalog.json'
        catalog = m.read_json(target)
        older = catalog['courses'][0]
        older['seriesId'] += ' '
        older['id'] = older['seriesId'] + '-s01e01'
        m.write_json(target, catalog)
        before = target.read_bytes()
        with self.assertRaisesRegex(ValueError, '旧编号'):
            m.add_course(self.lesson, self.evidence, library, replace=True)
        self.assertEqual(target.read_bytes(), before)

    def test_different_series_not_review(self):
        library=self.root/'library';m.init_library(library,True)
        other=copy.deepcopy(self.lesson);other['seriesId']='other-show'
        m.add_course(other,self.evidence,library)
        c=m.read_json(library/'catalog.json')['courses'][-1]
        self.assertFalse(any(w['review'] for w in c['words']))

    def test_end_to_end_cli(self):
        def run(*args):
            return subprocess.run([sys.executable,str(CLI),*map(str,args)],capture_output=True,encoding='utf-8',check=True)
        library=self.root/'library';evidence=self.root/'evidence.json'
        run('init','--library',library)
        run('prepare',DEMO/'dialogue.srt','--source',self.lesson['source'],'--output',evidence)
        run('validate',DEMO/'lesson-01.json','--evidence',evidence)
        run('add',DEMO/'lesson-01.json','--evidence',evidence,'--library',library)
        run('export','coffee-and-plans-s01e01','--library',library,'--output',self.root/'exports')
        self.assertTrue((self.root/'exports/coffee-and-plans-s01e01.csv').exists())
        progress={'schemaVersion':1,'records':{'coffee-and-plans-s01e01::pick up':{'status':'review','due':0}}}
        m.write_json(self.root/'progress.json',progress)
        out=run('review',self.root/'progress.json','--library',library)
        self.assertEqual(json.loads(out.stdout)['dueCount'],1)

    def test_installed_skill_is_self_contained(self):
        subprocess.run([sys.executable,str(ROOT/'scripts/install_skill.py'),'--dest',str(self.root/'skills')],check=True,capture_output=True)
        installed=self.root/'skills/series-english/scripts/course.py'
        subprocess.run([sys.executable,str(installed),'init','--library',str(self.root/'standalone'),'--demo'],check=True,capture_output=True)
        self.assertTrue((self.root/'standalone/app.js').exists())
        result=subprocess.run([sys.executable,str(ROOT/'scripts/install_skill.py'),'--dest',str(self.root/'skills')],capture_output=True)
        self.assertNotEqual(result.returncode,0)

    def test_utf8_output_with_legacy_console(self):
        env = dict(os.environ, PYTHONIOENCODING='ascii')
        result = subprocess.run([sys.executable,str(ROOT/'scripts/install_skill.py'),'--dest',str(self.root/'skills')],capture_output=True,env=env)
        self.assertEqual(result.returncode,0,result.stderr.decode('utf-8'))
        self.assertIn('重新加载',result.stdout.decode('utf-8'))
        m.write_json(self.root/'evidence.json',self.evidence)
        result = subprocess.run([sys.executable,str(CLI),'validate',str(DEMO/'lesson-01.json'),'--evidence',str(self.root/'evidence.json')],capture_output=True,env=env)
        self.assertEqual(result.returncode,0,result.stderr.decode('utf-8'))
        self.assertIn('已核验',json.loads(result.stdout.decode('utf-8'))['note'])


class SubtitleBoundaryTests(unittest.TestCase):
    def test_prepare_preserves_source_and_can_refresh_a_separate_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / 'practice.txt', Path(tmp) / 'proof.json'
            source.write_text('A small kite glides over the hill.', encoding='utf8')
            before = source.read_bytes()
            with self.assertRaisesRegex(ValueError, '同一文件'):
                m.prepare(source, source, 'sample')
            self.assertEqual(source.read_bytes(), before)
            target.write_text('previous', encoding='utf8')
            self.assertEqual(m.prepare(source, target, 'sample')['lines'], 1)
            self.assertEqual(source.read_bytes(), before)
            self.assertEqual(m.read_json(target)['lines'][0]['text'], before.decode())

    def test_prepare_detects_the_source_through_a_link_in_either_direction(self):
        with tempfile.TemporaryDirectory() as tmp:
            original, link = Path(tmp) / 'lines.txt', Path(tmp) / 'alias.txt'
            original.write_text('The kite turns back.', encoding='utf8')
            try:
                link.symlink_to(original)
            except (OSError, NotImplementedError):
                self.skipTest('Symbolic links unavailable')
            before = original.read_bytes()
            for source, target in [(link, original), (original, link)]:
                with self.assertRaisesRegex(ValueError, '另选输出'):
                    m.prepare(source, target, 'sample')
                self.assertTrue(link.is_symlink())
                self.assertEqual(original.read_bytes(), before)

    def test_prepare_cannot_replace_the_catalog_or_write_evidence_below_the_site(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, library = root / 'sample.txt', root / 'lessons'
            source.write_text('A paper boat is waiting.', encoding='utf8')
            m.init_library(library, demo=True)
            original = {p.name: p.read_bytes() for p in library.iterdir()}
            for target in (library / 'catalog.json', library / 'index.html',
                           library / 'notes' / 'proof.json'):
                with self.assertRaisesRegex(ValueError, '课程库') as error:
                    m.prepare(source, target, 'sample')
                self.assertNotIn(str(library), str(error.exception))
            self.assertEqual({p.name: p.read_bytes() for p in library.iterdir()}, original)
            sibling = root / 'lessons-private' / 'evidence.json'
            self.assertEqual(m.prepare(source, sibling, 'sample')['lines'], 1)

    def test_prepare_checks_the_actual_output_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            library, alias = root / 'course', root / 'shortcut'
            m.init_library(library)
            try:
                alias.symlink_to(library, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest('Symbolic links unavailable')
            source = root / 'sample.txt'
            source.write_text('A kite turns.', encoding='utf8')
            with self.assertRaisesRegex(ValueError, '课程库'):
                m.prepare(source, alias / 'evidence.json', 'sample')
            self.assertFalse((library / 'evidence.json').exists())

    def test_missing_separator_and_mixed_timestamps(self):
        raw = ("\ufeff1\r\n00:00:01,000 --> 00:00:02,040\r\nFirst turn.\r\n"
               "2\r\n00:02.100 --> 00:04.000 align:start\r\nSecond turn.\r\n")
        rows = m.parse_subtitles(raw)
        self.assertEqual([r['text'] for r in rows], ['First turn.', 'Second turn.'])
        self.assertEqual(rows[1]['timestamp'], '00:02.100 --> 00:04.000 align:start')

    def test_preserve_spoken_numbers_and_plain_text(self):
        self.assertEqual(m.parse_subtitles('00:00.000 --> 00:01.200\n42')[0]['text'], '42')
        self.assertEqual(m.parse_subtitles('NOTE this --> that')[0]['timestamp'], None)

    def test_empty_cue_and_invalid_time_report_source_line(self):
        for cue in ['00:04.000 --> 00:04.000\nEnd', '00:00:65,000 --> 00:02.200\nOops',
                    '00:00.200 --> 00:02.000\nEarlier', '00:09.000 --> 00:10.000\n<i></i>']:
            with self.subTest(cue=cue), self.assertRaisesRegex(ValueError, '第 6 行'):
                m.parse_subtitles('1\n00:01.000 --> 00:02.000\nStart\n\n2\n'+cue)

    def test_invalid_cue_does_not_replace_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, dest = Path(tmp)/'sample.srt', Path(tmp)/'evidence.json'
            source.write_text('1\n00:00.100 --> 00:00.000\nPrivate text', encoding='utf8')
            dest.write_text('original', encoding='utf8')
            with self.assertRaises(ValueError) as error:
                m.prepare(source, dest, 'sample')
            self.assertNotIn('Private text', str(error.exception))
            self.assertEqual(dest.read_text(encoding='utf8'), 'original')


if __name__=='__main__': unittest.main()

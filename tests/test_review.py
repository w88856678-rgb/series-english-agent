import json
import tempfile
import unittest
from pathlib import Path
from test_course import m

class TestReview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.library = self.root/'library'
        m.init_library(self.library, True)
        self.file=self.root/'progress.json'
        self.ids = ['coffee-and-plans-s01e01','coffee-and-plans-s01e02']
        self.keys=[name+'::pick up' for name in self.ids]
        self.rows={k:dict(status='review',due=0) for k in self.keys}

    def save(self):
        m.write_json(self.file,{'schemaVersion':1,'records':self.rows})

    def test_utf8_signature_and_repeated_progress_fields(self):
        self.save()
        raw = self.file.read_bytes()
        self.file.write_bytes(bytes.fromhex('efbbbf') + raw)
        self.assertEqual(m.progress_summary(self.library, self.file)['due'], 2)
        self.assertEqual(m.review(self.library, self.file)['dueCount'], 2)
        for rows in [
            '"hidden-key::one":{"status":"known","status":"review","due":0}',
            '"hidden-key::one":{"status":"known","due":4},"hidden-key::one":{"status":"review","due":0}',
        ]:
            self.file.write_text('{"schemaVersion":1,"records":{' + rows + '}}', encoding='utf-8')
            before = self.file.read_bytes()
            for command in (m.review, m.progress_summary):
                with self.assertRaisesRegex(ValueError, '重复字段') as failure:
                    command(self.library, self.file)
                self.assertNotIn('hidden-key', str(failure.exception))
                self.assertEqual(self.file.read_bytes(), before)

    def test_invalid_row_does_not_return_partial_words_or_print_content(self):
        for bad in [None,[],{},dict(status='other',due=1),dict(status='known',due=True),
                    dict(status='review',due=-1),dict(status='known',due=1,streak=101)]:
            self.rows['other::hidden-label']=bad
            self.save()
            before=self.file.read_bytes()
            with self.assertRaises(ValueError) as ctx:
                m.review(self.library,self.file)
            self.assertNotIn('hidden-label', str(ctx.exception))
            self.assertEqual(before,self.file.read_bytes())

    def test_same_term_in_two_episodes_can_be_due_independently(self):
        self.rows[self.keys[0]]=dict(status='known',due=8640000000000000)
        self.save()
        result=m.review(self.library,self.file)
        self.assertEqual([r['course'] for r in result['words']],[self.ids[1]])

    def test_course_filter_and_prioritized_limit(self):
        self.rows[self.keys[0]]=dict(status='known',due=0)
        self.save()
        limited=m.review(self.library,self.file,limit=1)
        self.assertEqual(limited['dueCount'],1)
        self.assertEqual(limited['words'][0]['course'],self.ids[1])
        self.assertEqual(m.review(self.library,self.file,course_id=self.ids[0])['words'][0]['course'], self.ids[0])
        for options in [{'course_id':'absent'},{'limit':0},{'limit':-1}]:
            with self.assertRaises(ValueError):
                m.review(self.library,self.file,**options)

    def test_review_handoff_never_overwrites_or_writes_inside_library(self):
        self.save()
        result=m.review(self.library,self.file)
        target=self.root/'private'/'queue.json'
        self.assertEqual(m.export_review(result,target,self.library),{'saved':True,'dueCount':2})
        self.assertEqual(m.read_json(target),result)
        with self.assertRaises(FileExistsError):
            m.export_review(result,self.file,self.library)
        with self.assertRaises(ValueError):
            m.export_review(result,self.library/'public.json',self.library)
        self.assertEqual(m.read_json(self.file)['records'],self.rows)
        self.assertEqual(list(self.root.glob('**/*.tmp')),[])

    def test_handoff_also_protects_other_initialized_libraries(self):
        self.save()
        other = self.root / 'other'
        m.init_library(other)
        result = m.review(self.library, self.file)
        with self.assertRaisesRegex(ValueError, '课程库'):
            m.export_review(result, other / 'copies' / 'review.json', self.library)
        self.assertFalse((other / 'copies').exists())
        destination = self.root / 'separate' / 'review.json'
        m.export_review(result, destination, self.library)
        self.assertEqual(m.read_json(destination), result)

    def test_anonymous_summary_separates_due_known_and_missing(self):
        self.rows[self.keys[0]]=dict(status='known',due=0)
        self.rows['absent::private']=dict(status='review',due=0)
        self.save()
        summary=m.progress_summary(self.library,self.file)
        self.assertEqual(summary,{'courses':2,'entries':15,'known':1,'due':2,
                                  'unmarked':13,'outsideLibrary':1})

    def test_duplicate_course_or_record_ids_never_count_progress_twice(self):
        self.save()
        path = self.library / 'catalog.json'
        catalog = m.read_json(path)
        first = catalog['courses'][0]
        for rows in ([first, first], [dict(first, words=first['words'] * 2)]):
            m.write_json(path, dict(catalog, courses=rows))
            before = (path.read_bytes(), self.file.read_bytes())
            for command in (m.review, m.progress_summary):
                with self.assertRaisesRegex(ValueError, '重复') as error:
                    command(self.library, self.file)
                self.assertNotIn(self.ids[0], str(error.exception))
                self.assertNotIn('pick up', str(error.exception))
            self.assertEqual(before, (path.read_bytes(), self.file.read_bytes()))

    def test_review_follows_episode_order_and_uses_the_existing_record_key(self):
        path = self.library / 'catalog.json'
        catalog = m.read_json(path)
        first, second = catalog['courses']
        next(w for w in first['words'] if w['key'] == 'pick up')['term'] = 'Pick up a leaf'
        catalog['courses'] = [second, first]
        m.write_json(path, catalog)
        self.save()
        before = path.read_bytes()
        self.assertEqual([w['course'] for w in m.review(self.library, self.file)['words']], self.ids)
        first_due = m.review(self.library, self.file, limit=1)['words'][0]
        self.assertEqual(first_due['term'], 'Pick up a leaf')
        self.assertNotIn('due', first_due)
        self.assertEqual(m.progress_summary(self.library, self.file)['outsideLibrary'], 0)
        self.assertEqual(before, path.read_bytes())

    def test_invalid_or_missing_word_key_is_rejected_before_filtering(self):
        path = self.library / 'catalog.json'
        catalog = m.read_json(path)
        self.save()
        for key in ('', None, 'x' * 600, []):
            catalog['courses'][1]['words'][0]['key'] = key
            m.write_json(path, catalog)
            with self.assertRaisesRegex(ValueError, '第 2 集第 1 条'):
                m.review(self.library, self.file, course_id=self.ids[0])

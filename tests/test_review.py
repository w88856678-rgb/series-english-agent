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

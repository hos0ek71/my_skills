import io
import unittest
from zipfile import ZipFile

from privacy_gate import inspect


class PrivacyGateTest(unittest.TestCase):
    def test_rejects_personal_files_and_config_literals(self):
        self.assertEqual(inspect('private/record.xlsx', b''), {'private-file'})
        self.assertEqual(inspect('config/local.json', b'{}'), {'private-file'})
        self.assertEqual(inspect('job-search-input/html/saved.html', b''), {'private-file'})
        self.assertEqual(inspect('exported.csv', b''), {'private-file'})
        self.assertEqual(inspect('notes.md', b'/Users/' + b'fictional/notes'), {'personal-path'})
        identifier = b'collection://' + b'10000000-0000-4000-8000-000000000001'
        self.assertEqual(inspect('notes.md', identifier), {'notion-reference'})

    def test_checks_distribution_contents_and_preserves_safe_templates(self):
        data = io.BytesIO()
        with ZipFile(data, 'w') as archive:
            archive.writestr('nested/report.docx', b'private')
        self.assertEqual(inspect('dist.zip', data.getvalue()), {'private-file'})
        self.assertEqual(inspect('.env.example', b'DATABASE_URL=\n'), set())
        self.assertEqual(inspect('widget.html', b'<title>example</title>'), set())

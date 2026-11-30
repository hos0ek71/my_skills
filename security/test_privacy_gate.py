import io
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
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
        identifier_url = b'https://app.notion.com/p/' + b'10000000000040008000000000000001'
        self.assertEqual(inspect('notes.md', identifier_url), {'notion-reference'})

    def test_checks_distribution_contents_and_preserves_safe_templates(self):
        data = io.BytesIO()
        with ZipFile(data, 'w') as archive:
            archive.writestr('nested/report.docx', b'private')
        self.assertEqual(inspect('dist.zip', data.getvalue()), {'private-file'})
        self.assertEqual(inspect('.env.example', b'DATABASE_URL=\n'), set())
        self.assertEqual(inspect('widget.html', b'<title>example</title>'), set())

    def test_index_and_worktree_use_different_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "private-staged.txt"
            git = lambda *args: subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
            git("init")
            path.write_bytes(b"/Users/" + b"fictional/private")
            git("add", "--", path.name)
            path.write_bytes(b"clean")
            script = Path(__file__).with_name("privacy_gate.py").resolve()
            for source, expected, data in (
                ("index", 1, b"/Users/" + b"fictional/private"),
                ("worktree", 0, b"clean"),
            ):
                snapshot = root.parent / (root.name + "-" + source)
                self.addCleanup(shutil.rmtree, snapshot, True)
                outcome = subprocess.run([sys.executable, str(script), "--source", source,
                                          "--snapshot", str(snapshot)],
                                         cwd=root, capture_output=True, check=False)
                self.assertEqual(outcome.returncode, expected)
                self.assertEqual((snapshot / path.name).read_bytes(), data)
                self.assertNotIn(path.name.encode(), outcome.stdout)
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.test", "commit", "-m", "synthetic")
            git("add", "--", path.name)
            history = subprocess.run([sys.executable, str(script), "--source", "history"],
                                     cwd=root, capture_output=True, check=False)
            self.assertEqual(history.returncode, 1)
            self.assertIn(b"personal-path: 1", history.stdout)
            self.assertNotIn(path.name.encode(), history.stdout)

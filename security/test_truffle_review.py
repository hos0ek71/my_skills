import hashlib
import unittest

from truffle_review import reviewed_count


class TruffleReviewTest(unittest.TestCase):
    def test_scope_is_limited_to_the_reviewed_fixture_and_value(self):
        fixture = {
            'DetectorName': 'URI',
            'Verified': False,
            'Raw': 'synthetic',
            'SourceMetadata': {'Data': {'Git': {'file': 'job-serch/mcp_server/test_runner.py'}}},
        }
        digest = hashlib.sha256(b'synthetic').hexdigest()
        self.assertEqual(reviewed_count([fixture], digest), 1)
        self.assertEqual(reviewed_count([{**fixture, 'Raw': 'another-value'}], digest), 0)
        self.assertEqual(reviewed_count([{**fixture, 'Verified': True}], digest), 0)

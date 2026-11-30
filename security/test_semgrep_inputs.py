import hashlib
import unittest

from semgrep_inputs import javascript_blocks, verified_rule


class SemgrepInputsTest(unittest.TestCase):
    def test_inline_script_selection(self):
        html = ('<script src="/external.js"></script><script type="application/json">{}</script>'
                '<script type="module">const safe = 1;</script><script>const old = 2;</script>')
        self.assertEqual(javascript_blocks(html), ["const safe = 1;", "const old = 2;"])

    def test_digest_verification(self):
        body = b"rules: []"
        digest = hashlib.sha256(body).hexdigest()
        self.assertEqual(verified_rule(body, digest), body)
        with self.assertRaises(ValueError):
            verified_rule(body + b" ", digest)

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EXTRACT = Path(__file__).resolve().parents[2] / 'html-job-list-to-csv/scripts/extract.py'


class JumpitListTests(unittest.TestCase):
    def test_saved_card_extracts_company_and_conditions(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'list.html'
            output = Path(folder) / 'list.csv'
            source.write_text("""
                <!-- saved from url=(0043)https://jumpit.saramin.co.kr/positions -->
                <a href="/position/123"><span>D-4</span>
                  <div><div>예시회사</div><h2 class="position_card_info_title">개발자</h2>
                    <ul><li>Java</li></ul><ul><li>서울 강남구</li><li>신입</li></ul>
                  </div>
                </a><a href="/position/999">추천</a>
            """.strip(), encoding='utf-8')
            subprocess.run([sys.executable, EXTRACT, source, '--output', output], check=True, capture_output=True)
            self.assertIn('예시회사,개발자,서울 강남구,신입,,,Java,D-4,123,https://jumpit.saramin.co.kr/position/123', output.read_text(encoding='utf-8-sig'))
            self.assertNotIn('999', output.read_text(encoding='utf-8-sig'))

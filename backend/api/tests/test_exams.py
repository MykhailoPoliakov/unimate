import subprocess
import sys
import unittest
from pathlib import Path


class ExamSmokeTests(unittest.TestCase):
    def test_isolated_exam_api(self):
        script = Path(__file__).with_name("exam_api_smoke.py")
        result = subprocess.run(
            [sys.executable, str(script)], cwd=script.parent.parent,
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()

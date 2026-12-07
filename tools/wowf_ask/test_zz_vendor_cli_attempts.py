"""전체 실행의 마지막에: 어떤 시험도 실제 벤더 CLI 실행을 시도하지 않았다(시도가 `except BaseException` 등으로 삼켜졌어도 기록은 남는다)."""
import unittest

import test_support_guard as testguard


class NoVendorCliAttemptTest(unittest.TestCase):
    def test_no_attempt_was_recorded(self):
        self.assertEqual(testguard.VIOLATIONS, [])


if __name__ == "__main__":
    unittest.main()

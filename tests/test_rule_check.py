import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "templates" / "8_시스템"))
from rule_check import check, review

NOW = date(2026, 12, 12)
RULE = """## 규칙
### 규칙 T-012. 실습
- 일반화: 실습 선호
- 적용 조건: 정규 수업
- 예외 조건: 공개 수업
- 충돌 시 우선순위: 미확인
- 지지 사례: E-001, E-002
- 반례: E-003
- 원문 근거:
  > 실제로 해보자
- 출처: 1_파싱/연습.md L2-L3
- 확신도: 높음
- 마지막 확인일: 2025-12-12
- 유효 기한: 2026-12-12
- 상태: 활성
## 판례
### 규칙 A-009. 예시
"""


class RuleTests(unittest.TestCase):
    def test_boundary_dates_and_case_section(self):
        self.assertEqual(review(RULE, NOW), [
            dict(id="T-012", status="활성", support=2, counter=1, warnings=[])])
        self.assertEqual(review(RULE, date(2026, 12, 13))[0]["status"], "만료")
        old = review(RULE.replace("2026-12-12", "미지정"), date(2026, 12, 13))[0]
        self.assertEqual(old["status"], "활성")
        self.assertIn("1년 경과 재확인 후보", old["warnings"])

    def test_counterexample_overlap_is_flagged(self):
        text = RULE.replace("E-002", "E-001").replace("E-003", "E-001")
        row = review(text, NOW)[0]
        self.assertEqual(row["support"], 1)
        self.assertIn("중복 사건", row["warnings"])
        self.assertIn("지지·반례 중복", row["warnings"])
        self.assertIn("독립 근거 부족", row["warnings"])

    def test_legacy_rule_is_preserved(self):
        row = review("## 규칙\n### 규칙 2. 옛 판단\n- 확신도: 낮음\n", NOW)[0]
        self.assertEqual(row["status"], "구양식")
        self.assertEqual(row["warnings"], [])

    def test_duplicate_ids_across_modules_and_private_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "2_두뇌").mkdir()
            names = ["2_두뇌/공통.md", "2_두뇌/글쓰기.md"]
            for name in names:
                (root / name).write_text(RULE, encoding="utf-8")
            rows = check(root, names, NOW)
            self.assertEqual([r["warnings"] for r in rows], [["규칙 ID 중복"]] * 2)
            self.assertNotIn("실제로", str(rows))
            for bad in ("2_두뇌/팩트카드.md", "7_개인정보이미지/자산목록.md", "../기타.md"):
                with self.assertRaises(ValueError):
                    check(root, [bad], NOW)

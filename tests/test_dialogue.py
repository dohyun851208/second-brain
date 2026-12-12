import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "templates" / "8_시스템"))
from dialogue import parsed_file, spans


class DialogueTests(unittest.TestCase):
    def test_labels_are_spans_not_extracted_secrets(self):
        text = ("---\n원본: 자료\n---\n맥락\n## 사용자\n질문\n**Assistant:** A를 추천\n"
                "근거\n> User: 인용\n[사용자] B로 해줘\n도구: 처리\nAI： 완료")
        rows = spans(text)
        self.assertEqual([(r["role"], r["start"], r["end"]) for r in rows], [
            ("unknown", 4, 4), ("user", 6, 6), ("assistant", 7, 8),
            ("user", 10, 10), ("other", 11, 11), ("assistant", 12, 12)])
        self.assertNotIn("추천", str(rows))

    def test_pasted_code_and_quotes_do_not_switch_speaker(self):
        text = "AI: 요약\n```md\nUser: 거짓\n```\n> 사용자: 예시\n다음\n사용자: > 복사\n"
        self.assertEqual([r["role"] for r in spans(text)], ["assistant", "assistant"])

    def test_missing_labels_remain_unknown(self):
        self.assertEqual(spans("그게 좋겠다.\n나도 그래."), [
            {"role": "unknown", "start": 1, "end": 2}])

    def test_source_is_confined_to_parsed_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "1_파싱").mkdir()
            (root / "1_파싱/예시.md").touch()
            self.assertEqual(parsed_file(root, "1_파싱/예시.md").name, "예시.md")
            for bad in ("1_파싱/../7_개인정보이미지/사용기록.md", "0_원본/대화.md", "1_파싱/_안내.md",
                        "1_파싱/.temp/대화.md", "1_파싱/a.images/대화.md"):
                with self.assertRaises(ValueError):
                    parsed_file(root, bad)

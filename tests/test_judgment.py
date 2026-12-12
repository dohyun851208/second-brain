"""End-to-end, synthetic voices only. All generated vaults live under the OS temp dir."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SYSTEM = ROOT / "templates" / "8_시스템"
sys.path.insert(0, str(SYSTEM))
from holdout import question, storage
from judgment import Invalid, score
from vault_status import inspect_vault

STAMP = "2026-01-01T00:00:00+00:00"


def example(i, pick="B", domain="수업설계"):
    return f"사용자: [{domain}] {i}차시 어떻게 할까?\nAI: A. 토론\nB. 실습\n사용자: {pick}로 해줘"


class QuestionTests(unittest.TestCase):
    def test_no_guessing_free_text_or_ai_choices(self):
        for suffix in ["사용자: 좋아요", "사용자: 둘 다", "사용자: A 또는 B", "사용자: C",
                       "AI: B", "> 사용자: A", "사용자: B\n다시 생각해 볼게", "사용자: A\nAI: B"]:
            self.assertIsNone(question(example(1).rsplit("\n", 1)[0] + "\n" + suffix))
        self.assertIsNone(question(example(9).replace("B. 실습", "B. 토론")))
        self.assertIsNone(question(example(9).replace("실습", "정답: B")))

    def test_numbered_and_reordered_choices(self):
        case = question("## 사용자\n1차시 어떻게 할까?\n## AI\n1. 실습\n2. 토론\n## 사용자\n1번")
        self.assertEqual(case["answer"], "1")
        self.assertEqual(case["group"], question(example(1))["group"])
        self.assertEqual(case["public"]["domain"], "기타")

    def test_complete_predictions_required_and_abstentions_count(self):
        q = {"Q001": question(example(1)), "Q002": question(example(2))}
        for entries in (["Q001=A"], ["Q001=A", "Q001=B"], ["Q001=C", "Q002=A"], ["Q001=A", "Q003=B"]):
            with self.assertRaises(Invalid):
                score(q, entries)
        self.assertIsNone(score(q, ["Q001=?", "Q002=?"])["overall"]["answered_accuracy_pct"])
        s = score(q, ["Q001=B", "Q002=?"])["overall"]
        self.assertEqual((s["accuracy_pct"], s["coverage_pct"], s["answered_accuracy_pct"]), (50, 50, 100))


class JudgmentCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "모의 볼트"
        shutil.copytree(ROOT / "templates", self.root)
        self.index = self.root / "2_두뇌/index.md"
        self.version("v1.0")

    def version(self, current):
        import re
        text = self.index.read_text(encoding="utf-8")
        self.index.write_text(re.sub(r"두뇌 버전: v\d+\.\d+", f"두뇌 버전: {current}", text), encoding="utf-8")

    def add(self, name, body, target="", kind="대화"):
        src = self.root / f"0_원본/{name}.txt"
        src.write_text(body, encoding="utf-8")
        os.utime(src, (1767225600, 1767225600))
        parsed = self.root / f"1_파싱/{name}.md"
        meta = f"---\n원본: 0_원본/{name}.txt\n원본-수정시각: {STAMP}\n---\n"
        parsed.write_text(meta + body, encoding="utf-8")
        with self.index.open("a", encoding="utf-8") as f:
            f.write(f"\n| {src.name} | {kind} | {STAMP} | 1_파싱/{parsed.name} | - | {target} |")
        return parsed

    def cli(self, *args, fail=False):
        p = subprocess.run([sys.executable, "-B", "-X", "utf8", "8_시스템/judgment.py", *args],
                           cwd=self.root, capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(p.returncode, 2 if fail else 0, p.stderr)
        if fail:
            self.assertFalse(p.stdout)
            self.assertNotIn("Traceback", p.stderr)
            return p.stderr
        return json.loads(p.stdout)

    def test_split_holdout_duplicates_and_trained_material(self):
        for n in range(5):
            for prefix in ("원본", "사본"):
                self.add(f"{prefix}{n}", example(n))
        self.add("재처리", example(100), "재증류 대기")
        self.add("학습", example(99), "글쓰기")
        self.add("이미학습", example(99))
        self.add("이력서", example(101), kind="사실")
        self.add("자유형", "좋아")
        before = self.index.read_bytes()
        result = self.cli("split", "batch")
        self.assertEqual(result["eligible_groups"], 5)
        self.assertEqual(result["held_out_groups"], 1)
        self.assertEqual(inspect_vault(self.root)["held_out"], 2)
        quiz = self.cli("quiz", "batch")
        self.assertEqual(list(quiz["questions"]), ["Q001"])
        for leaked in ("정답", "answer", "로 해줘", "원본", "사본", "99차시", "101차시"):
            self.assertNotIn(leaked, str(quiz))
        self.assertEqual(self.index.read_bytes(), before)
        self.cli("split", "batch", fail=True)
        self.cli("split", "../x", fail=True)
        self.assertEqual(self.cli("split", "batch2", "--percent", "100")["held_out_groups"], 4)

    def test_score_and_compare_frozen_set(self):
        self.add("테스트1", example(1))
        self.add("테스트2", example(2, domain="글쓰기"))
        self.cli("split", "pilot", "--percent", "100")
        self.cli("score", "pilot", "v1.0", "Q001=B", fail=True)
        self.cli("score", "pilot", "v0.0", "Q001=A", "Q002=?", fail=True)
        a = self.cli("score", "pilot", "v1.0", "Q001=B", "Q002=?")
        self.assertEqual(a["overall"]["accuracy_pct"], 50)
        self.assertEqual(set(a["domains"]), {"수업설계", "글쓰기"})
        self.cli("score", "pilot", "v1.0", "Q001=A", "Q002=A", fail=True)
        self.version("v1.1")
        self.cli("score", "pilot", "v1.1", "Q001=B", "Q002=B")
        delta = self.cli("compare", "pilot", "v1.0", "v1.1")
        self.assertEqual(delta["change_pp"]["accuracy_pct"], 50)
        self.assertEqual(delta["gained"], ["Q002"])
        for p in storage(self.root).iterdir():
            text = p.read_text(encoding="utf-8")
            for private in ("테스트1", "테스트2", "로 해줘", "토론", "실습", "차시"):
                self.assertNotIn(private, text)
        path = storage(self.root) / "pilot.v1.0.score.json"
        path.write_text(path.read_text(encoding="utf-8").replace(a["set_hash"], "modified"), encoding="utf-8")
        self.cli("compare", "pilot", "v1.0", "v1.1", fail=True)

    def test_reject_changed_answer_and_held_material_used_for_learning(self):
        path = self.add("시험", example(1))
        self.cli("split", "test", fail=True)
        self.cli("split", "test", "--percent", "100")
        original = path.read_text(encoding="utf-8")
        path.write_text(original.replace("B로", "A로"), encoding="utf-8")
        self.cli("quiz", "test", fail=True)
        self.assertEqual(inspect_vault(self.root)["held_out"], 1)
        path.write_text(original, encoding="utf-8")
        self.add("학습된사본", example(1), "공통")
        self.cli("score", "test", "v1.0", "Q001=B", fail=True)

    def test_explicit_review_closes_future_scores_but_keeps_reservation(self):
        self.add("시험", example(1))
        self.cli("split", "test", "--percent", "100")
        self.cli("score", "test", "v1.0", "Q001=A")
        self.cli("review", "test", "v1.0", fail=True)
        data = self.cli("review", "test", "v1.0", "--close")
        self.assertEqual(data["review"]["Q001"]["actual"], "B")
        self.version("v1.1")
        self.cli("score", "test", "v1.1", "Q001=B", fail=True)
        self.cli("quiz", "test", fail=True)
        self.assertEqual(inspect_vault(self.root)["held_out"], 1)

    def test_no_silent_reuse_on_corrupt_manifest(self):
        self.add("시험", example(1))
        self.cli("split", "test", "--percent", "100")
        (storage(self.root) / "test.split.json").write_text("[]", encoding="utf-8")
        with self.assertRaises(ValueError):
            inspect_vault(self.root)
        self.cli("quiz", "test", fail=True)

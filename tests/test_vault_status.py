import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "templates" / "8_시스템")]
import compare_vault as compare
import vault_status as status


class VaultTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.v = Path(tmp.name) / "연습 볼트"
        shutil.copytree(ROOT / "templates", self.v)
        self.index = self.v / "2_두뇌/index.md"

    def put(self, name, text=""):
        dest = self.v / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        return dest

    def row(self, source, parsed, target="", offset=0):
        ts = datetime.fromtimestamp(source.stat().st_mtime + offset, timezone.utc)
        name = source.relative_to(self.v).as_posix()
        with self.index.open("a", encoding="utf-8") as f:
            f.write(f"\n| `{name}` | 대화 | {ts.isoformat(timespec='seconds')} | {parsed} | - | {target} |")

    def counts(self):
        return status.inspect_vault(self.v)["counts"]

    def test_common_name_only_expands_placeholders(self):
        template = (self.v / "AGENTS.md").read_text(encoding="utf-8")
        for name in ("나", "교사", "사용자"):
            with self.subTest(name=name):
                self.put("AGENTS.md", template.replace("{{이름}}", name))
                result = compare.compare(self.v)
                self.assertTrue(result["same"])
                self.assertFalse(any(v for k, v in result.items() if k != "same"))
        self.put("AGENTS.md", template.replace("{{이름}}", "나") + "\n내 메모")
        with patch.object(compare, "matches_past_template", return_value=False):
            self.assertEqual(compare.compare(self.v)["edited"], ["AGENTS.md"])

    def test_old_rendered_template_and_real_edits(self):
        old = "나는 {{이름}}".encode()
        self.assertEqual(compare.render_template("AGENTS.md", old, "나"), "나는 나".encode())
        self.assertEqual(compare.render_template("other.md", old, "나"), old)

    def test_all_inventory_states_are_separate(self):
        new = self.put("0_원본/new.txt")
        for i, (dest, target, offset) in enumerate([
            ("1_파싱/대화.md", "", 0), ("대화(pdf).md", "글쓰기", 0),
            ("gone.md", "", 0), ("실패: DRM", "", 0), ("old.md", "공통", 5),
        ]):
            src = self.put(f"0_원본/{i}/대화.txt")
            os.utime(src, (1700000000.9, 1700000000.9))
            self.row(src, dest, target, offset)
        for name in ("대화", "대화(pdf)", "old", "고아"):
            self.put(f"1_파싱/{name}.md")
        self.put("0_원본/서명.png")
        self.put("0_원본/.숨김/raw.txt")
        self.put("0_원본/_안내2.md")
        self.put("1_파싱/대화.images/summary.md")
        self.put("7_개인정보이미지/무시/원본.jpg")
        before = self.index.read_bytes()
        with patch.object(status, "inventory", wraps=status.inventory) as scan:
            self.assertEqual(self.counts(), dict.fromkeys(
                ["신규", "증류 대기", "파싱본 누락", "파싱 실패", "변경", "대장 연결 확인", "이미지 용도 확인"], 1))
            self.assertEqual({c.args[1] for c in scan.call_args_list},
                             {"0_원본", "1_파싱", "2_두뇌", "5_규범자료", "6_참고자료"})
        self.assertEqual(self.index.read_bytes(), before)
        self.assertTrue(new.exists())

    def test_libraries_use_source_metadata_and_exclude_previous_editions(self):
        self.put("5_규범자료/_지난판/구판.pdf")
        self.put("5_규범자료/지침.pdf")
        self.put("5_규범자료/지침.md", "---\n원본: 지침.pdf\n원본-수정시각: 2000-01-01T00:00:00Z\n---")
        self.put("6_참고자료/교재.pdf")
        self.put("6_참고자료/내려받음.md")
        self.put("6_참고자료/교재.images/그림.png")
        self.assertEqual(self.counts(), {"자료 등록 확인": 2, "자료 재파싱": 1, "자료 파싱": 1})

    def test_refuse_unrecognised_vault(self):
        self.put("AGENTS.md", "# 무관한 프로젝트")
        with self.assertRaises(ValueError):
            self.counts()
        self.assertEqual(compare.main([str(self.v)]), 2)

    def test_reviewed_without_a_rule_is_not_requeued(self):
        for i, state in enumerate(("검토완료(무신호)", "보류(화자)", "제외(타인)", "-", "재증류 대기")):
            self.row(self.put(f"0_원본/{i}.txt"), f"{i}.md", state)
            self.put(f"1_파싱/{i}.md")
        self.assertEqual(self.counts(), {"증류 대기": 2})

    def test_misfiled_or_shared_outputs_never_become_compiler_input(self):
        self.row(self.put("0_원본/a.md"), "공통.md")
        self.row(self.put("0_원본/b.md"), "공통.md")
        self.row(self.put("0_원본/c.md"), "교재.md")
        self.row(self.put("0_원본/d.md"), "오류.md")
        self.put("1_파싱/공통.md")
        self.put("1_파싱/교재.md", "---\n계약: 참조 — 증류 금지\n---")
        self.put("1_파싱/오류.md", "---\n원본: 0_원본/기타.md\n---")
        self.assertEqual(self.counts(), {"파싱본 중복": 2, "파싱 출처 확인": 2})

    def test_empty_vault_and_missing_module(self):
        self.assertEqual(self.counts(), {})
        (self.v / "2_두뇌/글쓰기.md").rename(self.v / "2_두뇌/쓰기.md")
        self.assertEqual(self.counts(), {"모듈 누락": 1, "미등록 모듈": 1})

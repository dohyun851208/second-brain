"""No real workspace access or external side effects in these scenarios."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "templates" / "8_시스템"), str(ROOT / "tools")]
import workspace_check as wc
import compare_vault as cv
import vault_status


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root = Path(work.name)
        self.v = root / "연습"
        shutil.copytree(ROOT / "templates", self.v)
        self.team = self.v / "4_전문팀/목록.md"
        self.project = self.v / "3_프로젝트/목록.md"
        self.videos = root / "제작"
        self.videos.mkdir()
        (self.videos / "AGENTS.md").write_text("가상", encoding="utf8")
        self.line = "| studio | 제작 | 영상, 발표 | ../제작/ | ../제작/AGENTS.md | ../제작/ | 활성 |\n"
        self.add(self.team, self.line)
        self.add(self.project, "| camp | 캠프 | 행사/ | 행사/안내.md | - | 활성 |\n")
        (self.v / "행사").mkdir()
        (self.v / "행사/안내.md").touch()

    def add(self, p, text):
        p.parent.mkdir(exist_ok=True, parents=True)
        with p.open("a", encoding="utf8") as f:
            f.write(text)

    def call(self, *args, ok=True):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), patch.object(sys, "argv", ["check", str(self.v), *args]):
            code = wc.main()
        self.assertEqual(code, 0 if ok else 1, buf.getvalue())
        self.assertNotIn(str(self.v.parent), buf.getvalue())
        return json.loads(buf.getvalue())

    def test_empty_and_legacy(self):
        self.team.write_bytes((ROOT / "templates/4_전문팀/목록.md").read_bytes())
        self.assertEqual(self.call()["전문팀"], 0)
        for layer in (wc.PROJECT, wc.TEAM):
            (self.v / layer).rename(self.v / ("old-" + layer))
        self.assertIn("미설치", vault_status.connection_summary(self.v).values())
        self.assertEqual(vault_status.inspect_vault(self.v)["counts"], {})

    def test_read_only_and_creation(self):
        file = self.videos / "영상.mp4"
        params = ["--team", "studio", "--dest", "../제작/영상.mp4"]
        self.call(*params)
        self.assertFalse(file.exists())
        self.call(*params, "--verify", ok=False)
        file.write_bytes(b"demo")
        self.call(*params, ok=False)
        self.call(*params, "--existing")
        self.call(*params, "--verify")
        self.assertEqual(file.read_bytes(), b"demo")

    def test_offline_does_not_block_independent_request(self):
        self.videos.rename(self.v.parent / "오프라인")
        self.call("--local")
        self.call("--team", "studio", ok=False)
        self.call("--project", "camp", "--dest", "행사/안내문.hwpx")
        self.assertFalse(self.videos.exists())

    def test_public_and_private_locations(self):
        config = self.v / "3_프로젝트/camp/보관위치.md"
        self.add(config, "| 용도 | 허용 루트 | 작업 범위 | 판단 근거 |\n|---|---|---|---|\n"
                 "| 공용 | 행사/ | 작업 | 안내 |\n| 제출 | @proof/ | 완성본 | 별도 관리 |\n")
        archive = self.v.parent / "증빙"
        archive.mkdir()
        params = ["--project", "camp"]
        with patch.dict(os.environ, SB_PATH_PROOF=str(archive)):
            self.call(*params, "--store", "공용", "--dest", "행사/안내.hwpx")
            self.call(*params, "--store", "공용", "--dest", "@proof/노출", ok=False)
            submit = params + ["--store", "제출", "--dest", "@proof/제출.hwpx"]
            self.call(*submit, ok=False)
            self.call(*submit, "--final")
            self.call("--team", "studio", "--dest", "@proof/파일", ok=False)
        with patch.object(wc, "alias_map", return_value={}), patch.dict(os.environ, SB_PATH_PROOF=""):
            self.call(*params, "--store", "제출", ok=False)
            self.call(*params, "--store", "공용")

    def test_internal_layout_and_nested_reference(self):
        camp = self.v / "3_프로젝트/겨울캠프"
        (self.v / "행사").rename(camp)
        (camp / "기관별자료/협력기관").mkdir(parents=True)
        studio = self.v / "4_전문팀/영상제작"
        self.videos.rename(studio)
        self.project.write_text(self.project.read_text(encoding="utf8").replace(
            "행사/", "3_프로젝트/겨울캠프/"), encoding="utf8")
        self.team.write_text(self.team.read_text(encoding="utf8").replace(
            "../제작/", "4_전문팀/영상제작/"), encoding="utf8")
        self.add(self.project, "| partner | 협력기관 | 3_프로젝트/겨울캠프/기관별자료/협력기관/ | - | - | 참조 |\n")
        self.call()
        self.call("--project", "camp", "--team", "studio", "--dest", "4_전문팀/영상제작/영상.mp4")
        self.call("--project", "camp", "--dest", "3_프로젝트/겨울캠프/작업자료/안내.md")
        self.call("--project", "camp", "--dest", "3_프로젝트/겨울캠프/기관별자료/협력기관/양식.md", ok=False)
        self.call("--project", "camp", "--dest", "3_프로젝트/겨울캠프/기관별자료/협력기관2/안내.md")

    def test_nested_store_limits_apply_to_parent(self):
        self.add(self.v / "3_프로젝트/camp/보관위치.md",
                 "| 용도 | 허용 루트 | 작업 범위 | 판단 근거 |\n|---|---|---|---|\n"
                 "| 일반 | 행사/ | 작업 | 안내 |\n| 양식 | 행사/자료/ | 조회 | 원본 |\n"
                 "| 제출 | 행사/제출/ | 완성본 | 검수 |\n")
        for label in ("자료", "제출"):
            (self.v / "행사" / label).mkdir()
        opts = ("--project", "camp", "--store", "일반", "--dest")
        self.call(*opts, "행사/자료/원본.md", "--final", ok=False)
        self.call(*opts, "행사/제출/파일.md", ok=False)
        self.call(*opts, "행사/제출/파일.md", "--final")

    def test_duplicate(self):
        self.add(self.team, self.line)
        self.call("--local", ok=False)

    def test_no_table_or_broken(self):
        self.team.write_text("wrong", encoding="utf8")
        self.call("--local", ok=False)

    def test_reference_and_inactive(self):
        original = self.team.read_text(encoding="utf8")
        for state in ("참조", "중지"):
            self.team.write_text(original.replace("활성", state), encoding="utf8")
            self.call("--team", "studio", "--dest", "../제작/new", ok=False)
        self.call("--team", "studio", ok=False)

    def test_containment(self):
        for path in ("../제작두번째/x", "../제작/../기타", "../제작/.git/x", "../제작/7_개인정보이미지/x",
                     "../제작/AGENTS.md", "/tmp/file", "../제작/A:stream", "../제작/nul", "C:/bad"):
            with self.subTest(path=path):
                self.call("--team", "studio", "--dest", path, ok=False)

    def test_symlink(self):
        try:
            (self.videos / "외부").symlink_to(self.v, target_is_directory=True)
        except OSError:
            self.skipTest("링크 생성 권한 없음")
        self.call("--team", "studio", "--dest", "../제작/외부/문서", ok=False)

    def test_resume_and_ledger_protection(self):
        log = self.v / "3_프로젝트/camp/결과목록.md"
        self.add(log, "| 회차 | 결과물 | 담당 | 다시 열 문서 | 검수한 완성본 | 확인일 |\n"
                 "|---|---|---|---|---|---|\n| 겨울 | 영상1 | studio | ../제작/기획.md | - | - |\n")
        params = ("--project", "camp", "--resume", "겨울", "영상1")
        self.call(*params, ok=False)
        (self.videos / "기획.md").touch()
        self.assertEqual(self.call(*params)["재개"]["편집"], "../제작/기획.md")
        self.call("--project", "camp", "--resume", "여름", "영상1", ok=False)
        self.assertEqual(vault_status.inspect_vault(self.v)["counts"], {})
        self.assertTrue(cv.is_vault_owned("3_프로젝트/camp/결과목록.md"))
        self.assertTrue(cv.is_vault_owned("4_전문팀/로컬/AGENTS.md"))
        self.assertFalse(cv.is_vault_owned("4_전문팀/_안내.md"))
        self.assertEqual(cv.compare(self.v)["edited"], [])

    def test_local_check_preserves_separation_and_detects_junctions(self):
        with patch.object(wc.Entry, "inspect", side_effect=AssertionError("external")):
            self.call("--local")
        fake = type("Reparse", (), {"st_reparse_tag": 0xA0000003})()
        with patch.object(Path, "lstat", return_value=fake), patch.object(Path, "is_symlink", return_value=False):
            with self.assertRaises(wc.Problem):
                wc.check_link(self.videos)

    def test_different_pc_without_external_data(self):
        registry = self.v / "3_프로젝트/camp/보관위치.md"
        self.add(registry, "| 용도 | 허용 루트 | 작업 범위 | 판단 근거 |\n|---|---|---|---|\n"
                 "| 공개 | 행사/ | 작업 | 운영 |\n| 보관 | @box/archive/ | 조회 | 증빙 |\n")
        with patch.dict(os.environ, SB_PATH_BOX=str(self.v.parent / "offline")):
            self.call("--project", "camp", "--store", "공개", "--dest", "행사/새파일")
            self.call("--project", "camp", "--store", "보관", ok=False)
            self.call("--team", "studio", "--dest", "../제작/영상2")
        self.assertFalse((self.v.parent / "offline").exists())

    def test_md_self_registered_in_existing_catalog(self):
        self.put_md("표본", "원본이 md라 파싱본 겸함")
        self.put_md("기타", "확인 필요")
        status = vault_status.inspect_vault(self.v)
        self.assertEqual(status["details"]["자료 등록 확인"], ["6_참고자료/기타.md"])

    def put_md(self, name, marker):
        file = self.v / "6_참고자료" / (name + ".md")
        file.touch()
        self.add(file.parent / "자료목록.md", f"| {file.relative_to(self.v).as_posix()} | 표본 | 미상 | {marker} | 자료 |\n")

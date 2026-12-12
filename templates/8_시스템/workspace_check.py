"""Second Brain 5.1. Read-only checks for registered workspaces and one planned output."""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

PROJECT, TEAM = "3_프로젝트", "4_전문팀"
COLUMNS = {
    PROJECT: "키|이름·별칭|루트|시작 문서|관련 수첩|상태",
    TEAM: "키|이름|맡는 결과물|루트|시작 문서|새 작업 기본 위치|상태",
    "storage": "용도|허용 루트|작업 범위|판단 근거",
    "results": "회차|결과물|담당|다시 열 문서|검수한 완성본|확인일",
}
KEY = re.compile(r"[a-z][a-z0-9-]{0,47}")
RESERVED = {"0_원본", "1_파싱", "2_두뇌", "5_규범자료", "6_참고자료",
            "7_개인정보이미지", "8_시스템", "9_형식"}
MODES = {"활성", "참조", "중지"}
SCOPES = {"작업", "완성본", "조회"}


class Problem(ValueError):
    """Safe diagnostic, never includes the local absolute path or table contents."""


def check(condition, issue):
    if not condition:
        raise Problem(issue)


def check_link(path):
    # Some OneDrive placeholders are reparse points, but not junctions.
    try:
        tag = getattr(path.lstat(), "st_reparse_tag", 0)
    except FileNotFoundError:
        return
    check(not path.is_symlink() and tag != 0xA0000003, "링크·정션 확인 필요")


def parts(value):
    value = value.removesuffix("/")
    fields = value.split("/")
    if fields[0] == "..":
        prefix = "../"
    elif fields[0].startswith("@"):
        check(KEY.fullmatch(fields[0][1:]), "잘못된 별칭")
        prefix = fields[0] + "/"
    else:
        prefix = ""
    seq = fields[1:] if prefix else fields
    check(seq or prefix.startswith("@"), "루트 누락")
    for item in seq:
        check(item and item == item.strip() and not item.startswith((".", "@"))
              and not item.endswith(".") and not re.search(r'[\\:*?"<>|\x00-\x1f]', item)
              and not re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", item),
              "상대경로 형식 확인")
        check(item not in RESERVED, "보호 영역")
    return prefix, seq


def below(root, value):
    a, parent = parts(root)
    b, child = parts(value)
    return a == b and parent == child[:len(parent)]


def alias_map():
    location = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CONFIG_HOME")
    folder = Path(location) if location else Path.home() / ".config"
    src = folder / "second-brain" / "workspaces.json"
    if not src.is_file():
        return {}
    check_link(src)
    data = json.loads(src.read_text(encoding="utf-8-sig"))
    check(isinstance(data, dict), "별칭 설정 확인")
    return data


def resolve(vault, value):
    prefix, seq = parts(value)
    if prefix.startswith("@"):
        name = prefix[1:-1]
        setting = os.environ.get("SB_PATH_" + name.upper().replace("-", "_"))
        if not setting:
            setting = alias_map().get(name)
        check(isinstance(setting, str) and setting, "이 PC에서 연결 필요")
        base = Path(setting)
        check(base.is_absolute() and base.parent != base and base.is_dir(), "별칭 위치 확인")
        check_link(base)
        base = base.resolve(strict=True)
        check(not vault.is_relative_to(base) and not base.is_relative_to(vault), "별칭 범위 확인")
    else:
        base = vault.parent if prefix else vault
    current = base
    for name in seq:
        current = current / name
        check_link(current)
    real = current.resolve(strict=False)
    check(real == current and real.is_relative_to(base), "연결 범위 이탈")
    if prefix:
        check(not real.is_relative_to(vault), "외부 경로로 볼트 재진입")
    return real


def rows(path, schema):
    header = COLUMNS[schema].split("|")
    found = False
    separator = False
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip().startswith("|"):
            check(not found or not line.strip(), "표 밖의 행 확인")
            continue
        check(line.strip().endswith("|"), "표 행 끝 확인")
        cells = [x.strip().strip(chr(96)).strip() for x in line.strip()[1:-1].split("|")]
        check(len(cells) == len(header) and all(cells), "표 열 수 또는 빈칸 확인")
        if not found:
            check(cells == header, "표 제목 확인")
            found = True
        elif not separator:
            check(all(re.fullmatch(r":?-{3,}:?", x) for x in cells), "표 구분선 확인")
            separator = True
        else:
            yield cells
    check(separator, "목록 표 누락")


@dataclass(frozen=True)
class Entry:
    layer: str
    key: str
    root: str
    start: str
    extra: str
    mode: str

    def fields(self):
        if self.start != "-":
            yield self.start, "문서"
        if self.extra != "-":
            yield self.extra, "수첩" if self.layer == PROJECT else "기본 위치"

    def validate(self):
        check(KEY.fullmatch(self.key), "키 형식 확인")
        check(self.mode in MODES, "상태 확인")
        parts(self.root)
        check(self.root.rstrip("/") not in (PROJECT, TEAM), "목록 전체 지정 금지")
        for name, role in self.fields():
            if role == "수첩":
                check(re.fullmatch(r"2_두뇌/[^/\\:.]+\.md", name), "수첩 경로 확인")
                check(not Path(name).name.startswith(("팩트카드", "_")), "수첩 종류 확인")
            else:
                check(below(self.root, name), "등록 루트 이탈")

    def inspect(self, vault):
        root = resolve(vault, self.root)
        check(root.is_dir(), "이 PC에서 연결 필요")
        for name, role in self.fields():
            if role == "수첩":
                location = vault / name
                check_link(location.parent)
                check_link(location)
            else:
                location = resolve(vault, name)
                check(location.is_relative_to(root), "등록 루트 이탈")
            check(location.is_dir() if role == "기본 위치" else location.is_file(), role + " 확인")


def registry(vault, layer):
    result = {}
    p = resolve(vault, f"{layer}/목록.md")
    check(p.is_file(), "목록 누락")
    for row in rows(p, layer):
        obj = Entry(layer, row[0], *row[-4:])
        obj.validate()
        check(layer != TEAM or obj.key != "project", "예약된 팀 키")
        check(obj.key not in result, "키 중복")
        result[obj.key] = obj
    return result


def optional_rows(vault, key, filename, schema):
    p = resolve(vault, f"{PROJECT}/{key}/{filename}.md")
    if p.exists():
        yield from rows(p, schema)


def stores(vault, key):
    result = {}
    for label, root, access, _ in optional_rows(vault, key, "보관위치", "storage"):
        check(label not in result and access in SCOPES, "보관 용도·범위 확인")
        parts(root)
        check(root.rstrip("/") not in (PROJECT, TEAM), "목록 전체 지정 금지")
        result[label] = (root, access)
    return result


def results(vault, project, teams, storage):
    seen = set()
    for rec in optional_rows(vault, project.key, "결과목록", "results"):
        cycle, product, owner, editor, final, date = rec
        token = cycle, product, owner
        check(token not in seen, "같은 회차·작품 중복")
        seen.add(token)
        check(owner == "project" or owner in teams, "결과 담당 확인")
        allowed = [project.root] + [s[0] for s in storage.values()]
        if owner != "project":
            allowed.append(teams[owner].root)
        for name in (editor, final):
            if name != "-":
                check(any(below(a, name) for a in allowed), "결과 경로 이탈")
        check(editor != "-" and re.fullmatch(r"\d{4}-\d{2}-\d{2}|-", date), "결과 기록 확인")
        yield rec


def check_nested_scope(dest, registries, storage, final):
    """Check the registered namespace without opening unrelated workspaces."""
    prefix, seq = parts(dest)

    def contains(root):
        parent, names = parts(root)
        return (parent == prefix and len(seq) >= len(names)
                and Path(*seq[:len(names)]) == Path(*names))

    for entries in registries.values():
        for row in entries.values():
            if row.mode != "활성" and contains(row.root):
                raise Problem("참조 전용" if row.mode == "참조" else "사용 중지")
    for root, access in storage.values():
        if contains(root):
            check(access != "조회" and (access != "완성본" or final), "보관 범위 확인")


def target(vault, base, dest, verify=False, existing=False):
    check(below(base, dest), "허용 위치 밖")
    folder = resolve(vault, base)
    check(folder.is_dir(), "이 PC에서 연결 필요")
    path = resolve(vault, dest)
    check(path != folder and path.is_relative_to(folder), "목적지 확인")
    check(path.name.lower() not in {"agents.md", "claude.md", "목록.md", "_안내.md",
                                    "결과목록.md", "보관위치.md"}, "관리 파일 보호")
    if verify or existing:
        check(path.is_file(), "산출물 확인 필요")
    else:
        check(not path.exists(), "기존 대상 확인 필요")
    parent = path.parent
    while not parent.exists():
        parent = parent.parent
    check(parent.is_dir(), "상위 위치 확인")
    if not verify:
        check(os.access(parent, os.W_OK), "쓰기 권한 확인")
    return "파일 존재 확인" if verify else ("기존 작업 확인" if existing else "신규 경로 확인")


def run(vault, args):
    issues, selected, output = [], [], {}
    def issue(label, exc):
        reason = str(exc) if isinstance(exc, Problem) else "읽기·설정 확인"
        issues.append((label, reason))

    registries = {}
    for layer in (PROJECT, TEAM):
        try:
            registries[layer] = registry(vault, layer)
        except (OSError, ValueError, RuntimeError) as exc:
            registries[layer] = {}
            issue(layer, exc)

    projects, teams = registries.values()
    project, team = projects.get(args.project), teams.get(args.team)
    filtered = bool(args.project or args.team)
    if args.project and not project:
        issue(PROJECT, Problem("미등록 프로젝트"))
    if args.team and not team:
        issue(TEAM, Problem("미등록 팀"))
    storage = {}
    for row in (*projects.values(), *teams.values()):
        if filtered and row not in (project, team):
            continue
        label = row.layer + "/" + row.key
        if row.mode == "중지":
            if filtered:
                issue(label, Problem("사용 중지"))
            continue
        selected.append(row)
        try:
            if not args.local:
                row.inspect(vault)
            if row.layer != PROJECT:
                continue
            locations = stores(vault, row.key)
            if row == project:
                storage = locations
            for purpose, (base, access) in locations.items():
                if not args.local and (not filtered or purpose == args.store):
                    try:
                        check(resolve(vault, base).is_dir(), "이 PC에서 연결 필요")
                    except (OSError, ValueError, RuntimeError) as exc:
                        issue(label + "/보관", exc)
            for record in results(vault, row, teams, locations):
                cycle, product, owner, editor, final, date = record
                if not args.local and (not filtered or args.resume):
                    if args.resume and (cycle, product) != tuple(args.resume):
                        continue
                    if args.team and owner != args.team:
                        continue
                    check(owner == "project" or teams[owner].mode != "중지", "담당 중지")
                    for p in (editor, final):
                        if p != "-":
                            check(resolve(vault, p).is_file(), "기록된 파일 확인 필요")
                    if args.resume:
                        check("재개" not in output, "담당을 추가 지정")
                        output["재개"] = {"담당": owner, "편집": editor, "완성": final, "확인일": date}
        except (OSError, ValueError, RuntimeError) as exc:
            issue(label, exc)

    try:
        if args.resume:
            check("재개" in output, "재개 기록 미확인")
        if args.store:
            check(args.store in storage, "미등록 보관 용도")
        if args.dest and not issues:
            check(all(row.mode == "활성" for row in selected), "참조 전용")
            if args.store:
                base, access = storage[args.store]
                check(access != "조회" and (access != "완성본" or args.final), "보관 범위 확인")
            elif team:
                base = team.root if args.existing or args.verify else team.extra
                check(base != "-", "신규 작업 위치 확인")
            else:
                check(project and not storage, "사업별 보관 용도 지정 필요")
                base = project.root
            check_nested_scope(args.dest, registries, storage, args.final)
            output["경로 검사"] = target(vault, base, args.dest, args.verify, args.existing)
    except (OSError, ValueError, RuntimeError) as exc:
        issue("계획", exc)

    summary = {"프로젝트": len(projects), "전문팀": len(teams),
               "검사": "목록" if args.local else "연결",
               "확인 필요": dict(Counter(reason for _, reason in issues))}
    if not issues:
        summary.update(output)
    if args.details:
        summary["선택"] = [vars(row) for row in selected]
        summary["상세"] = issues
    return summary


def main():
    ap = argparse.ArgumentParser(description="등록된 프로젝트·전문팀 점검. 파일 생성·수정·외부 실행 없음")
    ap.add_argument("vault", type=Path, nargs="?", default=Path(__file__).resolve().parents[1])
    ap.add_argument("--local", action="store_true", help="로컬 목록의 형식만 검사")
    ap.add_argument("--details", action="store_true", help="등록 키와 상대경로 표시")
    ap.add_argument("--project", help="프로젝트 키")
    ap.add_argument("--team", help="전문팀 키")
    ap.add_argument("--store", help="프로젝트 보관 용도")
    ap.add_argument("--resume", nargs=2, metavar=("회차", "작품"))
    ap.add_argument("--dest", help="결과물의 볼트 기준 경로")
    ap.add_argument("--final", action="store_true", help="검수된 완성본 목적지")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--existing", action="store_true", help="기존 작업 대상 확인")
    group.add_argument("--verify", action="store_true", help="실제 저장 후 파일 존재 확인")
    args = ap.parse_args()
    if (args.local and (args.dest or args.resume or args.store)
            or (args.resume or args.store) and not args.project
            or (args.verify or args.existing or args.final) and not args.dest
            or args.dest and (args.resume or not (args.project or args.team))):
        ap.error("목록 점검과 저장·재개를 나누고, 담당 키와 검사할 대상을 지정하세요.")
    result = run(args.vault.resolve(), args)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["확인 필요"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

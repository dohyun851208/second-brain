"""Read-only inventory for a Second Brain vault. No network or document conversion."""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path, PurePosixPath

from holdout import manifests, reserved

RAW, PARSED, BRAIN = "0_원본", "1_파싱", "2_두뇌"
LIBRARIES = ("5_규범자료", "6_참고자료")
PRIVATE_IMAGE = re.compile(r"(서명|도장|신분증|통장[ _-]*사본|증명사진).*\.(png|jpe?g|webp)$", re.I)


def linked(path: Path) -> bool:
    # Junctions can cross into other layers. Cloud-only OneDrive files are
    # also reparse points, so filtering by the attribute alone loses files.
    return path.is_symlink() or getattr(path.lstat(), "st_reparse_tag", 0) == 0xA0000003


def inventory(root: Path, layer: str) -> dict[str, Path]:
    base = root / layer
    if not base.is_dir() or linked(base):
        raise ValueError(f"{layer} 폴더 누락 또는 외부 연결")
    files = {}

    def fail(error):
        raise error

    for directory, dirs, names in os.walk(base, onerror=fail):
        parent = Path(directory)
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "_지난판"
                   and not d.endswith(".images") and not linked(parent / d)
                   and not (layer in LIBRARIES and d == "images")]
        for name in names:
            p = parent / name
            if name.startswith(("_", ".", "~$")) or linked(p) or not p.is_file():
                continue
            files[p.relative_to(base).as_posix()] = p
    return files


def cells(line: str) -> list[str]:
    return [s.strip().strip("`").strip() for s in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def key(value: str, layer: str) -> str:
    if value.startswith("[[") and value.endswith("]]"):
        value = value[2:-2].split(r"\|")[0]
    link = re.fullmatch(r"\[.*?\]\((.+)\)", value)
    if link:
        value = link[1]
    return value.replace("\\", "/").removeprefix(f"{layer}/")


def stamp(value: str) -> int | None:
    try:
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    except (OSError, ValueError, OverflowError):
        return None


def header(path: Path) -> dict[str, str]:
    """Read only the generated header, never interpret YAML from a document."""
    fields = {}
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        if stream.readline(128).strip() != "---":
            return {}
        for _ in range(24):
            line = stream.readline(2048)
            if line.strip() == "---":
                return fields
            k, sep, v = line.partition(":")
            if sep:
                fields[k.strip()] = v.strip().strip("'\"")
    return {}


def check_library(root, layer, issues):
    files = inventory(root, layer)
    register = files.pop("자료목록.md", None)
    if not register:
        issues["목록 누락"].append(layer)
    registered = set()
    if register:
        for line in register.read_text(encoding="utf-8-sig").splitlines():
            row = cells(line)
            if line.startswith("|") and len(row) >= 5 and row[3]:
                # Some 4.x registers mark the source Markdown as its own parsed copy.
                source = key(row[0], layer)
                if (source.lower().endswith(".md")
                        and re.fullmatch(r"원본이\s*(?:md|마크다운)(?:라|이므로)?\s*파싱본\s*겸함", row[3], re.I)):
                    registered.add(source)
                else:
                    registered.add(key(row[3], layer))

    paired = set()
    for rel, path in files.items():
        if path.suffix.lower() != ".md":
            continue
        meta = header(path)
        if "원본" in meta and "원본-수정시각" in meta:
            source = (PurePosixPath(rel).parent / meta["원본"]).as_posix()
            if source not in files or source == rel:
                issues["자료 원본 확인"].append(f"{layer}/{rel}")
            else:
                paired.add(source)
                if stamp(meta["원본-수정시각"]) != int(files[source].stat().st_mtime):
                    issues["자료 재파싱"].append(f"{layer}/{source}")
        if rel not in registered:
            issues["자료 등록 확인"].append(f"{layer}/{rel}")
    for rel, path in files.items():
        if path.suffix.lower() != ".md" and rel not in paired:
            category = "이미지 용도 확인" if PRIVATE_IMAGE.search(rel) else "자료 파싱"
            issues[category].append(f"{layer}/{rel}")


def ledger_rows(ledger, raw, issues):
    rows = {}
    for n, line in enumerate(ledger.splitlines(), 1):
        if line.startswith("## "):
            break
        if not line.strip().startswith("|"):
            continue
        row = cells(line)
        if row[0] in ("원본 파일", "(아직 없음)") or re.fullmatch(r":?-+:?", row[0]):
            continue
        if len(row) != 6 or not row[0]:
            issues["대장 형식 확인"].append(f"대장 {n}행")
            continue
        source = key(row[0], RAW)
        if source in rows:
            issues["대장 중복"].append(f"대장 {n}행")
        rows[source] = row
        if source not in raw:
            issues["원본 누락"].append(f"대장 {n}행")
    return rows


def inspect_vault(root: Path) -> dict:
    agents = root / "AGENTS.md"
    if linked(agents):
        raise ValueError("AGENTS.md 외부 연결")
    version = re.search(r"시스템 버전: ([\d.]+)", agents.read_text(encoding="utf-8-sig"))
    if not version:
        raise ValueError("시스템 버전 없음")
    raw, parsed, brain = (inventory(root, name) for name in (RAW, PARSED, BRAIN))
    if "index.md" not in brain:
        raise ValueError("두뇌 색인 없음")
    index = brain["index.md"].read_text(encoding="utf-8-sig")
    modules, marker, ledger = index.partition("## 원본 반영 대장")
    if not marker or "| 원본 파일" not in ledger:
        raise ValueError("원본 반영 대장 형식 확인 필요")
    brain_version = re.search(r"두뇌 버전:\s*(v?[\d.]+)", modules)
    issues = defaultdict(list)
    registered = set()
    for line in modules.splitlines():
        if line.strip().startswith("|"):
            entry = key(cells(line)[0], BRAIN)
            if entry.endswith(".md"):
                registered.add(entry)
                if entry not in brain:
                    issues["모듈 누락"].append(f"색인 {len(registered)}번째 모듈")
    for entry in brain.keys() - registered - {"index.md"}:
        if entry.endswith(".md"):
            issues["미등록 모듈"].append(f"{BRAIN}/{entry}")
    rows, used = ledger_rows(ledger, raw, issues), set()
    destinations = Counter(key(row[3], PARSED) for row in rows.values())
    sets = manifests(root)
    held = 0
    for rel, path in raw.items():
        item = f"{RAW}/{rel}"
        if PRIVATE_IMAGE.search(rel):
            issues["이미지 용도 확인"].append(item)
            continue
        if rel not in rows:
            issues["신규"].append(item)
            continue
        _, _, modified, output, _, target = rows[rel]
        dest = key(output, PARSED)
        if dest in parsed:
            used.add(dest)
            if destinations[dest] > 1:
                issues["파싱본 중복"].append(item)
                continue
        if stamp(modified) is None:
            issues["수정시각 확인"].append(item)
        elif stamp(modified) != int(path.stat().st_mtime):
            issues["변경"].append(item)
        elif output.startswith("실패"):
            issues["파싱 실패"].append(item)
        elif dest not in parsed:
            issues["파싱본 누락"].append(item)
        elif target in ("", "-", "재증류 대기"):
            meta = header(parsed[dest])
            if (not dest.lower().endswith(".md") or "계약" in meta
                    or ("원본" in meta and key(meta["원본"], RAW) != rel)
                    or ("원본-수정시각" in meta and stamp(meta["원본-수정시각"]) != stamp(modified))):
                issues["파싱 출처 확인"].append(item)
            elif reserved(sets, rel, parsed[dest]):
                held += 1
            else:
                issues["증류 대기"].append(item)
    for rel in parsed.keys() - used:
        if rel.lower().endswith(".md"):
            issues["대장 연결 확인"].append(f"{PARSED}/{rel}")
    for layer in LIBRARIES:
        check_library(root, layer, issues)
    return {
        "system": version[1], "brain": brain_version[1] if brain_version else "?",
        "originals": len(raw), "modules": len(registered), "held_out": held,
        "counts": {k: len(v) for k, v in sorted(issues.items())},
        "details": {k: sorted(v) for k, v in sorted(issues.items())},
    }


def connection_summary(root):
    if not any((root / layer).exists() for layer in ("3_프로젝트", "4_전문팀")):
        return {"상태": "미설치"}
    from workspace_check import run
    return run(root.resolve(), argparse.Namespace(local=True, project=None, team=None,
               store=None, dest=None, details=False, resume=None))


def main():
    parser = argparse.ArgumentParser(description="볼트 대장 읽기 전용 점검")
    parser.add_argument("vault", nargs="?", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--details", action="store_true", help="로컬 점검용 상대경로 표시")
    args = parser.parse_args()
    try:
        result = inspect_vault(args.vault)
        result["workspaces"] = connection_summary(args.vault)
    except (OSError, ValueError) as exc:
        message = str(exc) if type(exc) is ValueError else type(exc).__name__
        parser.error(f"점검 불가 ({message}). 파일·폴더와 읽기 권한을 확인하세요.")
    if not args.details:
        result.pop("details")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""Split, present and score local Second Brain judgment tests. No model/network calls."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from holdout import digest, manifests, question, source_key, storage
from vault_status import (RAW, PARSED, BRAIN, PRIVATE_IMAGE, header, inventory,
                          key, ledger_rows, linked, stamp)


class Invalid(ValueError):
    """Messages safe for display without private file names."""


def write_once(path: Path, value):
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        raise Invalid("이미 저장된 세트 또는 결과입니다. 덮어쓰지 않습니다.")
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")


def pool(root: Path):
    agents = root / "AGENTS.md"
    if linked(agents) or not re.search(r"시스템 버전: [\d.]+", agents.read_text(encoding="utf-8-sig")):
        raise Invalid("세컨드브레인 볼트인지 확인하세요.")
    raw, parsed = inventory(root, RAW), inventory(root, PARSED)
    index = inventory(root, BRAIN)["index.md"].read_text(encoding="utf-8-sig")
    before, _, ledger = index.partition("## 원본 반영 대장")
    version = re.search(r"두뇌 버전:\s*(v?\d+\.\d+)\b", before)
    if not version or not ledger:
        raise Invalid("두뇌 버전과 원본 반영 대장을 확인하세요.")
    issues = defaultdict(list)
    rows = ledger_rows(ledger, raw, issues)
    if issues:
        raise Invalid("대장의 누락·중복·형식 오류를 먼저 해결하세요.")
    candidates = defaultdict(list)
    excluded, seen = set(), set()
    skipped = 0
    for source, (_, kind, modified, out, _, target) in rows.items():
        if Path(source).suffix.lower() not in (".md", ".txt") or PRIVATE_IMAGE.search(source):
            continue
        if "대화" not in kind and kind.lower() not in ("chat", "conversation", "llm"):
            continue
        dest = key(out, PARSED)
        if dest not in parsed or not dest.lower().endswith(".md"):
            raise Invalid("대화 파싱본 누락이나 파싱 실패를 먼저 해결하세요.")
        if dest in seen:
            raise Invalid("파싱본을 공유하는 대장 행이 있습니다.")
        seen.add(dest)
        path = parsed[dest]
        meta = header(path)
        if (key(meta.get("원본", ""), RAW) != source or "계약" in meta
                or stamp(modified) != int(raw[source].stat().st_mtime)
                or stamp(meta.get("원본-수정시각", "")) != stamp(modified)):
            raise Invalid("대화의 원본 연결·계약·수정시각을 먼저 점검하세요.")
        case = question(path.read_text(encoding="utf-8-sig"))
        if case is None:
            skipped += int(target in ('', '-'))
            continue
        if target not in ("", "-"):
            excluded.add(case["group"])
            continue
        candidates[case["group"]].append(dict(case, source=source_key(source)))
    # Exclude problems used for learning and ambiguous duplicates. Copies of
    # a held-out problem are excluded from training by vault_status as well.
    valid = {}
    for group, copies in candidates.items():
        if group in excluded or len({c["body"] for c in copies}) != 1:
            skipped += len(copies)
            continue
        valid[group] = sorted(copies, key=lambda c: c["source"])
    return version[1], valid, skipped


def split(root, name, percent):
    if not 1 <= percent <= 100:
        raise Invalid("분할 비율은 1~100입니다.")
    sets = manifests(root)
    if name in sets:
        raise Invalid("이미 존재하는 세트입니다.")
    _, groups, skipped = pool(root)
    taken = {r["group"] for rows in sets.values() for r in rows}
    sources = {r["source"] for rows in sets.values() for r in rows}
    eligible = [g for g, copies in groups.items() if g not in taken
                and not any(c["source"] in sources for c in copies)]
    if not eligible:
        raise Invalid("미반영 대화에서 검증 가능한 독립 선택 사례를 찾지 못했습니다.")
    n = max(1, (len(eligible) * percent + 50) // 100)
    if percent < 100 and n >= len(eligible):
        raise Invalid("분할할 독립 사례가 부족합니다. 기존 두뇌만 평가할 때는 --percent 100을 쓰세요.")
    # Select by problem hash, independent of file names, answer and directory order.
    selected = sorted(eligible)[:n]
    rows = [{k: groups[g][0][k] for k in ("source", "group", "body")} for g in selected]
    write_once(storage(root) / f"{name}.split.json", rows)
    return {"eligible_groups": len(eligible), "held_out_groups": n,
            "remaining_groups": len(eligible)-n, "skipped_pending_files": skipped}


def load_quiz(root, name):
    rows = manifests(root).get(name)
    if not rows:
        raise Invalid("세트가 없습니다.")
    version, groups, _ = pool(root)
    quiz = {}
    if len({r["group"] for r in rows}) != len(rows):
        raise Invalid("세트에 중복 문제가 있습니다.")
    for i, row in enumerate(rows, 1):
        case = next((c for c in groups.get(row["group"], [])
                     if all(c[k] == row[k] for k in ("body", "source"))), None)
        if not case:
            raise Invalid("검증 자료가 바뀌었거나 학습에 사용되었습니다. 채점을 중단합니다.")
        quiz[f"Q{i:03d}"] = case
    fingerprint = digest(json.dumps(rows, sort_keys=True))
    return version, quiz, fingerprint


def metric(hits):
    counts = Counter(hits)
    n = sum(counts.values())
    covered = n - counts["abstain"]
    return {"total": n, "correct": counts["hit"], "wrong": counts["miss"],
            "abstain": counts["abstain"], "accuracy_pct": round(100*counts["hit"]/n, 2),
            "coverage_pct": round(100*covered/n, 2),
            "answered_accuracy_pct": round(100*counts["hit"]/covered, 2) if covered else None}


def score(quiz, entries):
    predictions = {}
    for entry in entries:
        qid, _, choice = entry.partition("=")
        if qid not in quiz or qid in predictions:
            raise Invalid("알 수 없거나 중복된 문제 ID입니다.")
        if choice != "?" and choice not in quiz[qid]["public"]["options"]:
            raise Invalid("선택지 기호 또는 ?를 입력하세요.")
        predictions[qid] = choice
    if predictions.keys() != quiz.keys():
        raise Invalid("빠진 예측이 있습니다. 판단을 보류한 문항도 ?로 제출하세요.")
    domains, outcomes = defaultdict(list), {}
    for qid, case in quiz.items():
        pick = predictions[qid]
        result = "abstain" if pick == "?" else "hit" if pick == case["answer"] else "miss"
        domains[case["public"]["domain"]].append(result)
        outcomes[qid] = result
    return {"overall": metric(outcomes.values()),
            "domains": {d: metric(hits) for d, hits in sorted(domains.items())},
            "outcomes": outcomes}


def report_path(root, name, version):
    if not re.fullmatch(r"v?\d+\.\d+", version):
        raise Invalid("두뇌 버전은 색인의 v1.0 같은 형식으로 입력하세요.")
    return storage(root) / f"{name}.{version}.score.json"


def compare_reports(root, name, old, new):
    if old == new:
        raise Invalid("서로 다른 두뇌 버전을 선택하세요.")
    reports = []
    for version in (old, new):
        path = report_path(root, name, version)
        if not path.is_file() or linked(path):
            raise Invalid("저장된 두 버전의 결과가 필요합니다.")
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["brain"] != version:
            raise Invalid("기록과 요청한 버전이 다릅니다.")
        reports.append(report)
    a, b = reports
    if a["set_hash"] != b["set_hash"] or a["outcomes"].keys() != b["outcomes"].keys():
        raise Invalid("검증 세트가 달라 비교할 수 없습니다.")

    def difference(before, after):
        return {k: round(after[k] - before[k], 2) for k in ("accuracy_pct", "coverage_pct")}

    return {"versions": [old, new], "total": a["overall"]["total"],
            "change_pp": difference(a["overall"], b["overall"]),
            "domain_change_pp": {k: difference(v, b["domains"][k]) for k, v in a["domains"].items()},
            "gained": [q for q, v in a["outcomes"].items() if v != "hit" and b["outcomes"][q] == "hit"],
            "lost": [q for q, v in a["outcomes"].items() if v == "hit" and b["outcomes"][q] != "hit"]}


def run(root, args):
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", args.name):
        raise Invalid("세트 ID는 영문 소문자로 시작하는 짧은 영문 소문자·숫자·하이픈·밑줄 조합입니다.")
    if args.action == "split":
        return split(root, args.name, args.percent)
    if args.action == "compare":
        return compare_reports(root, args.name, args.old, args.new)
    version, quiz, fingerprint = load_quiz(root, args.name)
    closed = storage(root) / f"{args.name}.closed.json"
    if args.action == "review":
        path = report_path(root, args.name, args.brain)
        if not path.is_file() or linked(path):
            raise Invalid("검토할 두뇌 버전의 채점 기록이 없습니다.")
        record = json.loads(path.read_text(encoding="utf-8"))
        if record["brain"] != args.brain or record["set_hash"] != fingerprint:
            raise Invalid("채점 기록과 검증 세트가 다릅니다.")
        if not closed.exists():
            write_once(closed, {"set_hash": fingerprint})
        return {"closed": True, "review": {
            q: dict(case["public"], actual=case["answer"], result=record["outcomes"][q])
            for q, case in quiz.items() if record["outcomes"][q] != "hit"
        }}
    if closed.exists():
        raise Invalid("정답 검토로 종료된 세트입니다. 새 검증 자료를 사용하세요.")
    if args.action == "quiz":
        return {"brain": version, "questions": {k: v["public"] for k, v in quiz.items()}}
    if version != args.brain:
        raise Invalid("문제를 연 뒤 두뇌 버전이 변경되었습니다.")
    report = dict(brain=version, set_hash=fingerprint, **score(quiz, args.entries))
    write_once(report_path(root, args.name, version), report)
    return report


def main():
    parser = argparse.ArgumentParser(description="세컨드브레인 판단력 검증")
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("split", "quiz", "score", "compare", "review"):
        sub = commands.add_parser(action)
        sub.add_argument("name")
        if action == "split":
            sub.add_argument("--percent", type=int, default=20)
        elif action == "score":
            sub.add_argument("brain")
            sub.add_argument("entries", nargs="+", help="Q001=B Q002=? ...")
        elif action == "review":
            sub.add_argument("brain")
            sub.add_argument("--close", action="store_true", required=True,
                             help="검증을 종료하고 오답·보류의 실제 선택을 확인합니다.")
        elif action == "compare":
            sub.add_argument("old")
            sub.add_argument("new")
    args = parser.parse_args()
    try:
        output = run(Path(__file__).resolve().parents[1], args)
    except Invalid as exc:
        parser.error(str(exc))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        parser.error("볼트, 대장, 검증 기록의 형식과 접근 권한을 확인하세요.")
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""Read-only structural checks for selected judgment modules, including legacy rules."""
from __future__ import annotations

import argparse
import json
import re
from datetime import date
from pathlib import Path

HEADING = re.compile(r"^### 규칙\s+([A-Z]+-\d+|\d+)(?=[.\s]|$)", re.M)
FIELD = re.compile(r"^- ([^:\n]+):[ \t]*(.*)$", re.M)


def event_ids(value, warnings):
    if not value or value == "없음":
        return set()
    parts = [item.strip() for item in value.split(",")]
    if any(not re.fullmatch(r"E-\d+", item) for item in parts):
        warnings.append("사건 ID 형식 확인")
    if len(set(parts)) < len(parts):
        warnings.append("중복 사건")
    return set(item for item in parts if re.fullmatch(r"E-\d+", item))


def review(text: str, now: date) -> list[dict]:
    content = re.split(r"^## 규칙[ \t]*$", text, maxsplit=1, flags=re.M)[-1]
    content = re.split(r"^## ", content, maxsplit=1, flags=re.M)[0]
    starts = list(HEADING.finditer(content))
    rows = []
    for i, title in enumerate(starts):
        block = content[title.end():starts[i+1].start() if i+1 < len(starts) else None]
        fields = {k: v.strip() for k, v in FIELD.findall(block)}
        rid = title[1]
        warnings = []
        state = fields.get("상태", "구양식" if rid.isdigit() else "미확인")
        if state not in {"활성", "보류", "만료", "구양식"}:
            state = "미확인"
            warnings.append("상태 확인")
        if state != "구양식":
            for key in ("일반화", "적용 조건", "예외 조건", "충돌 시 우선순위", "지지 사례",
                        "반례", "확신도", "마지막 확인일", "유효 기한", "출처"):
                if not fields.get(key):
                    warnings.append(f"{key} 누락")
        pro = event_ids(fields.get("지지 사례"), warnings)
        con = event_ids(fields.get("반례"), warnings)
        if pro & con:
            warnings.append("지지·반례 중복")
        if fields.get("확신도") in ("높음", "중간"):
            if not re.search(r"^ *>\s*\S", block, re.M) or not fields.get("출처"):
                warnings.append("원문·출처 확인")
            if state != "구양식" and len(pro) < 2:
                warnings.append("독립 근거 부족")
        for key, unknown in (("마지막 확인일", "미확인"), ("유효 기한", "미지정")):
            value = fields.get(key)
            if not value or value == unknown:
                continue
            try:
                when = date.fromisoformat(value)
            except ValueError:
                warnings.append(f"{key} 형식 확인")
                continue
            if key == "유효 기한" and when < now and state != "만료":
                warnings.append("기한 경과")
                state = "만료"
            if key == "마지막 확인일" and state != "만료":
                if when > now:
                    warnings.append("미래 확인일")
                elif (when.year + 1, when.month, when.day) < (now.year, now.month, now.day):
                    warnings.append("1년 경과 재확인 후보")
        rows.append(dict(id=rid, status=state, support=len(pro), counter=len(con), warnings=warnings))
    return rows


def check(root: Path, modules: list[str], now: date) -> list[dict]:
    base = root.resolve() / "2_두뇌"
    result, seen = [], {}
    for n, name in enumerate(modules, 1):
        rel = Path(name)
        if (rel.is_absolute() or rel.drive or not rel.parts or rel.parts[0] != base.name
                or ".." in rel.parts or rel.suffix != ".md" or rel.name == "index.md"
                or rel.name.startswith(("팩트카드", "_", "."))):
            raise ValueError
        path = (root / rel).resolve()
        if not path.is_relative_to(base) or path.name.startswith("팩트카드"):
            raise ValueError
        text = path.read_text(encoding="utf-8-sig")
        if not re.search(r"^## 규칙[ \t]*$", text, re.M):
            raise ValueError
        for row in review(text, now):
            row["module"] = n
            key = (n if row["id"].isdigit() else None, row["id"])
            if key in seen:
                row["warnings"].append("규칙 ID 중복")
                seen[key]["warnings"].append("규칙 ID 중복")
            seen[key] = row
            result.append(row)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="선택한 판단 모듈의 규칙 점검")
    parser.add_argument("modules", nargs="+")
    args = parser.parse_args()
    try:
        result = check(Path(__file__).resolve().parents[1], args.modules, date.today())
    except (ValueError, OSError):
        parser.error("2_두뇌/ 아래 규칙 모듈과 규칙 섹션을 확인하세요.")
    print(json.dumps(result, ensure_ascii=False, indent=2))

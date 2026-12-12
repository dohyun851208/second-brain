"""Blind judgment cases. Only hashes of held-out conversations enter the split file."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

from dialogue import LABEL, body_start, spans

STORE = "_판단검증"
DOMAINS = ("수업설계", "웹앱-코딩", "글쓰기", "행정", "공통", "기타")
OPTION = re.compile(r"^[-* ]*([A-F1-6])[.)．:：]\s*(\S.*)$")
CHOICE = re.compile(
    r"^(?:최종\s*선택\s*[:：]\s*)?([A-F1-6])(?:\s*(?:번|안))?"
    r"(?:\s*(?:으로|로)?\s*(?:할게요?|해\s*줘요?|선택합니다|하자|부탁해요))?[.!。]?$"
)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalized(s: str) -> str:
    return " ".join(unicodedata.normalize("NFC", s).casefold().split())


def source_key(source: str) -> str:
    return digest(normalized(source))


def question(text: str) -> dict | None:
    """Accept only a user context, labelled options, and an explicit final user choice."""
    lines = text.splitlines()
    start = body_start(lines)
    blocks = spans(text)
    if len(blocks) < 3 or [b["role"] for b in blocks[-3:]] != ["user", "assistant", "user"]:
        return None
    if blocks[-1]["end"] != blocks[-1]["start"] or any(
        line.strip() for line in lines[blocks[-1]["end"]:]
    ):
        return None
    turns = []
    for b in blocks[-3:]:
        region = lines[b["start"]-1:b["end"]]
        marker = LABEL.match(region[0])
        if marker and marker[2] is not None:
            region[0] = marker[2]
        elif re.match(r"^\[[^\]]+\]\s+", region[0]):
            region[0] = region[0].split("]", 1)[1].strip()
        turns.append(region)
    context, options, answer = turns
    match = CHOICE.fullmatch(answer[0].strip())
    if not match:
        return None
    choices = {}
    for line in options:
        option = OPTION.match(line.strip())
        if not option or option[1] in choices:
            return None
        choices[option[1]] = option[2]
    n = len(choices)
    if (n < 2 or "".join(choices) not in ("ABCDEF"[:n], "123456"[:n])
            or match[1] not in choices or len(set(map(normalized, choices.values()))) != n):
        return None
    domain = "기타"
    question_text = "\n".join(context).strip()
    for tag in DOMAINS:
        if question_text.startswith(f"[{tag}]"):
            domain = tag
            question_text = question_text[len(tag)+2:].strip()
            break
    if not question_text or re.search(r"최종\s*선택|정답\s*[:：]|채택\s*[:：]", "\n".join(context + options)):
        return None
    # Keep copies of the same problem together even if labels or their order change.
    group = [normalized(question_text), sorted(map(normalized, choices.values()))]
    return {
        "group": digest(json.dumps(group, ensure_ascii=False)),
        "body": digest("\n".join(lines[start:]).strip()),
        "public": {"domain": domain, "context": question_text, "options": choices},
        "answer": match[1],
    }


def storage(root: Path) -> Path:
    folder = root.resolve() / "8_시스템" / STORE
    if folder.resolve() != folder:
        raise ValueError("검증 폴더의 연결 경로를 확인하세요.")
    return folder


def manifests(root: Path) -> dict:
    folder = storage(root)
    sets = {}
    if not folder.exists():
        return sets
    if not folder.is_dir():
        raise ValueError("검증 기록 폴더가 필요합니다.")
    for path in sorted(folder.iterdir()):
        if not path.name.endswith(".split.json"):
            continue
        if path.resolve() != path:
            raise ValueError("분할 파일의 연결 경로를 확인하세요.")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list) or not data:
            raise ValueError("빈 검증 세트입니다.")
        for row in data:
            if not isinstance(row, dict) or not all(
                isinstance(row.get(k), str) and re.fullmatch("[0-9a-f]{64}", row[k])
                for k in ("source", "body", "group")
            ):
                raise ValueError("검증 세트 형식이 잘못되었습니다.")
        sets[path.name.removesuffix(".split.json")] = data
    if not sets:
        raise ValueError("검증 폴더에 분할 기록이 없습니다.")
    for path in folder.glob("*.score.json"):
        if path.name.split(".")[0] not in sets:
            raise ValueError("결과와 짝이 되는 검증 세트가 없습니다.")
    return sets


def reserved(sets: dict, source: str, parsed: Path) -> bool:
    if not sets:
        return False
    held = [row for rows in sets.values() for row in rows]
    if any(row["source"] == source_key(source) for row in held):
        return True
    if Path(source).suffix.lower() not in (".md", ".txt") or parsed.suffix.lower() != ".md":
        return False
    case = question(parsed.read_text(encoding="utf-8-sig"))
    return bool(case and any(row["group"] == case["group"] for row in held))

"""Locate speaker spans in labelled Markdown. Output contains line numbers only."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROLES = {
    "user": ("user", "human", "사용자", "나", "you said", "나의 말"),
    "assistant": ("assistant", "ai", "chatgpt", "claude", "codex", "어시스턴트", "chatgpt said", "chatgpt의 말"),
    "other": ("system", "developer", "tool", "시스템", "도구"),
}
LABELS = {label: role for role, labels in ROLES.items() for label in labels}
NAMES = "|".join(map(re.escape, sorted(LABELS, key=len, reverse=True)))
LABEL = re.compile(
    rf"^(?:#{{1,6}}\s+)?(?:\*\*)?\[?({NAMES})\]?(?:\*\*)?"
    rf"(?:\s*[:：](?:\*\*)?\s*(.*)|\s*)$", re.I
)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def body_start(lines: list[str]) -> int:
    if lines and lines[0].strip() == "---":
        for i, line in enumerate(lines[1:25], 1):
            if line.strip() == "---":
                return i + 1
        raise ValueError("파싱본 머리말 끝을 확인하세요.")
    return 0


def spans(text: str) -> list[dict]:
    """Only explicit speaker markers change the current role. No semantic inference."""
    lines = text.splitlines()
    fence = ""
    result = []
    role = "unknown"
    for i in range(body_start(lines), len(lines)):
        line = lines[i]
        if fence:
            if re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}\s*", line):
                fence = ""
            continue
        opening = FENCE.match(line)
        if opening:
            fence = opening[1]
            continue
        if not line.strip() or line.lstrip().startswith(">") or line.startswith(("    ", "\t")):
            continue
        marker = re.sub(r"^\[([^\]]+)\]\s+(?![:：])", r"[\1]: ", line)
        match = LABEL.match(marker)
        if match and (match[2] is not None or line.startswith(("#", "**", "["))):
            role = LABELS[match[1].casefold()]
            if not match[2] or match[2].startswith((">", "```", "~~~")):
                if match[2] and FENCE.match(match[2]):
                    fence = FENCE.match(match[2])[1]
                continue
        if result and result[-1]["role"] == role and result[-1]["end"] == i and not match:
            result[-1]["end"] += 1
        else:
            result.append({"role": role, "start": i + 1, "end": i + 1})
    return result


def parsed_file(root: Path, rel: str) -> Path:
    base = root.resolve() / "1_파싱"
    path = Path(rel)
    if path.is_absolute() or path.drive or not path.parts or path.parts[0] != base.name:
        raise ValueError("볼트 기준 1_파싱/ 경로가 필요합니다.")
    if path.suffix.lower() != ".md" or any(
        p.startswith(".") or p.endswith(".images") for p in path.parts
    ) or path.name.startswith("_"):
        raise ValueError("파싱본 Markdown만 지정하세요.")
    candidate = (root / path).resolve()
    if not candidate.is_relative_to(base) or not candidate.is_file():
        raise ValueError("파싱본 경로를 확인하세요.")
    return candidate


def main():
    parser = argparse.ArgumentParser(description="명시된 화자별 본문 행 범위만 표시")
    parser.add_argument("source")
    args = parser.parse_args()
    try:
        path = parsed_file(Path(__file__).resolve().parents[1], args.source)
        print(json.dumps(spans(path.read_text(encoding="utf-8-sig"))))
    except (OSError, ValueError):
        parser.error("1_파싱/ 아래 대화 파싱본과 머리말을 확인하세요.")


if __name__ == "__main__":
    main()

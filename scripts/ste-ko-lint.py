#!/usr/bin/env python3
"""asd-ste100-ko 검사기.

기계로 셀 수 있는 규칙 두 개만 검사한다.

- sentence-length: 지시문은 15어절, 설명문은 20어절을 넘지 않는다.
- double-passive: "되어지다", "보여지다" 같은 이중 피동을 쓰지 않는다.

내용 보존, 강도 표현, 모호한 구절은 검사하지 않는다. 위반 0건은 위 두 규칙에
걸린 문장이 없다는 뜻이고, 다시 쓴 글이 원문과 같은 뜻이라는 보증이 아니다.

표준 라이브러리만 쓴다. Python 3.9 이상.
"""

import argparse
import json
import re
import sys

MAX_INSTRUCTION = 15
MAX_DESCRIPTION = 20

HANGUL = re.compile(r"[가-힣]")
WORD = re.compile(r"[가-힣A-Za-z0-9]")
FENCE = re.compile(r"^\s*(```|~~~)")
LIST_MARKER = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
QUOTE_MARKER = re.compile(r"^\s*(?:>\s?)+")
INLINE_CODE = re.compile(r"`[^`\n]+`")
LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
SENTENCE_END = re.compile(r"(?<=[.?!])[\"')\]]*\s+")
INSTRUCTION_END = re.compile(
    r"(?:세요|십시오|시오|해줘|해 줘|줘|해라|하라|마라|말 것|할 것|합시다|하자)[.!]?[\"')\]]*$"
)
# "지"나 "져"로 시작하는 음절(지, 진, 질, 집, 져, 졌 ...)이 뒤따르면 이중 피동이다.
DOUBLE_PASSIVE = re.compile(r"(?:되어|보여|쓰여|나뉘어)[지-짛져-졓]")


def strip_front_matter(lines):
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return [""] * (i + 1) + lines[i + 1:]
    return lines


def paragraphs(text):
    """(시작 줄 번호, 문단 글) 쌍을 낸다. 코드 블록, 제목, 표, 태그 줄은 건너뛴다."""
    lines = strip_front_matter(text.splitlines())
    in_fence = False
    buf, start = [], 0

    def flush():
        nonlocal buf
        if buf:
            yield_value = (start, " ".join(buf))
            buf = []
            return yield_value
        return None

    for number, raw in enumerate(lines, 1):
        if FENCE.match(raw):
            in_fence = not in_fence
            done = flush()
            if done:
                yield done
            continue
        if in_fence:
            continue
        line = QUOTE_MARKER.sub("", raw)
        stripped = line.strip()
        skip = (
            not stripped
            or stripped.startswith("#")
            or stripped.startswith("|")
            or stripped.startswith("<")
            or stripped.startswith("{{")
            or stripped.startswith("{%")
        )
        is_item = bool(LIST_MARKER.match(line))
        if skip or is_item:
            done = flush()
            if done:
                yield done
        if skip:
            continue
        if not buf:
            start = number
        buf.append(LIST_MARKER.sub("", line).strip())
    done = flush()
    if done:
        yield done


def clean(sentence):
    sentence = LINK.sub(r"\1", sentence)
    sentence = INLINE_CODE.sub("CODE", sentence)
    return sentence.replace("**", "").replace("__", "").strip()


def sentences(text):
    """(줄 번호, 문장) 쌍을 낸다. 한글이 없는 문장은 건너뛴다."""
    for start, paragraph in paragraphs(text):
        for part in SENTENCE_END.split(clean(paragraph)):
            part = part.strip()
            if part and HANGUL.search(part):
                yield start, part


def count_eojeol(sentence):
    """어절 수. 글자나 숫자가 하나 이상 있는 공백 단위 토큰을 센다.

    백틱으로 감싼 코드는 길이와 상관없이 한 어절로 센다.
    """
    return sum(1 for token in sentence.split() if WORD.search(token))


def is_instruction(sentence):
    return bool(INSTRUCTION_END.search(sentence.rstrip()))


def lint(text, max_instruction=MAX_INSTRUCTION, max_description=MAX_DESCRIPTION):
    findings, lengths = [], []
    for line, sentence in sentences(text):
        size = count_eojeol(sentence)
        kind = "instruction" if is_instruction(sentence) else "description"
        lengths.append((kind, size))
        limit = max_instruction if kind == "instruction" else max_description
        if size > limit:
            label = "지시문" if kind == "instruction" else "설명문"
            findings.append({
                "rule": "sentence-length",
                "line": line,
                "message": f"{label} {size}어절 (기준 {limit}어절)",
                "sentence": sentence,
            })
        for match in DOUBLE_PASSIVE.finditer(sentence):
            findings.append({
                "rule": "double-passive",
                "line": line,
                "message": f"이중 피동 \"{match.group(0)}\"",
                "sentence": sentence,
            })
    return findings, lengths


def percentile(values, fraction):
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * fraction))]


def stats(lengths, max_instruction, max_description):
    result = {}
    for kind, limit in (("instruction", max_instruction), ("description", max_description)):
        sizes = [size for k, size in lengths if k == kind]
        within = sum(1 for size in sizes if size <= limit)
        result[kind] = {
            "sentences": len(sizes),
            "median": percentile(sizes, 0.5),
            "p90": percentile(sizes, 0.9),
            "max": max(sizes) if sizes else 0,
            "limit": limit,
            "within_limit": within,
            "within_limit_ratio": round(within / len(sizes), 3) if sizes else None,
        }
    return result


def selftest():
    assert count_eojeol("서버를 재시작하세요.") == 2
    assert count_eojeol("`health` 엔드포인트를 호출하세요.") == 3
    assert count_eojeol("값은 - 기본으로 - 30초입니다.") == 3
    assert is_instruction("서버를 재시작하세요.")
    assert is_instruction("빌드를 실행해줘.")
    assert not is_instruction("재시작에는 약 2분이 걸립니다.")

    text = "서버를 재시작하세요. 재시작에는 약 2분이 걸립니다.\n"
    assert lint(text)[0] == []
    assert [s for _, s in sentences(text)] == [
        "서버를 재시작하세요.", "재시작에는 약 2분이 걸립니다."]

    long_instruction = " ".join(["파일을"] * 15) + " 여세요."
    assert [f["rule"] for f in lint(long_instruction)[0]] == ["sentence-length"]
    long_description = " ".join(["값이"] * 20) + " 바뀝니다."
    assert [f["rule"] for f in lint(long_description)[0]] == ["sentence-length"]
    ok_description = " ".join(["값이"] * 19) + " 바뀝니다."
    assert lint(ok_description)[0] == []

    assert [f["rule"] for f in lint("캐시 문제로 보여집니다.")[0]] == ["double-passive"]
    assert lint("캐시 문제로 보입니다.")[0] == []
    # 강도 표현은 내용이므로 검사하지 않는다.
    assert lint("요청이 실패했을 수 있습니다.")[0] == []

    fenced = "```\n" + long_instruction + "\n```\n설정 파일을 여세요.\n"
    assert lint(fenced)[0] == []
    listed = "1. 파일을 여세요.\n2. 3행을 읽으세요.\n"
    assert len(list(sentences(listed))) == 2
    assert lint("---\ntitle: " + long_description + "\n---\n본문입니다.\n")[0] == []
    print("selftest ok")


def main(argv=None):
    parser = argparse.ArgumentParser(description="asd-ste100-ko 검사기")
    parser.add_argument("files", nargs="*", help="검사할 파일. 없거나 '-'이면 표준 입력")
    parser.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    parser.add_argument("--stats", action="store_true", help="문장 길이 분포를 출력")
    parser.add_argument("--max-instruction", type=int, default=MAX_INSTRUCTION)
    parser.add_argument("--max-description", type=int, default=MAX_DESCRIPTION)
    parser.add_argument("--baseline", type=int, default=0, help="허용할 위반 수")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)

    if args.selftest:
        selftest()
        return 0

    sources = args.files or ["-"]
    all_findings, all_lengths = [], []
    for source in sources:
        if source == "-":
            text = sys.stdin.read()
        else:
            with open(source, encoding="utf-8") as handle:
                text = handle.read()
        findings, lengths = lint(text, args.max_instruction, args.max_description)
        for finding in findings:
            finding["file"] = source
        all_findings.extend(findings)
        all_lengths.extend(lengths)

    summary = stats(all_lengths, args.max_instruction, args.max_description)
    if args.json:
        payload = {"violations": len(all_findings), "findings": all_findings}
        if args.stats:
            payload["stats"] = summary
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for finding in all_findings:
            print(f"{finding['file']}:{finding['line']}: [{finding['rule']}] {finding['message']}")
            print(f"    {finding['sentence']}")
        if args.stats:
            for kind, label in (("instruction", "지시문"), ("description", "설명문")):
                row = summary[kind]
                print(
                    f"{label}: {row['sentences']}문장, 중앙값 {row['median']}어절, "
                    f"90% 지점 {row['p90']}어절, 최대 {row['max']}어절, "
                    f"기준({row['limit']}어절) 이하 {row['within_limit']}문장"
                )
        print(f"위반 {len(all_findings)}건")
    return 1 if len(all_findings) > args.baseline else 0


if __name__ == "__main__":
    sys.exit(main())

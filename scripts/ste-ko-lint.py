#!/usr/bin/env python3
"""asd-ste100-ko 검사기.

기계로 셀 수 있는 규칙만 검사한다.

- sentence-length: 지시문은 15어절, 설명문은 20어절을 넘지 않는다.
- double-passive: "되어지다", "보여지다" 같은 이중 피동을 쓰지 않는다.
- review-format: `확인 필요:` 줄은 `- "구절": 뜻 / 뜻`이나 `- "구절": … 원문에 없음` 꼴이다.
- keep-format: `그대로 둠:` 줄은 `그대로 둠: "문장" 이유` 꼴이다.

내용 보존, 강도 표현, 조건의 범위, 모호한 구절은 검사하지 않는다. 위반 0건은
위 규칙에 걸린 문장이 없다는 뜻이고, 다시 쓴 글이 원문과 같은 뜻이라는
보증이 아니다.

지시문은 문장 끝의 꼴로 가린다. "~하세요", "~해줘", "~하라", "~할 것",
"~해야 한다", "~하지 마", "~해야 해", "~하면 안 돼", "~ 바람"으로 끝나는 문장이
지시문이다. "~한다", "~합니다"로 끝나는 지시는
설명문으로 센다. 그런 글에는 --all-instructions를 쓴다.

종료 코드: 0은 위반이 허용 수 이하, 1은 위반이 허용 수 초과, 2는 입력 오류.

표준 라이브러리만 쓴다. Python 3.9 이상.
"""

import argparse
import json
import math
import re
import statistics
import sys

MAX_INSTRUCTION = 15
MAX_DESCRIPTION = 20

BREAK = "\x1e"  # 문단 안에서 문장이 반드시 끝나는 자리

HANGUL = re.compile(r"[가-힣]")
WORD = re.compile(r"[가-힣A-Za-z0-9]")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^\s{0,3}#{1,6}(?:\s|$)")
RULE_LINE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
LIST_MARKER = re.compile(
    r"^\s*(?:[-*+]|\d+[.)]|\(\d+\)|[가나다라마바사아자차카타파하][.)])\s+")
TASK_BOX = re.compile(r"^\[[ xX]\]\s+")
CALLOUT = re.compile(r"^\[![A-Za-z]+\]\s*")
QUOTE_MARKER = re.compile(r"^\s*(?:>\s?)+")
FRONT_MATTER_KEY = re.compile(r"^[A-Za-z_][\w-]*\s*:")
INLINE_CODE = re.compile(r"``.+?``|`[^`\n]+`")
TEMPLATE_VARIABLE = re.compile(r"\{\{[^{}\n]+\}\}")
# 입력하거나 복사할 문자열만 보호한다. 서술을 인용한 문장은 계속 검사한다.
LITERAL_ARGUMENT = re.compile(
    r"""(?:"[^"\n]*"|'[^'\n]*'|“[^”\n]*”|‘[^’\n]*’)"""
    r"(?=\s*(?:(?:이?라고|을|를)\s*)?(?:그대로\s*)?(?:입력|붙여넣|붙여\s+넣|복사))")
LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
FOOTNOTE_REF = re.compile(r"\[\^[^\]]+\]")
LINE_BREAK_TAG = re.compile(r"<br\s*/?>", re.IGNORECASE)
HTML_TAG = re.compile(
    r"</?(?:a|b|i|u|s|p|em|strong|code|pre|kbd|sub|sup|small|span|div|img|hr|"
    r"ul|ol|li|table|thead|tbody|tr|td|th|h[1-6]|details|summary|blockquote|"
    r"center|section|figure|figcaption|video|source|iframe|picture)\b[^>]*>",
    re.IGNORECASE)
CLOSERS = "\"'”’」』)]*_"
TRAILING = re.compile(r"[\s.!?:…" + re.escape(CLOSERS) + r"]+$")
BOUNDARY = re.compile(r"([.?!]+)([" + re.escape(CLOSERS) + r"]*)\s+")
ABBREVIATIONS = {"e.g", "i.e", "vs", "no", "cf", "fig", "ex", "approx"}
QUOTE_PARTICLE = re.compile(r"^(?:이?라[는고]|하고|처럼|같은|와 같은)")
INSTRUCTION_END = re.compile(
    r"(?:세요|십시오|하시오|마시오|으시오|줘|해라|(?<!사)하라|으라|르라|말라|마라|"
    r"가라|쓰라|[아어여]라|야 한다|야 합니다|야 함|바랍니다|바란다|합시다|"
    r"지 ?마|지 ?말아|야 ?해|야 ?돼|면 ?안 ?(?:돼|됨|된다|됩니다)|(?<=[가-힣] )(?<![은는이가의한운찬센큰] )바람)$")
# `확인 필요:` 줄의 앞부분: 따옴표로 감싼 구절과 쌍점
REVIEW_ITEM = re.compile(r"""^(?:"[^"\n]+"|“[^”\n]+”):\s+(\S.*)$""")
KEEP_LINE = re.compile(r"""^그대로 둠:\s+(?:"[^\n]+"|“[^\n]+”)\s*[^\s"”]""")

PASSIVE_STEMS = (
    "되어|(?<!선)보여|쓰여|씌어|나뉘어|잊혀|불리워|찢겨|놓여|짜여|바뀌어|읽혀|"
    "열려|닫혀|담겨|쌓여|묶여|잠겨|믿겨")
# 붙여 쓴 꼴은 "지"나 "져"로 시작하는 음절이 뒤따르면 이중 피동이다.
# 띄어 쓴 꼴은 "되어 지금"을 잡지 않도록 어미를 정해 둔다.
DOUBLE_PASSIVE = re.compile(
    r"(?:" + PASSIVE_STEMS + r")"
    r"(?:[지-짛져-졓][가-힣]*"
    r"|\s(?:집니다|진다|졌[가-힣]*|져[가-힣]*|지는|지고|지며|지면|지게|지지|진|질|짐)"
    r"(?![가-힣]))"
    r"|돼[졌져진질집][가-힣]*")


class InputError(Exception):
    pass


def jongseong(char):
    """한글 음절의 받침 번호. 받침이 없거나 한글이 아니면 0."""
    code = ord(char) - 0xAC00
    return code % 28 if 0 <= code < 11172 else 0


def ends_like_sentence(line):
    """줄 끝이 문장 끝으로 보이면 True. 마침표가 없는 줄을 다음 줄과 잇지 않게 한다."""
    stripped = line.rstrip()
    if not stripped:
        return False
    if stripped.rstrip(CLOSERS)[-1:] in ".?!…:":
        return True
    core = TRAILING.sub("", stripped)
    if core.endswith(("니다", "니까", "세요", "시오", "줘", "이다", "없다", "않다")):
        return True
    if core.endswith(" 것") and len(core) > 2 and jongseong(core[-3]) == 8:
        return True
    if core.endswith("다") and len(core) > 1 and jongseong(core[-2]) in (4, 20):
        return True  # "~한다", "~했다", "~있다"
    return False


def strip_front_matter(lines):
    if len(lines) > 2 and lines[0].strip() == "---" and FRONT_MATTER_KEY.match(lines[1]):
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return [""] * (i + 1) + lines[i + 1:]
    return lines


def paragraphs(text, notes=None):
    """문단을 낸다. 문단은 (줄 번호, 줄 글) 쌍의 목록이다.

    front matter, 코드 블록, 제목, 표, 가로줄, HTML 주석, `확인 필요:` 목록,
    `그대로 둠:` 줄은 건너뛴다. notes가 목록이면 건너뛴 `확인 필요:` 항목과
    `그대로 둠:` 줄을 (줄 번호, 종류, 줄 글)로 담는다.
    """
    lines = strip_front_matter(text.lstrip("﻿").splitlines())
    fence = None  # (펜스 문자, 길이)
    in_comment = False
    in_review = False
    buf = []

    for number, raw in enumerate(lines, 1):
        line = QUOTE_MARKER.sub("", raw)

        if fence:
            closing = re.match(r"^\s*(`{3,}|~{3,})\s*$", line)
            if closing and closing.group(1)[0] == fence[0] and len(closing.group(1)) >= fence[1]:
                fence = None
            continue
        if in_comment:
            if "-->" not in line:
                continue
            line = line.split("-->", 1)[1]
            in_comment = False
        opening = FENCE.match(line)
        if opening and not (opening.group(1)[0] == "`" and "`" in opening.group(2)):
            fence = (opening.group(1)[0], len(opening.group(1)))
            if buf:
                yield buf
                buf = []
            continue
        line = re.sub(r"<!--.*?-->", " ", line)
        if "<!--" in line:
            line = line.split("<!--", 1)[0]
            in_comment = True

        stripped = line.strip()
        if stripped == "확인 필요:":
            in_review = True
        elif in_review and stripped and not LIST_MARKER.match(line):
            in_review = False
        if notes is not None:
            if in_review and LIST_MARKER.match(line):
                notes.append((number, "review", LIST_MARKER.sub("", line).strip()))
            elif stripped.startswith("그대로 둠:"):
                notes.append((number, "keep", stripped))

        skip = (
            not stripped
            or in_review
            or stripped.startswith("그대로 둠:")
            or HEADING.match(line)
            or RULE_LINE.match(line)
            or stripped.startswith("|")
            or stripped.startswith("{%")
        )
        is_item = bool(LIST_MARKER.match(line))
        if (skip or is_item) and buf:
            yield buf
            buf = []
        if skip:
            continue
        content = LIST_MARKER.sub("", line).strip()
        content = CALLOUT.sub("", TASK_BOX.sub("", content))
        if content:
            buf.append((number, content))
    if buf:
        yield buf


def clean(segment):
    segment = LITERAL_ARGUMENT.sub("CODE", segment)
    segment = INLINE_CODE.sub("CODE", segment)
    segment = TEMPLATE_VARIABLE.sub("CODE", segment)
    segment = LINK.sub(r"\1", segment)
    segment = FOOTNOTE_REF.sub("", segment)
    segment = LINE_BREAK_TAG.sub(BREAK, segment)
    segment = HTML_TAG.sub(" ", segment)
    return segment.replace("**", "").replace("__", "").strip()


def is_boundary(text, match):
    """마침표 뒤의 공백이 문장 경계인지 정한다."""
    before = text[:match.start()].split()
    token = re.split(r"[(\[\"'“‘]", before[-1])[-1] if before else ""
    if match.group(1) == ".":
        if token.isdigit():
            return False  # "2026. 12. 8.", "1. 항목"
        if token.lower() in ABBREVIATIONS:
            return False  # "e.g. ", "No. 3"
    if any(c in "\"'”’」』" for c in match.group(2)):
        if QUOTE_PARTICLE.match(text[match.end():]):
            return False  # "…하세요." 라는
    return True


def split_sentences(text):
    """(시작 위치, 문장) 쌍을 낸다."""
    offset = 0
    for chunk in text.split(BREAK):
        start = 0
        for match in BOUNDARY.finditer(chunk):
            if is_boundary(chunk, match):
                yield offset + start, chunk[start:match.end()]
                start = match.end()
        yield offset + start, chunk[start:]
        offset += len(chunk) + 1


def sentences(text, notes=None):
    """(줄 번호, 문장) 쌍을 낸다. 한글이 없는 문장은 건너뛴다."""
    for paragraph in paragraphs(text, notes):
        pieces, marks, position, previous = [], [], 0, ""
        for number, segment in paragraph:
            segment = clean(segment)
            if not segment:
                continue
            if pieces:
                pieces.append(BREAK if ends_like_sentence(previous) else " ")
                position += 1
            marks.append((position, number))
            pieces.append(segment)
            position += len(segment)
            previous = segment
        for start, part in split_sentences("".join(pieces)):
            stripped = part.strip()
            if not stripped or not HANGUL.search(stripped):
                continue
            begin = start + (len(part) - len(part.lstrip()))
            line = max(number for mark, number in marks if mark <= begin)
            yield line, stripped


def count_eojeol(sentence):
    """어절 수. 글자나 숫자가 하나 이상 있는 공백 단위 토큰을 센다.

    백틱으로 감싼 코드는 길이와 상관없이 한 어절로 센다.
    """
    return sum(1 for token in sentence.split() if WORD.search(token))


def is_instruction(sentence):
    core = TRAILING.sub("", sentence)
    if INSTRUCTION_END.search(core):
        return True
    # "~할 것", "~말 것": ㄹ 받침 음절 뒤의 "것"
    return core.endswith(" 것") and len(core) > 2 and jongseong(core[-3]) == 8


def lint(text, max_instruction=MAX_INSTRUCTION, max_description=MAX_DESCRIPTION,
         all_instructions=False):
    findings, lengths, notes = [], [], []
    for line, sentence in sentences(text, notes):
        size = count_eojeol(sentence)
        instruction = all_instructions or is_instruction(sentence)
        kind = "instruction" if instruction else "description"
        lengths.append((kind, size))
        limit = max_instruction if instruction else max_description
        if size > limit:
            label = "지시문" if instruction else "설명문"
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
    for line, kind, note in notes:
        if kind == "review":
            item = REVIEW_ITEM.match(note)
            body = item.group(1).rstrip(" .") if item else ""
            if " / " not in body and not body.endswith("원문에 없음"):
                findings.append({
                    "rule": "review-format",
                    "line": line,
                    "message": '확인 필요 줄의 꼴이 아님 ("구절": 뜻 / 뜻, 또는 "구절": … 원문에 없음)',
                    "sentence": note,
                })
        elif not KEEP_LINE.match(note):
            findings.append({
                "rule": "keep-format",
                "line": line,
                "message": '그대로 둠 줄의 꼴이 아님 (그대로 둠: "문장" 나누면 잃는 내용)',
                "sentence": note,
            })
    findings.sort(key=lambda finding: finding["line"])
    return findings, lengths


def percentile(values, fraction):
    """가까운 순위 방식. 값의 fraction 이상이 이 값 이하다."""
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)]


def median(values):
    if not values:
        return 0
    value = statistics.median(values)
    return int(value) if value == int(value) else value


def stats(lengths, max_instruction, max_description):
    result = {}
    for kind, limit in (("instruction", max_instruction), ("description", max_description)):
        sizes = [size for k, size in lengths if k == kind]
        within = sum(1 for size in sizes if size <= limit)
        result[kind] = {
            "sentences": len(sizes),
            "median": median(sizes),
            "p90": percentile(sizes, 0.9),
            "max": max(sizes) if sizes else 0,
            "limit": limit,
            "within_limit": within,
            "within_limit_ratio": round(within / len(sizes), 3) if sizes else None,
        }
    return result


def selftest():
    failures = []

    def expect(name, actual, wanted=True):
        if actual != wanted:
            failures.append(f"{name}: {actual!r} != {wanted!r}")

    def rules(text, **options):
        return [finding["rule"] for finding in lint(text, **options)[0]]

    def split(text):
        return [sentence for _, sentence in sentences(text)]

    expect("어절 1", count_eojeol("서버를 재시작하세요."), 2)
    expect("어절 코드", count_eojeol("CODE 엔드포인트를 호출하세요."), 3)
    expect("어절 기호", count_eojeol("값은 - 기본으로 - 30초입니다."), 3)

    for sentence in ("서버를 재시작하세요.", "빌드를 실행해줘.", "서버를 재시작하세요:",
                     "서버를 재시작하세요!!", "\"서버를 재시작하세요.\"", "우회를 시도하지 말 것.",
                     "4번으로 가라.", "절차를 따르라.", "값을 확인할 것", "토큰을 갱신해야 한다.",
                     "다시 로그인하시기 바랍니다.", "서버를 다시 시작하십시오.",
                     "이 파일은 올리지 마.", "커밋하지 말아.", "배포 전에 확인해야 해.",
                     "이 값은 바꾸면 안 돼.", "값을 음수로 두면 안 됩니다.", "결과를 보고 바람."):
        expect(f"지시문 {sentence}", is_instruction(sentence))
    for sentence in ("재시작에는 약 2분이 걸립니다.", "에이전트가 서버를 재시작한다.",
                     "이 제품에는 하자.", "장소는 사하라.", "값이 바뀔 것입니다.",
                     "작업이 잘 됐어.", "그 일은 내가 해.", "정답은 바람."):
        expect(f"설명문 {sentence}", is_instruction(sentence), False)

    text = "서버를 재시작하세요. 재시작에는 약 2분이 걸립니다.\n"
    expect("위반 없음", rules(text), [])
    expect("문장 나누기", split(text), ["서버를 재시작하세요.", "재시작에는 약 2분이 걸립니다."])
    expect("날짜", len(split("값을 하나 2026. 12. 8. 에 크게 바꿉니다.")), 1)
    expect("약어", len(split("대기 시간(e.g. 30초)을 정합니다. No. 3 항목을 봅니다.")), 2)
    expect("따옴표 뒤 조사", len(split("화면에 \"다시 시도하세요.\" 라는 문구가 나옵니다.")), 1)
    expect("마침표 없는 줄", len(split("서버를 다시 시작합니다\n로그를 다시 확인합니다\n")), 2)
    expect("이어지는 줄", len(split("서버를 다시 시작한 뒤\n로그를 확인합니다.\n")), 1)
    expect("마침표 뒤 강조", len(split("**서버를 시작합니다.** 로그를 확인합니다.")), 2)
    expect("줄바꿈 태그", len(split("서버를 시작합니다<br>로그를 확인합니다")), 2)
    expect("목록", len(split("1. 파일을 여세요.\n2. 3행을 읽으세요.\n")), 2)
    expect("줄 번호", [line for line, _ in sentences("첫 줄입니다.\n둘째 줄입니다.\n")], [1, 2])

    long_instruction = " ".join(["파일을"] * 15) + " 여세요."
    long_description = " ".join(["값이"] * 20) + " 바뀝니다."
    plain_instruction = " ".join(["파일을"] * 15) + " 연다."
    expect("긴 지시문", rules(long_instruction), ["sentence-length"])
    for ending in ("열어라.", "여세요."):
        sample = "전체 결과가 한 화면에 모두 들어오도록 창의 크기를 먼저 충분히 조정한 뒤 목록 맨 마지막 항목을 " + ending
        expect(ending, rules(sample), ["sentence-length"])
    expect("긴 설명문", rules(long_description), ["sentence-length"])
    expect("기준 안 설명문", rules(" ".join(["값이"] * 19) + " 바뀝니다."), [])
    expect("한다체 지시는 설명문", rules(plain_instruction), [])
    expect("모두 지시문", rules(plain_instruction, all_instructions=True), ["sentence-length"])
    expect("표시 기호", rules("- [x] " + " ".join(["파일을"] * 14) + " 여세요."), [])

    for word in ("보여집니다", "되어 집니다", "쓰여진", "잊혀진", "놓여진", "바뀌어진다",
                 "돼졌습니다", "나뉘어져"):
        expect(f"이중 피동 {word}", rules(f"값이 {word}."), ["double-passive"])
    for phrase in ("캐시 문제로 보입니다.", "설정이 되어 지금 적용됩니다.", "값을 보여 주지 않습니다.",
                   "값이 쓰여 있지 않습니다.", "새 화면이 선보여집니다.", "요청이 실패했을 수 있습니다."):
        expect(f"이중 피동 아님 {phrase}", rules(phrase), [])

    expect("코드 블록", rules("```\n" + long_instruction + "\n```\n설정 파일을 여세요.\n"), [])
    expect("다른 펜스", rules("```\n~~~\n```\n값이 보여집니다.\n"), ["double-passive"])
    expect("긴 펜스", rules("````\n```\n값이 보여집니다.\n````\n"), [])
    expect("꺾쇠로 시작", rules("<파일명>이 화면에 보여집니다.\n"), ["double-passive"])
    expect("번호로 시작", rules("#123 이슈가 화면에 보여집니다.\n"), ["double-passive"])
    expect("주석", rules("<!--\n값이 보여집니다.\n-->\n본문입니다.\n"), [])
    expect("주석 안 펜스", rules("<!--\n```\n-->\n값이 보여집니다."), ["double-passive"])
    expect("그대로 입력하는 문구", rules('화면에 "값이 보여집니다"라고 입력하세요.'), [])
    expect("문구 밖 본문", rules('“값이 보여집니다”를 복사하면 결과가 보여집니다.'), ["double-passive"])
    expect("본문을 인용", rules('작성자는 "값이 보여집니다"라고 설명합니다.'), ["double-passive"])
    expect("변수로 시작하는 메시지", rules("{{count}}개의 항목이 화면에 보여집니다."), ["double-passive"])
    expect("변수와 본문", lint("{{ count }}개의 항목을 여세요.")[1], [("instruction", 3)])
    expect("front matter", rules("---\ntitle: " + long_description + "\n---\n본문입니다.\n"), [])
    expect("BOM", rules("﻿---\ntitle: 값이 보여집니다.\n---\n본문입니다.\n"), [])
    expect("가로줄", rules("---\n값이 보여집니다.\n---\n"), ["double-passive"])
    expect("확인 필요", rules("값을 바꿉니다.\n\n확인 필요:\n- \"값\": " + long_description
                             + " / " + long_description + "\n"), [])

    review = "값을 바꿉니다.\n\n확인 필요:\n"
    for item in ('- "큰 파일": "큰"의 기준이 원문에 없음', '- "실패하면": 빌드가 실패하면 / 테스트가 실패하면',
                 '- “확인 바랍니다”: 버전을 확인 / 형식을 확인', '1. "끝나면": 재시작이 끝나면 / 모두 끝나면'):
        expect(f"확인 필요 꼴 {item}", rules(review + item + "\n"), [])
    for item in ('- "확인 바랍니다": 무엇을 확인하라는 뜻인지 불분명합니다.', "- 실패하면: 빌드 / 테스트",
                 '- "오래된": 기준이 불분명함'):
        expect(f"확인 필요 꼴 위반 {item}", rules(review + item + "\n"), ["review-format"])
    expect("확인 필요 뒤 본문", rules(review + '- "값": 기준이 원문에 없음\n본문이 보여집니다.\n'),
           ["double-passive"])
    keep = '그대로 둠: "서버를 재시작하세요." 나누면 범위를 고르게 됨'
    expect("그대로 둠 꼴", rules("값을 바꿉니다.\n\n" + keep + "\n"), [])
    expect("그대로 둠 꼴 위반", rules("값을 바꿉니다.\n\n그대로 둠: 첫 문장\n"), ["keep-format"])
    expect("그대로 둠 이유 없음", rules('그대로 둠: "서버를 재시작하세요."\n'), ["keep-format"])
    expect("코드 블록 안 확인 필요", rules("```\n확인 필요:\n- 아무 줄\n```\n"), [])

    expect("중앙값", median([1, 10]), 5.5)
    expect("90% 지점", percentile(list(range(1, 11)), 0.9), 9)

    if failures:
        print("selftest 실패", file=sys.stderr)
        for failure in failures:
            print("  " + failure, file=sys.stderr)
        return 1
    print("selftest ok")
    return 0


def read_source(source):
    try:
        if source == "-":
            data = sys.stdin.buffer.read()
        else:
            with open(source, "rb") as handle:
                data = handle.read()
        return data.decode("utf-8-sig")
    except OSError as error:
        raise InputError(f"{source}: 읽을 수 없습니다. {error.strerror}") from error
    except UnicodeDecodeError as error:
        raise InputError(f"{source}: UTF-8이 아닙니다.") from error


def non_negative(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("0 이상이어야 합니다")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description="asd-ste100-ko 검사기")
    parser.add_argument("files", nargs="*", help="검사할 파일. 없거나 '-'이면 표준 입력")
    parser.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    parser.add_argument("--stats", action="store_true", help="문장 길이 분포를 출력")
    parser.add_argument("--max-instruction", type=non_negative, default=MAX_INSTRUCTION,
                        help="지시문의 어절 기준 (기본 15)")
    parser.add_argument("--max-description", type=non_negative, default=MAX_DESCRIPTION,
                        help="설명문의 어절 기준 (기본 20)")
    parser.add_argument("--all-instructions", action="store_true",
                        help="모든 문장을 지시문 기준으로 검사. '~한다'로 쓴 절차에 사용")
    parser.add_argument("--baseline", type=non_negative, default=0, help="허용할 위반 수")
    parser.add_argument("--selftest", action="store_true", help="검사기 자체 시험")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    all_findings, all_lengths = [], []
    for source in args.files or ["-"]:
        try:
            text = read_source(source)
        except InputError as error:
            print(error, file=sys.stderr)
            return 2
        findings, lengths = lint(
            text, args.max_instruction, args.max_description, args.all_instructions)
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

#!/usr/bin/env python3
"""버전을 올리거나 버전이 맞는지 확인한다.

    python3 scripts/release.py 0.3.0           # SKILL.md의 버전을 0.3.0으로 올린다
    python3 scripts/release.py --check         # SKILL.md와 CHANGELOG.md의 버전이 같은지 확인한다
    python3 scripts/release.py --notes 0.3.0   # CHANGELOG.md의 0.3.0 항목을 출력한다

버전은 SKILL.md의 metadata.version 한 곳에 있다. 이 스크립트는 그 한 줄만 고친다.
커밋, 태그, 푸시는 하지 않는다.
"""

import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL = ROOT / "SKILL.md"
CHANGELOG = ROOT / "CHANGELOG.md"
SEMVER = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", re.ASCII)
VERSION_LINE = re.compile(r"^(\s+version:\s*)([\"']?)([^\"'\s#]+)(\2)(\s*(?:#.*)?)$")
HEADING = re.compile(r"^## (\S+)")


def parse(version):
    """버전 문자열을 숫자 셋으로 바꾼다. 형식이 아니면 None."""
    match = SEMVER.fullmatch(version)
    return tuple(int(part) for part in match.groups()) if match else None


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def locate_version(text):
    """front matter의 metadata.version 줄을 찾는다. (줄 목록, 줄 번호, 일치)를 돌려준다."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        sys.exit("SKILL.md가 front matter로 시작하지 않습니다.")
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        sys.exit("SKILL.md의 front matter가 닫히지 않았습니다.")
    blocks = [i for i in range(1, end) if re.match(r"^metadata:\s*(#.*)?$", lines[i].rstrip("\r\n"))]
    if len(blocks) != 1:
        sys.exit("SKILL.md의 front matter에 metadata 블록이 하나가 아닙니다.")

    found, indent = [], None
    for i in range(blocks[0] + 1, end):
        line = lines[i].rstrip("\r\n")
        if not line.strip():
            continue
        width = len(line) - len(line.lstrip())
        if width == 0:
            break
        if indent is None:
            indent = width
        match = VERSION_LINE.match(line)
        if match and width == indent:
            found.append((i, match))
    if len(found) != 1:
        sys.exit("SKILL.md에서 metadata.version 줄을 하나로 정하지 못했습니다.")
    return lines, found[0][0], found[0][1]


def current_version():
    version = locate_version(read(SKILL))[2].group(3)
    if parse(version) is None:
        sys.exit(f"SKILL.md의 버전이 형식에 맞지 않습니다: {version}")
    return version


def changelog_sections():
    """(버전, 본문) 쌍의 목록. CHANGELOG.md에 적힌 순서다."""
    sections = []
    for line in read(CHANGELOG).splitlines():
        match = HEADING.match(line)
        if match:
            sections.append((match.group(1), []))
        elif sections:
            sections[-1][1].append(line)
    return [(version, "\n".join(body).strip()) for version, body in sections]


def require_top_section(version):
    sections = changelog_sections()
    if not sections or sections[0][0] != version:
        top = sections[0][0] if sections else "없음"
        sys.exit(f"CHANGELOG.md의 맨 위 항목이 '## {version}'이 아닙니다. 지금 맨 위 항목: {top}")
    if not sections[0][1]:
        sys.exit(f"CHANGELOG.md의 '## {version}' 항목에 내용이 없습니다.")


def check():
    version = current_version()
    require_top_section(version)
    print(f"버전 {version}: SKILL.md와 CHANGELOG.md가 맞습니다.")


def notes(version):
    if parse(version) is None:
        sys.exit(f"버전 형식이 아닙니다: {version!r} (예: 0.3.0)")
    body = dict(changelog_sections()).get(version)
    if not body:
        sys.exit(f"CHANGELOG.md에 '## {version}' 항목이 없거나 내용이 없습니다.")
    print(body)


def bump(version):
    new = parse(version)
    if new is None:
        sys.exit(f"버전 형식이 아닙니다: {version!r} (예: 0.3.0)")
    text = read(SKILL)
    lines, index, match = locate_version(text)
    old = parse(match.group(3))
    if old is None:
        sys.exit(f"SKILL.md의 버전이 형식에 맞지 않습니다: {match.group(3)}")
    if new <= old:
        sys.exit(f"새 버전은 지금 버전 {match.group(3)}보다 높아야 합니다: {version}")
    require_top_section(version)

    lint = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "ste-ko-lint.py"), "--selftest"],
        capture_output=True, text=True)
    if lint.returncode != 0:
        sys.exit("검사기 자체 시험이 실패했습니다.\n" + lint.stderr)

    ending = lines[index][len(lines[index].rstrip("\r\n")):]
    lines[index] = (match.group(1) + match.group(2) + version + match.group(4)
                    + match.group(5) + ending)
    with open(SKILL, "w", encoding="utf-8", newline="") as handle:
        handle.write("".join(lines))
    check()
    print("다음 명령으로 배포합니다.")
    print(f'  git add -A && git commit -m "release: {version}"')
    print(f"  git tag v{version}")
    print("  git push origin main --tags")
    print(f'  notes="$(python3 scripts/release.py --notes {version})" && '
          f'gh release create v{version} --title v{version} --notes "$notes"')


def main():
    args = sys.argv[1:]
    if args == ["--check"]:
        check()
    elif len(args) == 2 and args[0] == "--notes":
        notes(args[1])
    elif len(args) == 1 and not args[0].startswith("-"):
        bump(args[0])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()

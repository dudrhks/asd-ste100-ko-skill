#!/usr/bin/env python3
"""버전을 올리거나 버전이 맞는지 확인한다.

    python3 scripts/release.py 0.2.0     # 두 파일의 버전을 0.2.0으로 바꾼다
    python3 scripts/release.py --check   # 두 파일의 버전이 같은지 확인한다
    python3 scripts/release.py --notes 0.2.0   # CHANGELOG.md의 0.2.0 항목을 출력한다

버전은 SKILL.md의 metadata.version과 .claude-plugin/plugin.json의 version
두 곳에 있다. 이 스크립트는 파일만 고친다. 커밋, 태그, 푸시는 하지 않는다.
"""

import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL = ROOT / "SKILL.md"
PLUGIN = ROOT / ".claude-plugin" / "plugin.json"
CHANGELOG = ROOT / "CHANGELOG.md"
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
SKILL_VERSION = re.compile(r"^(  version: )(\S+)$", re.MULTILINE)


def current_versions():
    match = SKILL_VERSION.search(SKILL.read_text(encoding="utf-8"))
    if not match:
        sys.exit("SKILL.md에서 metadata.version을 찾지 못했습니다.")
    plugin = json.loads(PLUGIN.read_text(encoding="utf-8"))["version"]
    return match.group(2), plugin


def check():
    skill, plugin = current_versions()
    if skill != plugin:
        sys.exit(f"버전이 다릅니다. SKILL.md {skill}, plugin.json {plugin}")
    if f"## {skill}" not in CHANGELOG.read_text(encoding="utf-8"):
        sys.exit(f"CHANGELOG.md에 '## {skill}' 항목이 없습니다.")
    print(f"버전 {skill}: SKILL.md, plugin.json, CHANGELOG.md가 맞습니다.")


def notes(version):
    lines = CHANGELOG.read_text(encoding="utf-8").splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.startswith(f"## {version}"))
    except StopIteration:
        sys.exit(f"CHANGELOG.md에 '## {version}' 항목이 없습니다.")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    print("\n".join(lines[start + 1:end]).strip())


def bump(version):
    if not SEMVER.match(version):
        sys.exit(f"버전 형식이 아닙니다: {version} (예: 0.2.0)")
    if f"## {version}" not in CHANGELOG.read_text(encoding="utf-8"):
        sys.exit(f"먼저 CHANGELOG.md에 '## {version}' 항목을 쓰세요.")
    lint = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "ste-ko-lint.py"), "--selftest"],
        capture_output=True, text=True)
    if lint.returncode != 0:
        sys.exit("검사기 자체 시험이 실패했습니다.\n" + lint.stderr)

    skill_text = SKILL.read_text(encoding="utf-8")
    SKILL.write_text(SKILL_VERSION.sub(rf"\g<1>{version}", skill_text, count=1), encoding="utf-8")
    plugin_text = PLUGIN.read_text(encoding="utf-8")
    plugin_text = re.sub(r'("version": ")[^"]+(")', rf"\g<1>{version}\g<2>", plugin_text, count=1)
    PLUGIN.write_text(plugin_text, encoding="utf-8")
    check()
    print("다음 명령으로 배포합니다.")
    print(f'  git add -A && git commit -m "release: {version}"')
    print(f"  git tag v{version}")
    print("  git push origin main --tags")
    print(f'  gh release create v{version} --title v{version} '
          f'--notes "$(python3 scripts/release.py --notes {version})"')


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

# 버전과 배포

## 버전 번호

버전은 `주.부.수` 형식입니다. 무엇이 바뀌었는지로 올릴 자리를 정합니다.

| 올리는 자리 | 바뀐 것 | 예 |
|---|---|---|
| 수 (0.2.0 → 0.2.1) | 규칙의 뜻은 그대로입니다. | 오타, 예시 추가, 문서 수정, 검사기 버그 수정 |
| 부 (0.2.1 → 0.3.0) | 규칙이 바뀝니다. | 규칙 추가·변경·삭제, 문장 길이 기준 변경, 검사기 규칙 추가 |
| 주 (0.3.0 → 1.0.0) | 출력 형식이 호환되지 않게 바뀝니다. | `확인 필요:`나 `그대로 둠:`의 이름·순서 변경 |

1.0.0 전에는 출력 형식이 바뀌어도 부 버전을 올립니다. 출력 형식이 두 달 동안 바뀌지 않으면 1.0.0으로 올립니다.

버전은 두 곳에 있습니다. `SKILL.md`의 `metadata.version`과 `.claude-plugin/plugin.json`의 `version`입니다. 두 값은 `scripts/release.py`로 함께 바꿉니다.

## 배포 절차

브랜치는 `main` 하나를 씁니다. 배포한 커밋에는 `v0.2.0` 같은 태그를 붙입니다.

1. `SKILL.md`를 고칩니다.
2. 규칙을 바꿨으면 `evals/cases.md`의 사례로 스킬을 쓴 결과와 쓰지 않은 결과를 비교합니다. 결과를 `evals/results-날짜.md`에 씁니다. 수 버전만 올릴 때는 이 단계를 건너뜁니다.
3. `CHANGELOG.md` 맨 위에 새 버전 항목을 씁니다.
4. 버전을 올립니다.

   ```bash
   python3 scripts/release.py 0.3.0
   ```

5. 스크립트가 출력한 명령으로 커밋하고, 태그를 붙이고, 푸시하고, GitHub 릴리스를 만듭니다.

   ```bash
   git add -A && git commit -m "release: 0.3.0"
   git tag v0.3.0
   git push origin main --tags
   gh release create v0.3.0 --title v0.3.0 --notes "$(python3 scripts/release.py --notes 0.3.0)"
   ```

`python3 scripts/release.py --check`는 두 버전 값과 `CHANGELOG.md` 항목이 맞는지 확인합니다.

## 설치한 쪽이 새 버전을 받는 방법

| 설치 방법 | 받는 방법 |
|---|---|
| `npx skills add` | `npx skills update` |
| `git clone` | 스킬 디렉터리에서 `git pull` |
| 작업 폴더를 가리키는 심볼릭 링크 | 파일을 고치면 바로 반영됩니다. 새 세션부터 적용됩니다. |

심볼릭 링크로 설치한 쪽은 배포하지 않은 수정도 바로 씁니다. 검증하지 않은 수정을 쓰고 싶지 않으면 브랜치에서 고치고 검증한 뒤 `main`에 합칩니다.

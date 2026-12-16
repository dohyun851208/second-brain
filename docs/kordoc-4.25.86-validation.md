# Kordoc 4.25.86 호환성 검증

2026-12-14 점검 · 2026-12-16 반영 · Second Brain 시스템 5.2 · 이전 검증판 4.25.11

2026-12-14에 `npx -y kordoc@^4 --version`과 npm `latest`가 모두 4.25.86이었다. 공식 태그의 커밋 `fb9ca43d851c1662b4ac5c0fb9fa2cfccc675a38`과 4.25.11 사이의 변경 기록·README·CLI 도움말을 비교했다. 실행 범위는 `@^4`다. [4.25.11 이후 변경](https://github.com/chrisryugj/kordoc/compare/v4.25.11...v4.25.86)

## CLI 스모크 테스트

Windows, Node.js 24.19.0에서 공개 샘플과 합성 자료로 확인했다. 파일은 임시 폴더에서 만들고 지웠다.

| 항목 | 결과 |
|---|---|
| 파싱 | HWPX·HWP의 Markdown과 JSON `pages[]`·`metadata.pageMode: layout`, `-o` 출력의 그림 링크와 manifest 확인. 없는 입력은 `FILE_NOT_FOUND`. |
| patch | HWPX는 LF 원고에서 반영·재파싱·구조 검증 통과, CRLF 원고는 반영되지만 검증 잔차. HWP는 중첩 표 칸 수정과 문단 추가가 exit 0. |
| 쓰기 보호 | 출력이 원본과 같은 파일이거나 patch `-o` 확장자가 원본 형식과 다르면 exit 1. |
| 양식·생성 | `fill`과 `validate` 통과. 한글 파일명 그림 1장을 `generate --image-dir`로 임베드. |
| OCR | PDF·PNG 인식 확인. `--ocr`와 `--ocr-mode on`의 출력이 같고, 두 옵션을 함께 주면 exit 1. |
| 검수·렌더 | `lint --json`, `render --format png` 확인. |

## 범위 밖

한글 앱 화면 실측, `seal` 재측정, XLS는 하지 않았다. 기존 문서의 지정 위치에 이미지를 넣을 때는 계속 `place_image.py`를 사용한다.

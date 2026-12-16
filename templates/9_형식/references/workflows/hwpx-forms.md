# HWP/HWPX 양식 작성

일반 HWP/HWPX 작업의 정본은 Kordoc이다. 직접 XML 편집, 한컴 COM 변환, pack/unpack, 다른 HWPX 생성기로 자동 우회하지 않는다.
Kordoc을 실행하기 전에 `9_형식/references/kordoc.md`의 환경 설정을 따른다. Kordoc이 안전하게 처리하지 못하면 원본을 그대로 두고 실패 이유와 필요한 다음 입력을 알린다.

## 1. 먼저 분석

- 읽기·텍스트 구조 확인: `npx -y kordoc@^4 원본.hwp -o 원본.md` (기본 파싱은 보이지 않는 틀 표를 문단으로 푼다. 편집용 구조는 `--keep-layout-tables --keep-empty-cols`를 켜서 확인한다)
- HWPX 필드 확인: `npx -y kordoc@^4 fill 양식.hwpx --dry-run`
- 쓰기 전에 양식 전체의 필수·선택 항목과 이미지 칸·별도 첨부·서명·날인란을 확인한다. 작업 중 뒤늦게 발견해도 같은 승인·배치 규칙을 적용한다.
- 원본은 항상 보존하고 출력 경로를 별도로 지정한다.

## 2. 텍스트 수정·양식 채우기

### 기존 내용 수정

먼저 `--keep-layout-tables --keep-empty-cols`로 편집용 원고를 따로 추출한다. 그림 없는 문서는 `npx -y kordoc@^4 원본.hwpx --keep-layout-tables --keep-empty-cols -o 편집.md`를 쓴다. 그림 포함 문서는 `-o` 링크가 patch에서 그림 변경으로 오인될 수 있으므로 stdout을 UTF-8·LF로 저장한다. 예를 들어 Python에서 `subprocess.run(["npx.cmd", "-y", "kordoc@^4", "원본.hwpx", "--keep-layout-tables", "--keep-empty-cols"], check=True, stdout=편집파일)`처럼 바이너리로 연 파일에 stdout만 저장한다(Windows PowerShell 5의 `>`는 UTF-16이 될 수 있어 사용하지 않는다). 일반 증류용 파싱본은 그대로 둔다.

```powershell
npx -y kordoc@^4 patch 원본.hwp 편집.md -o 원본_완성본.hwp
npx -y kordoc@^4 patch 원본.hwpx 편집.md -o 원본_완성본.hwpx
```

`patch`는 원본 포맷을 유지한다. 내장 재검증을 끄는 `--no-verify`는 사용하지 않는다.
편집 md는 UTF-8·LF로 저장한다. exit 0이어도 stderr에 검증 잔차가 있으면 결과를 재파싱해 의도한 편집과 대조한다. exit 2면 stderr의 `SKIP` 또는 `--json`의 `skipped`에 있는 미적용 편집을 지원되는 형태로 다시 반영하거나 사용자에게 알린다.

exit 2에서 생긴 `.rewrite.hwpx` 대체본도 자동으로 완성본으로 삼지 않는다. 원본 서식·미적용 내용·페이지를 따로 검수한다. HWPX 문단 추가·삭제는 기본 지원하며 필요하면 `--no-structure`로 막는다. HWP도 4.25.32부터 문단·표 행 추가·삭제를 반영하지만 중첩 표 추가·삭제 등은 건너뛴다(`9_형식/references/kordoc.md`의 patch 절).

### HWPX 양식 채우기

```powershell
npx -y kordoc@^4 fill 양식.hwpx --dry-run
npx -y kordoc@^4 fill 양식.hwpx --dry-run -j 값.json
npx -y kordoc@^4 fill 양식.hwpx -j 값.json -o 양식_완성본.hwpx --require-unique
```

- 볼트의 `fill` 입력과 출력은 HWPX로 지정한다. HWP5 입력의 서식 재구성 폴백은 `9_형식/references/kordoc.md`의 fill 절을 참고한다.
- 값별 계획의 목표 좌표와 `overwrittenBy`·`unmatched`·`rejected`를 먼저 확인한다. 실행 exit 0만으로 모든 필드가 채워졌다고 판단하지 말고 재파싱해 필수값을 대조한다.
- 같은 라벨이 여러 곳이면 `--require-unique` 또는 배열 값을 사용해 오입력을 막는다.
- 주민번호·계좌 등 민감 값은 응답이나 로그에 다시 쓰지 않는다.
- 승인 이미지 삽입이 아닌 **양식 채우기**에서 Kordoc으로 안전하게 처리할 수 없는 `.hwp`는 변환하지 말고 HWPX 제공이 필요하다고 알린다.

### 새 문서

볼트에 승인된 양식이 없고 새 문서 생성이 필요한 경우에만 Kordoc `generate`를 사용한다.

```powershell
npx -y kordoc@^4 lint 초안.md --munche
npx -y kordoc@^4 generate 초안.md -o 결과.hwpx --preset 보고서

# 마크다운의 ![](photo.png)를 실제 이미지로 임베드할 때
npx -y kordoc@^4 generate 초안.md -o 결과.hwpx --preset 보고서 --image-dir ".\images"
```

- `lint`는 md/txt 원고에만 사용한다. 보고서·계획서는 `--munche`를 붙이고, 기안문·통지·회의록은 문체 관행이 달라 기본 lint만 쓴다.
- 새 문서의 마크다운 이미지는 `--image-dir`로 Kordoc이 직접 임베드한다. 이 경우 `9_형식/scripts/place_image.py`를 쓰지 않는다. 생성 stderr의 "이미지 임베드: N개"가 md의 이미지 참조 수와 같은지 확인한다(4.15.6까지는 한글 파일명을 조용히 건너뛰었다).
- 보고서·계획서는 제목 직후 인용문(`>`)에 보고 목적 한 문장을 쓴다(요약박스, 없으면 경고). 4.13부터 위계·글꼴은 실결재 실측값으로 고정되며 마크다운 형태와 무관하게 같은 단계로 정규화된다. 세부 옵션은 `9_형식/references/kordoc.md`의 generate 절.

## 3. 기존 문서의 승인 이미지 지정 위치 배치

Kordoc `generate --image-dir`로 새 문서를 만드는 경우가 아니라, 서명·도장·신분증·통장사본·증명사진·일반 사진을 **기존 HWP/HWPX의 지정 위치**에 넣어야 할 때만 텍스트 작업을 끝낸 뒤 마지막에 배치한다. 언제 이 경로를 타는지(최종 제출 요건·승인 상태)는 `9_형식/라우팅.md`, 사용 승인은 `7_개인정보이미지/_안내.md`를 따른다.

정본은 `9_형식/scripts/place_image.py`다. 호환용 `9_형식/scripts/place_signature.py`, Kordoc `seal`, 내부 모듈 `9_형식/scripts/hwp_to_hwpx.py`·`9_형식/scripts/insert_signature_hwpx.py`를 새 작업에서 직접 호출하지 않는다.

필요 조건:

- 입력: `.hwp` 또는 `.hwpx`, 이미지 `.png`·`.jpg`·`.jpeg`·`.bmp` (`.hwp`는 이 작업 안에서만 임시 HWPX로 한 번 변환)
- 환경: Windows, 한컴, Python `pywin32`, PyMuPDF
- 출력: 원본과 다른 `.hwpx` 경로. HWP 입력도 최종본은 `*_완성본.hwpx`
- **넣을 자료가 PDF면 먼저 PNG로 바꾼다.** 쪽 전체를 그대로 이미지로 만들지 말고, PyMuPDF로 글자·도형·그림이 있는 영역(bbox)만 잘라 300dpi로 내보낸다. 도면·증서 PDF는 내용이 쪽 가운데 띠에만 있는 경우가 많아, 여백째 넣으면 양식 칸 안에서 실제 내용이 절반 크기로 찍힌다. 빈 칸을 채울 때는 칸 테두리를 `get_drawings()`로 재서 폭에 맞추고(좌우 2~3mm 여유) 세로는 가운데로 둔다.

```powershell
# 위치 조사
py -3 9_형식/scripts/place_image.py "신청서.hwpx" "통장사본.jpg" `
  --report --find "통장사본" --find "(서명)"

# 이름 끝에서 시작하도록 실측 배치
py -3 9_형식/scripts/place_image.py "신청서.hwpx" "서명.png" `
  --output "신청서_완성본.hwpx" `
  --anchor-para "신청인은 위 내용에 동의합니다" `
  --after-text "홍길동" --width-mm 24

# 일반 이미지: 조사한 좌·상단에 비율을 유지해 배치
py -3 9_형식/scripts/place_image.py "신청서.hwpx" "통장사본.jpg" `
  --output "신청서_완성본.hwpx" `
  --anchor-para "첨부 이미지" `
  --target-left-mm 25 --target-top-mm 120 --width-mm 80

# HWP 입력: 내부에서 임시 HWPX로 한 번 변환한 뒤 같은 실측 배치 실행
py -3 9_형식/scripts/place_image.py "신청서.hwp" "증명사진.jpg" `
  --output "신청서_완성본.hwpx" `
  --anchor-para "사진" `
  --target-left-mm 150 --target-top-mm 25 --width-mm 30
```

- `--anchor-para`는 목표 줄보다 위에 있는 고유 문단을 사용한다. 문서 제목(첫 문단)을 골라도 된다.
- `--after-text`는 글자 옆 서명·도장에 사용한다. 일반 이미지는 `--report`와 렌더를 확인한 뒤 `--target-left-mm` + `--target-top-mm`(또는 `--target-bottom-mm`)으로 명시 배치한다.
- `--after-text`의 글자가 쪽에 여러 번 나오면(표 안의 성명과 서명란의 성명 등) `--occurrence`는 쪽의 맨 위(`first`)·맨 아래(`last`, 기본값)를 고른다. 서명란은 보통 맨 아래라 기본값이 맞지만, 스크립트가 여러 곳의 위치를 알려주면 원하는 줄인지 확인한다. 가운데 것이 목표면 더 긴 글자(예: `청구인 홍길동`)로 지정한다.
- `9_형식/scripts/hwp_to_hwpx.py`와 `9_형식/scripts/insert_signature_hwpx.py`는 내부 모듈이므로 직접 실행하지 않는다.
- 스크립트는 이미지 원본 비율을 유지하고, 탐침 렌더 → 실측 → 역산 → 결과 렌더 검증과 페이지 경계 검사를 수행한다. 그림을 넣은 뒤 원본의 글자 배치(모든 쪽)가 조금이라도 바뀌면 저장하지 않고 멈춘다 — 이때는 `--anchor-para`를 목표 바로 위 문단으로 바꾸거나 `--page-relative`로 다시 시도하고, 그래도 멈추면 사용자에게 알린다.
- 여러 이미지는 검증된 앞 단계 HWPX를 다음 단계 입력으로 순차 처리하고 최종본을 만든 뒤 중간본을 정리한다.
- 기존 출력은 기본적으로 덮어쓰지 않는다. 사용자가 교체를 명시한 경우에만 `--overwrite`를 쓴다.
- HWP 원본은 절대 다시 저장하지 않고 임시 변환본도 정리한다. 최종 HWPX를 COM으로 다시 저장하지 않는다.
- 변환·배치에 실패하거나 요구 환경이 없으면 원본과 기존 출력을 그대로 두고 알린다. Kordoc `seal`이나 다른 도구로 대신하지 않는다.
- 성공 뒤 `7_개인정보이미지/사용기록.md`에 날짜·자산 ID·산출물·용도만 기록한다.

## 4. 검증

- 일반 HWP/HWPX: `npx -y kordoc@^4 validate 결과.hwpx`와 핵심 값 확인. 새 공문 원고는 생성 전 lint 경고도 확인.
- 조판을 눈으로 확인해야 하면 `npx -y kordoc@^4 render 결과.hwpx --format png -d 쪽/`으로 쪽별 PNG를 본다 (`.hwp`도 가능).
- 승인 이미지: `9_형식/scripts/place_image.py`의 XML 구조 검사와 한컴 렌더 실측 결과를 확인.
- 원본 대비 페이지·표·핵심 문구가 바뀌지 않았는지 확인한다.
- 임시 렌더와 작업 파일은 정리하고 최종 산출물만 남긴다.

# Glimmer 1.5 Turbo 로컬 세팅 및 코딩 하네스 (`glimmer-1.5-setup`)

OpenUncensored **Muse Glimmer 1.5 30B** 기반 커스텀 4비트(`Q4_U` W4A8) 가중치, `DFlash2` 보조 초안 모델(`INT4-Q4_K`), **1,048,576 토큰(104만 문맥)** 전용 `Gufo2-Long` ROCm/HIP 엔진, 대화·코딩 편집 하네스(`glimmer.py`, `session.py`, `coding.py`, `edit_preview.py`) 전체를 다른 Windows 기기에 그대로 복원하기 위한 저장소입니다.

## 기존 성능 기록 살펴보기

[요청별 성능 비교](app/reports/benchmarks.html)를 브라우저에서 열면 생성 속도·첫 토큰 대기·전체 시간·토큰 수를 작업군별로 비교하고, 현재 목록을 TSV로 저장할 수 있습니다. 실무 과제 3개의 원본·가속판·최종판 소요 시간과 정답 검사 결과도 함께 표시합니다. 설치 후에는 설치 폴더의 `reports/benchmarks.html`을 여세요.

2026년 12월 22일에 **32,768토큰** 설정으로 기록한 [합산 자료](app/reports/summary.json)와 [측정 조건](app/reports/Glimmer-실측.md)을 사용합니다. 현재 기본 1,048,576토큰 설정에서의 성능은 측정하지 않습니다. 로컬에서 읽는 정적 자료라 모델이나 서버 없이 동작합니다.

## 설치 전에 전송량 확인하기

[Plan.html](Plan.html)을 **저장소의 `plan/` 폴더와 함께** 내려받고 브라우저에서 여세요. 서버나 별도 패키지 없이 작동합니다. v1.0.0 기준 새 설치는 릴리스 파일 11개, 약 **16.64 GiB**를 받습니다. Q4_U 본체의 8개 파트는 설치 시 하나로 병합됩니다.

- 내려받기 속도를 입력하세요. `100 Mbps`와 `12.5 MB/s`는 같은 속도입니다. 이미 설치한 구성에 **보유 가정**을 체크하면 남은 전송량과 시간이 바뀝니다. 실제 설치 설정은 바뀌지 않습니다.
- 항목을 펼치면 설치 대상, 분할 파일명, 크기와 SHA-256 기준값이 나옵니다. **표 저장**은 필터와 관계없이 전체 파일의 수신 예상 바이트를 한글 TSV로 저장합니다.
- 표시한 시간은 전송만 계산합니다. 압축 해제, 병합, 검증과 설치 후 저장 공간은 별도입니다.

### Windows PC에서 실제 파일 확인

저장소 폴더의 PowerShell에서 실행하세요. `-PlanOnly`와 `-PlanJson`은 해당 기기의 설치 대상과 캐시를 읽고 설치 전에 종료합니다. 내려받기, 파일 복사, 바로가기 생성과 시스템 등록을 실행하지 않습니다. 대용량 가중치의 해시를 읽는 데 시간이 걸릴 수 있습니다.

```powershell
# 콘솔에서 확인
.\Setup.cmd -PlanOnly

# 경로를 변경한 설치의 예
.\Setup.cmd -PlanOnly -ModelsRoot "D:\Models"

# 결과를 별도 파일에 저장
.\Setup.cmd -PlanJson | Set-Content -Encoding UTF8 .\plan-local.json
```

Glimmer의 단일 초안 모델은 최종 파일과 같은 폴더의 `.downloading`을 확인합니다. 본체의 중간 병합 파일 `.merging`은 재사용하지 않습니다. `-PlanJson`에도 같은 경로 옵션을 줄 수 있습니다. 위 마지막 명령은 기존 `plan-local.json`을 덮어씁니다. 보관할 결과가 있으면 새 이름을 쓰세요.

`Plan.html`의 **점검 결과 불러오기**에서 JSON을 선택하거나 창에 끌어다 놓으세요. 결과에는 릴리스 파일 이름, 상태, 전송량과 검사 시각이 들어갑니다. 사용자 폴더의 절대 경로는 기록하지 않습니다. 페이지는 입력한 결과를 전송하거나 저장하지 않습니다. **새 설치 기준으로**를 누르면 결과와 보유 가정이 해제됩니다.

- **최종본 일치**와 **캐시 일치**는 크기와 SHA-256을 대조한 결과입니다. 런타임의 **설치 표식**은 설치기가 확인하는 대표 파일의 존재만 뜻합니다.
- **이어받기 예상**은 시스템 `curl.exe`가 있고 일부만 받은 경우입니다. 이어받기 지원 여부와 실제 설치 시점의 내용에 따라 전송량이 달라집니다. 완성된 단일 파일의 `.downloading`은 설치기에서 다시 받습니다.
- **불일치**와 **읽기 오류**가 있으면 해당 항목을 펼쳐 대상 파일과 경로를 확인하세요. 전송량이 0이어도 병합이나 압축 해제는 필요할 수 있습니다.

### 점검 도구 개발 및 테스트

`release-manifest.json`을 바꿨다면 `node plan/build.cjs`로 오프라인 목록을 갱신하고 `plan/profile.js`의 이름과 대상 순서를 대조하세요. 아래 테스트는 릴리스 파일을 내려받지 않습니다.

```powershell
node plan/build.cjs --check
node --test tests/plan.test.cjs tests/benchmarks.test.cjs
powershell -NoProfile -File .\tests\measure.ps1
```

## 포함 구성

- **실행기 및 코딩 하네스 (`app/`)**
  - `Glimmer.cmd` / `Glimmer-Fast.cmd`: 기본 104만 토큰 `Q4_U` + `Gufo2-Long` W4A8 가속 대화 실행
  - `Glimmer-Code.cmd`: 작업할 프로젝트 폴더를 끌어다 놓거나 실행해 `/read`, `/edit`, `/apply`, `/undo` 안전 편집 하네스로 코딩
  - `session.py`: 유휴 상태의 미스트랄 5 나노(포트 `18284`)가 켜져 있으면 안전하게 일시 정지 후 종료 시 자동 복구
  - 상세 명령어 및 사용법: [`app/사용안내.md`](app/사용안내.md)
- **GitHub Release (`v1.0.0`) 자동 다운로드 항목**
  - `glimmer-runtime.zip`: 커스텀 `Gufo2-Long` (1M 문맥) 및 `Gufo2` (32K) HIP/ROCm 런타임, 토크나이저, 포터블 Python 3.12 (`py/`), Vulkan 백업 엔진
  - `dflash-Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf` (1.75 GiB): DFlash2 투기적 디코딩 초안 가중치
  - `Glimmer-OpenUncensored-Q4_U.gguf` (14.61 GiB, `1.9 GiB` 분할 파트 자동 병합 + SHA-256 및 `Q4_U.json` 무결성 검증)

## 다른 기기에서 설치 및 실행 방법

1. 이 저장소를 클론하거나 ZIP으로 내려받아 압축을 풉니다.
   ```powershell
   git clone https://github.com/Ulsancl/glimmer-1.5-setup.git
   cd glimmer-1.5-setup
   ```
2. **`Setup.cmd`를 더블클릭**하거나 PowerShell에서 아래 명령을 실행합니다.
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\Install.ps1
   ```
   - 기본 설치 경로: `%USERPROFILE%\Documents\ChatGPT\로컬 모델\Glimmer-1.5-Turbo` (`-ModelsRoot "D:\Models"` 등으로 변경 가능)
   - 분할된 릴리스 파트를 이어받기(`curl.exe`)로 내려받고, 파트별 및 최종 병합 파일의 **SHA-256 해시를 검증**한 뒤 임시 파트를 자동 정리합니다.
   - 설치가 끝나면 바탕화면에 **`Glimmer 1.5 Turbo`**, **`Glimmer 1.5 Code`** 바로가기가 생성됩니다.

# Glimmer 1.5 Turbo 로컬 세팅 및 코딩 하네스 (`glimmer-1.5-setup`)

OpenUncensored **Muse Glimmer 1.5 30B** 기반 커스텀 4비트(`Q4_U` W4A8) 가중치, `DFlash2` 보조 초안 모델(`INT4-Q4_K`), **1,048,576 토큰(104만 문맥)** 전용 `Gufo2-Long` ROCm/HIP 엔진, 대화·코딩 편집 하네스(`glimmer.py`, `session.py`, `coding.py`, `edit_preview.py`) 전체를 다른 Windows 기기에 그대로 복원하기 위한 저장소입니다.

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

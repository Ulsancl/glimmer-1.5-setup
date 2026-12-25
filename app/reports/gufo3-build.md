# Gufo3 Q4_H 혼합 정밀도 검증

기존 OpenUncensored Q4_U 본체의 416개 Q4_K 행렬과 313개 F32 정규화 벡터를 유지했다. `token_embd.weight`와 `output.weight`에는 동일한 OpenUncensored BF16 원본에서 생성한 Q6_K의 바이트를 그대로 넣었다. 새 가중치는 `models/Glimmer-OpenUncensored-Q4_H.gguf` 한 파일이며, 크기는 16,379,702,464바이트다.

새 엔진은 `native/gufo3/runtime/gufo.exe`다. `--muse-w4a8`과 DFlash2 설정을 그대로 유지하고 프로세스 환경변수 `GUFO3_Q6`로 선택한다.

| 값 | 입력 임베딩 | 출력층 | 추가 참조 파일 |
|---|---|---|---|
| `both` 또는 미지정 | Q6_K | Q6_K | 없음 |
| `embed` | Q6_K | Q4_K | 같은 폴더의 Q4_U |
| `head` | Q4_K | Q6_K | 같은 폴더의 Q4_U |

Q6_K 출력층은 FP32 정규화 후 기존 Q6_K 행렬곱을 사용한다. 타깃과 DFlash2가 같은 출력 가중치를 읽는다. Q6_K 출력 모드에서는 Gufo2의 출력층 타일 복사와 초안 출력 W4A8 선택이 적용되지 않는다. Q4_K 본체는 원래 W4A8 검증과 재배열을 그대로 거친다. `embed`와 `head`에서는 보완할 한 행렬만 Q4_U에서 읽으며 장치에 같은 행렬 두 개를 동시에 할당하지 않는다.

## 검증 결과

- `tools/gufo_hybrid.py`가 731개 텐서의 입력과 디스크 재읽기 SHA-256을 비교했다. 개별 해시는 `reports/gufo3-hashes.json`에, 전체 해시와 원본 파일 정보는 `models/Q4_H.json`에 있다.
- `tools/gufo3_check.py`가 GPU 의존성 없이 Muse의 실제 헤더 로더를 사용했다. 세 모드의 파일 구조, 채팅 템플릿과 텐서 형식이 일치했다. 잘못된 모드 입력은 거부됐다. 결과는 `reports/gufo3-cpu.json`에 있다.
- `tools/gufo3_build.py`가 Gufo2의 기존 호스트 레지스트리와 변경 없는 개체 파일을 읽기 전용으로 재사용하고 변경한 다섯 컴파일 단위를 새 폴더에서 빌드했다. 따라서 버전 출력의 확장 소스 표시는 `../g2/muse`로 유지된다. 별도 실행 파일과 변경 패치의 식별자는 `reports/gufo3-artifact.json`에 있다. 두 런타임의 DLL 및 토크나이저 해시는 일치하고 실행 파일만 다르다.
- 이 검증 범위는 파일·호스트 코드·컴파일 및 링크까지다. GPU에서 실제 응답의 품질과 속도를 비교해야 한다.

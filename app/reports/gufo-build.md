# Windows용 Glimmer 1.5 Gufo 검증 기록

2026-12-22에 Windows x64와 gfx1151을 대상으로 [Gufo e9410e0c](https://github.com/gufo-org/gufo/tree/e9410e0c75839786e7c9e194cc5f345b473b94ec)와 [Muse 0.5.0](https://github.com/mecattaf/muse-glimmer-gufo-extension/tree/0d2c869a340f5b42c1cb808a8da3defaa659b69a)을 함께 빌드했다. Extension API는 0.3.117이다. 원본 ZIP 두 개의 SHA-256은 `tools/build_env.py`에서 확인한다. 로컬 포팅 코드는 `tools/gufo_port.py`, `sources/windows_muse.hpp`, `tools/gufo_fusion.py`에 있고 자동 생성한 차이는 `sources/gufo-win.patch`에 있다.

## 검증 범위

- `native/gufo/verified.json`이 실행 파일 1개, DLL 19개, 토크나이저 파일 2개와 라이선스 묶음 1개의 SHA-256을 기록한다. `reports/gufo-imports.json`은 각 PE 파일의 의존성을 기록한다. Windows 시스템 및 장치 드라이버는 별도다.
- 실행 파일과 DLL은 Windows x64 용도다. PATH를 System32와 Windows로 제한한 상태에서 버전과 서버 도움말을 열고 Muse GGUF 및 DFlash 옵션을 확인했다. GPU 연산에는 이 PC의 TheRock SDK `.kpack`, `bin/hipblaslt/library`, `bin/rocblas/library`가 필요하다.
- OpenUncensored 원본 BF16 GGUF·Q4_K_M 사본·Q4_K_M DFlash2의 202,048개 어휘 문자열과 ID를 원본 토크나이저와 비교했다. 1.5용 GGUF 로더와 같이 rank 4에서 원래 축 뒤에 추가된 크기 1의 축만 제외하여 본체 731개 텐서의 형태를 대조했다. Q4_K_M에는 F32 벡터 313개, Q4_K 행렬 365개, Q6_K 행렬 53개가 있다. 임베딩은 Q4_K, 출력층은 Q6_K다.
- Rust 토크나이저에 원본 GGUF 템플릿을 전달하고 한국어 사용자의 메시지가 low·medium·high·xhigh에서 렌더링되는지 확인했다. 이 단계에서는 모델을 구동하지 않았다.
- 현재 실행기는 Gufo를 1세션, 최대 32,768 토큰의 텍스트 벤치마크에 사용한다. 이미지 입력은 빌드에서 제외했다. Muse 0.5.0의 API는 네이티브 도구 호출을 지원하지 않는다. [균일 Q4_K 전용 W4A8](https://github.com/mecattaf/muse-glimmer-gufo-extension/blob/0d2c869a340f5b42c1cb808a8da3defaa659b69a/docs/W4A8.md)은 이 혼합 양자화에 적용하지 않았다.

## 선택적 GPU 커널

`GUFO_MUSE_FUSE_NORM=1`로 실행한 프로세스에서만 어텐션 후 잔차 합산과 FFN 입력 RMSNorm을 하나의 커널로 실행한다. 기본값은 꺼짐이다. 두 개의 정규화 상수와 부동소수점 반올림 위치, 합산 순서를 그대로 유지한다. W4A8·단계 타이머·빠른 프리필 구간에서는 원래 경로를 쓴다.

실제 GPU에 6,656열의 합성 입력을 전달해 1·4·5·8·9·16·64행의 잔차와 정규화 출력 버퍼를 확인했다. 1회와 누적 826회 시점에서 모든 출력 비트가 일치했다. ABBA 두 세트, 구간당 200회로 잰 8행 중앙값은 기존 19.102µs, 결합 후 14.715µs였다. 이 측정은 해당 커널에만 해당한다. 실제 모델의 토큰 처리량과 품질은 별도 실험이 필요하다.

원자료는 `logs/gufo-norm-test.log`, 요약은 `reports/gufo-norm.json`에 있다. `tools/gufo_package.py`를 인자 없이 실행하면 완료된 양자화 파일의 메타데이터를 다시 검증한다. `tokenizer` 인자는 Rust 토크나이저를 검증하고 `package` 인자는 컴파일 결과를 다시 패키징한다.

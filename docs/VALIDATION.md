# v0.1.0 검증 기록 및 인수 절차

## 이 작업에서 확인한 범위

Linux x86-64, Python 3.12.14, PyTorch 2.8.0+cpu, ONNX Runtime CPU 1.24.4, rawpy 0.28.0 / LibRaw 0.22.2, Qt 6.9.3 offscreen. 자동 테스트 21개 통과, 4개 건너뜀. 설치 대상 Windows의 실행 결과와 구분한다.

- 공개 Canon EOS 5D Mark II CR2 1개의 디코딩 및 EXIF 확인. 별도 프로세스에서 이 1장에 대한 순차 분석 0.87초, 프로세스 최대 RSS 167.5 MiB. 부팅·GUI·학습 제외, 처리량 추정에 쓸 수 없는 단일 측정이다.
- 같은 사진의 테스트용 복사본과 생성한 XMP로 매칭, 학습, 예측, 기록 및 수정값 재수집을 실행했다. 사진을 복제해 서로 다른 ID를 만들었으므로 독립 촬영 검증이나 정확도 평가가 아니다. 실제 보정한 Lightroom 샘플은 제공되지 않았다.
- 합성 데이터에서 세션 분리, 누락·0·As Shot 구분, FP32 ONNX와 복원 모델 일치, 승인 전 저장 방지, 버전 유지, 재학습, 스타일 복제·삭제, 새 DB로 이전, 손상된 백업 거부를 확인했다.
- 직접 만든 RDF로 마스크, 별점, 프로파일, 기존 노출과 별도 .acr 보존, 새 XMP 생성과 되돌리기, 외부 변경 거부를 확인했다. XML 직렬화 시 공백·인코딩·접두사 등이 달라질 수 있다. 원래 바이트는 SQLite에 보관한다.
- 한국어 경로, GUI 시작 및 파일 열기, 테스트 특징 캐시를 사용한 GUI 예측·선택 저장·되돌리기, 작업 일시정지·재개·취소, 정수 5,000개 대기열 처리, 모의 네트워크 오류 및 GPU 실패를 확인했다. 실제 RAW 5,000장과 SMB 공유는 미검증이다.

## 재현

Windows에서는 README의 개발 환경과 아래 변수를 사용한다. 각각 실제 검증 대상 파일의 경로를 넣는다. 검증자는 카메라 메뉴와 파일 정보를 통해 압축 종류를 따로 대조한다. 검사는 모델명과 RAW 디코딩을 확인한다. 샘플이 없으면 해당 검사를 건너뛴다.

```powershell
$env:LRAI_RAW = 'D:\fixtures\sample.CR2'
$env:LRAI_A7M5_COMPRESSED = 'D:\fixtures\compressed.ARW'
$env:LRAI_A7M5_LOSSLESS = 'D:\fixtures\lossless.ARW'
$env:LRAI_UNC = '\\server\share\sample.NEF'
python -m pytest -q -rs
python -m scripts.benchmark D:\fixtures
```

Linux에서는 Python 3.12 가상환경에서 먼저 python -m pip install torch==2.8.0+cpu --extra-index-url https://download.pytorch.org/whl/cpu 를 실행하고 python -m pip install -r requirements.txt pytest 로 나머지를 준비한다. OMP_NUM_THREADS=1, LRAI_RAW에 공개 샘플 경로를 지정해 python -m pytest -q -rs 를 실행한다. 현재 건너뛴 4건은 A7M5 압축·무손실 2종, 실물 UNC, CUDA/ROCm 연산이다.

## Lightroom Classic 수동 검사

1. 원본과 분리한 로컬 복사본과 빈 테스트 카탈로그를 사용한다. 카메라 기종, 펌웨어, RAW 종류, Windows 및 Lightroom 버전, 프로세스 버전을 기록한다. A7M5 두 압축 형식부터 시작해 A7C II, A7 IV, CR2/3, NEF/NRW를 반복한다.
2. 별점·라벨·한글 키워드·IPTC·저작권·프로파일·크롭·회전·렌즈·마스크·기존 노출을 설정한다. Lightroom에서 Ctrl+S로 파일에 저장한다. 별도 .acr가 있다면 함께 보관한다. Get-FileHash로 모든 원본과 사이드카의 SHA-256을 기록한다. 설정이 없는 RAW도 하나 준비한다.
3. 실제 작가가 보정한 독립 예식 두 세션 이상으로 학습한다. 유사 연사와 같은 예식은 동일 세션명을 사용한다. 검증 세션은 고정된다. 모델 선택에 쓴 검증 외의 제3의 예식으로 일반화 성능을 평가한다. 예측 오차와 특수 조명 확인 표시를 기록한다.
4. 테스트 카탈로그의 자동 XMP 쓰기를 끄고 Lightroom을 닫는다. 프로그램에서 예측 후 아직 파일 해시가 같은지 확인한다. 미리보기 전용 파일과 내장 JPEG 경고가 뜬 RAW는 저장하지 않아야 한다. 일부 사진만 체크해 저장한다.
5. Lightroom에서 선택 사진의 메타데이터를 파일에서 읽는다. 변경한 값과 보호한 값, WB 상태, 새 사이드카 적용, 마스크·렌즈·프로파일과 기존 항목을 직접 비교한다. 파일을 다시 저장하지 않은 상태에서 작업 되돌리기를 실행해 바이트 단위 원상 복구와 새 XMP 제거를 확인한다.
6. 다시 저장해 Lightroom에서 읽고 일부만 수동 조정 후 Ctrl+S를 누른다. 현재 보정값 학습하기의 차이와 미승인 사진 제외를 확인한다. 기존 모델과 MAE를 대조하고 이전 버전 전환을 시험한다. Lightroom이 바꾼 파일은 되돌리기로 덮어쓰지 않아야 한다.
7. RAW와 .acr의 SHA-256, 노출 기본 보호, 미선택 사진 및 카탈로그에 대한 프로그램의 직접 쓰기 부재를 확인한다. 파일 교체 직전 검사와 운영체제 교체 호출 사이에는 경쟁 가능성이 있어 동시에 다른 프로그램으로 쓰지 않는다. NAS 동작은 해당 서버의 파일 잠금·이름 변경·내구성 보장에 의존한다.

## 물리 환경 검증표

아래 전부 실기 미검증이다. 각 행에서 공통 오프라인 설치, 시작 메뉴와 바탕화면, RAW 미리보기, 학습, 추론, 자동 보정, XMP 저장, CPU 전환, 백업·다른 PC 복원 및 동일 모델 추론, 재학습, 업데이트와 제거 후 데이터 유지까지 반복한다. 실제 장치명과 드라이버, 설정 창 연산 결과, 사용 RAM·VRAM, 지연시간과 오류를 기록한다.

| 검증 대상 | 기본 학습 | 추론 후보 | 추가 확인 |
|---|---|---|---|
| Intel / AMD CPU 전용 | PyTorch CPU | ONNX CPU | GPU 런타임 불가 시 PyTorch CPU |
| NVIDIA RTX 20·30·40·50 각 세대 | CPU | DirectML, CPU | 별도 환경에서만 CUDA 및 RTX 50용 호환 torch 검사 |
| AMD Radeon RX 6000·7000·9000, Ryzen 내장 각 계열 | CPU | DirectML, CPU | ROCm은 공식 조합이 확보된 별도 환경에서만 검사 |
| Intel Arc / 내장 각 계열 | CPU | DirectML, CPU | 공유 메모리 및 다중 GPU 선택 |

실물 GPU가 없어서 Windows ML·CUDA·ROCm·torch-directml 학습을 인증하지 않았다. 설치본에 선택형 학습 런타임은 없다. 대체 PyTorch 실험은 독립 가상환경에서만 수행한다. DirectML EP는 FP32 Gemm 연산을 검사하며 CPU EP 폴백을 금지한 세션이 성공해야 선택된다. PyTorch 학습 후보는 손실·역전파·파라미터 갱신을 실행해 기댓값을 검사한다. 실제 추론은 FP32 기준과 비교하며 허용 오차는 rtol 1e-5, atol 0.01이다. GPU 드라이버 수준 종료나 운영체제 강제 종료는 예외 복구 범위 밖이다.

RAM 8·16·32·64GB 및 VRAM 4·6·8·12·16GB, 공유형 장치에서 1천·5천 장으로 재시험한다. 외장 SSD·NAS 연결 해제 및 재연결, 저장 중 취소와 재시도도 복제본으로만 시험한다. 사용량 표시는 OS에서 제공할 때만 GPU 전체 엔진 중 최대값과 전용 메모리 합계를 보여준다. 개별 GPU별 사용률 및 엄격한 DirectML 메모리 상한은 제공하지 않는다.

## 설치 후보 검증

이 작업에서 Linux NSIS 3.11로 공통 설치 파일을 교차 빌드했다. 설치 모듈은 NSIS의 PE32 부트스트랩이고 포함된 Python 및 애플리케이션은 Windows x64용이다. 설치 파일을 7-Zip으로 별도 폴더에 추출하고 python scripts/verify_setup.py 추출폴더 로 27,321개 파일 전부가 스테이징 원본과 SHA-256이 일치함을 확인했다. 패키지 무결성 검사이며 Windows 실행, 서명, 드라이버 호환성 또는 Lightroom 검증을 대신하지 않는다. Inno Setup 스크립트와 Windows Actions는 이 환경에서 실행하지 않았다.

- 설치 파일 크기 295,604,527 바이트
- SHA-256 `c6226b87e64bc92bd056b4e04274681edb865ac663efbbd2d7eec14d8d119cf8`

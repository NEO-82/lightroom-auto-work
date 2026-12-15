# Lightroom AI Editor v0.1.0

Windows x64용 오프라인 웨딩 RAW 보정 도구의 시험판. 사진별로 보정값을 추정해 XMP 사이드카를 저장하고 Lightroom Classic에서 최종 렌더링한다. Adobe 공식 제품이 아니다. 실제 고객 사진에 적용하기 전 복제 폴더에서 [검증 절차](docs/VALIDATION.md)를 진행한다. 인터넷, Adobe 계정, 외부 AI 서비스는 프로그램 실행에 필요하지 않다.

## 시작하기

1. 설치 후 시작 메뉴에서 Lightroom AI Editor를 실행한다. 설정에서 실제 연산을 통과한 학습·추론 장치를 각각 확인한다. 실패 시 CPU 전용을 선택한다.
2. 브랜드를 선택하거나 관리에서 생성한다. Lightroom Classic에서 직접 편집한 RAW를 선택하고 Ctrl+S로 메타데이터를 파일에 저장한다. 보정 스타일 학습에서 **예식 하나씩** 폴더를 등록한다. 같은 예식의 다른 폴더나 다른 카메라에는 반드시 같은 세션명을 입력한다. 하위 폴더를 포함하며 파일 이름이 같은 RAW가 같은 폴더에 여러 개면 제외한다.
3. 첫 세션만 등록하면 자료가 보관되고 검증용 세션 부족 메시지가 나온다. 다른 예식을 추가한다. 각 항목에 최소 학습 4장과 별도 검증 2장의 값이 필요하다. 이 숫자는 계산을 위한 하한이다. 검증 표본 10장 또는 학습 30장 미만이면 모두 확인 대상으로 분류한다. 모델 이력에서 항목별 평균 절대 오차와 이전 버전을 확인한다.
4. 사진 불러오기 → AI 자동 보정 → 썸네일별 보정값 검토. 확인 대상은 기본 선택 해제된다. 검토 후 원하는 사진만 체크한다. 예상 보정 결과는 자체 근사 렌더링이다. Adobe 프로파일이나 기존 로컬 마스크를 렌더링하지 않는다.
5. Lightroom의 기존 미저장 편집을 먼저 저장하고 동시 쓰기를 중지한다. XMP 저장에서 대상 수를 확인하고 승인한다. Lightroom Classic에서 해당 사진을 선택해 **메타데이터 → 파일에서 메타데이터 읽기**를 실행한다. 이 명령은 카탈로그의 미저장 변경을 잃게 할 수 있다. 되돌리기는 전체 스타일 중 마지막 저장 묶음 대상이며 외부에서 수정한 XMP는 건너뛴다.
6. 수정 학습은 Lightroom에서 다시 보정하고 Ctrl+S를 누른 뒤 같은 브랜드와 폴더에서 현재 보정값 학습하기를 선택한다. AI와 다른 값을 검토하고 직접 체크한 사진만 등록한다. 기존 학습 자료를 합쳐 재학습하며 기존 검증 오차가 하나라도 악화되면 새 모델을 자동 활성화하지 않는다. 관리 → 재학습은 원본 없이도 가능하다.

## 데이터와 이전

기본 저장소는 %LOCALAPPDATA%\LightroomAIEditor\editor.sqlite이다. 데이터 메뉴에서 빈 로컬 폴더로 복사해 위치를 변경할 수 있다. 기존 복사본은 보존된다. 설치 경로 안에 보관하지 않는다. 제거 전 백업을 권장한다.

데이터 → AI 학습 데이터 백업으로 새 .lraibackup을 만든다. 새 PC에서 AI 학습 데이터 복원을 선택한다. 이름 중복 시 새 스타일로 추가한다. 브랜드별 설정·버전·검증 결과·학습 특징·정답·AI의 최초 값·FP32 가중치와 ONNX를 담는다. 체크섬과 형식 버전을 확인한다. 사진별 학습 키는 RAW 내용의 SHA-256이다. 경로·장치·로컬 복원 이력은 옮기지 않는다. 장치를 재검사한다. 새 특징 버전 도입 시 원본에서 다시 추출해야 한다. RAW 포함을 선택하면 현재 열린 폴더의 RAW가 ZIP 내부 raw/ 아래에 보관된다. 자동으로 원본을 풀지 않으며 필요시 별도로 추출한다. 암호화나 서명 기능은 없다. 신뢰하는 백업만 사용한다.

## Windows 빌드

목표 환경은 Windows 10 22H2 또는 11, Intel/AMD x64, RAM 8GB 이상, 설치 여유 4GB 이상이다. GPU는 선택이며 DirectML에는 DirectX 12 및 호환 드라이버가 필요하다. 검증된 최소 사양은 아직 없다. Windows N은 Media Feature Pack이 필요할 수 있다. 필요 시 Microsoft Visual C++ 2015–2022 x64 재배포 패키지를 설치한다.

개발 PC에 Python 3.12 x64와 Inno Setup 6.4 이상 6.x를 설치한다. 저장소 루트의 PowerShell에서 실행한다.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install uv pytest==9.2.0 -r requirements.txt -c installer/windows-constraints.txt
python -m pytest -q -rs
python editor.py
.\scripts\build.ps1
```

최초 빌드는 Python NuGet과 PyPI에 연결한다. 새 빌드마다 이전 build/runtime 폴더를 다른 위치로 옮기고 시작한다. Windows 빌드 스크립트는 독립 Python 런타임으로 실행 검사 후 Inno Setup을 호출한다. Linux 교차 빌드는 Python 3.12와 uv 환경에서 python scripts/stage.py 후 makensis installer/setup.nsi를 실행한다. PyInstaller 단일 파일의 시작 지연과 DLL 수집 불확실성을 피하기 위해 설치 폴더에 독립 런타임을 배치한다. 최종 사용자는 Python을 설치하지 않는다. 설치 파일은 dist/Lightroom_AI_Editor_v0.1.0_Windows_x64_Setup.exe이다. GitHub Actions도 Windows 설치·실행·제거 검사를 정의한다. 빌드 전 [배포 조건](LICENSES.md)을 확인한다.

## 처리 원칙

ARW, CR2, CR3, NEF, NRW는 LibRaw가 실제 디코딩한 경우에만 분석한다. DNG, JPG/JPEG, TIF/TIFF는 미리보기 전용이다. 내장 JPEG는 사진 선택을 돕는 용도다. 촬영 WB 배율을 Lightroom 켈빈 값으로 간주하지 않는다. Custom WB에서만 색온도와 색조를 학습한다. WB 수치가 바뀌면 Custom으로 저장한다. 누락값은 손실 계산에서 제외한다. 기본 자동 항목은 색온도·색조·하이라이트·어두운 영역이다. 노출은 꺼져 있고 활성화 시 기본 절대 범위는 ±0.30 EV다. 비활성 항목은 기존 값을 유지한다.

23개 특징과 PyTorch 선형 회귀를 사용한다. RGB 통계와 명암 분위수, 클리핑·암부 비율, 카메라 식별 특징, 촬영 WB·ISO·셔터·조리개·플래시를 사용한다. 기종·플래시 상태가 같고 12초 이내이며 색 분포가 가까운 경우 직전 사진의 WB와 색감 예측을 20% 반영한다. 확인 표시는 표본 수·분포·조명·오차에 따른 규칙이다. 웨딩 장면·피부·드레스 인식이나 카메라 간 색 보정은 검증되지 않았다.

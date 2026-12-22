# 외부 구성 요소 및 배포 검토

이 저장소에 Adobe 제품이나 사진, 고객 학습 데이터, 모델 가중치를 포함하지 않는다. Lightroom 및 Camera Raw는 Adobe의 상표이며 이 프로젝트는 독립 도구다. 소스 자체의 공개 라이선스는 소유자가 아직 정하지 않았다.

설치 폴더 runtime/LICENSE.txt 및 runtime/Lib/site-packages 내 패키지별 LICENSE, NOTICE, COPYING, .dist-info/licenses와 제3자 고지를 유지한다.

| 구성 요소 | 주 라이선스 또는 확인 위치 |
|---|---|
| CPython 3.12.10 | PSF, Python NuGet의 LICENSE.txt |
| PySide6 Essentials, Shiboken6, Qt | LGPLv3 / GPL / 상용 중 해당 조건. DLL 동적 연결 및 교체 가능. https://www.qt.io/licensing/open-source-lgpl-obligations 및 https://download.qt.io/archive/qt/6.9/6.9.3/ |
| rawpy, LibRaw | rawpy MIT, LibRaw LGPL 2.1 또는 CDDL. wheel에 포함된 코덱 및 OpenMP 별도 확인 |
| PyTorch CPU, NumPy, ONNX | BSD 계열 및 각 배포물의 타사 고지 |
| ONNX Runtime | MIT, third-party notices. DirectML.dll 및 MSVC DLL에는 Microsoft 별도 조건 적용 |
| OpenCV Headless, Pillow, ExifRead, lxml, psutil | 각각 wheel의 LICENSE 및 THIRD-PARTY 문서 참고 |
| NSIS, Inno Setup | 빌드 도구별 배포 조건 적용 |

현재 산출물은 사내 검증용 후보 빌드다. Microsoft DirectML 및 VC 런타임 재배포 권한, Qt와 LibRaw 등의 정확한 대응 소스 및 고지 제공 의무, 코덱과 의존 라이브러리별 배포 조건을 모두 확인한 후 외부 배포해야 한다. 상용 배포 승인을 의미하지 않는다. CUDA, ROCm, torch-directml은 포함하지 않는다.

검증용 Canon 파일은 rawpy 공개 테스트 자료(https://github.com/letmaik/rawpy/tree/main/test, 원출처 rawsamples.ch, CC BY-NC-SA 4.0)로 로컬에서만 사용하며 프로그램이나 저장소로 재배포하지 않는다.


v0.3.1의 별도 RAW 엔진은 LibRaw의 고정 커밋 https://github.com/LibRaw/LibRaw/tree/2dba47617082c23ac149d4840457c468f0f5e632 에서 빌드한 교체 가능한 DLL에 동적 연결한다. 원본 소스 ZIP, COPYRIGHT, LICENSE.CDDL, LICENSE.LGPL을 runtime/raw-engine에 함께 저장하며 라이브러리 소스 수정은 하지 않는다. 브리지 소스는 native/raw_decode.cpp에 있다. CI에서 사용하는 공개 테스트 RAW는 빌드나 고객 데이터에 포함하지 않는다.

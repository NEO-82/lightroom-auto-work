# Windows x64 배포

[버전별 설치 파일](https://github.com/NEO-82/lightroom-auto-work/releases)에서 원하는 버전을 열어 `_Setup.exe`와 `SHA256SUMS.txt`를 같은 폴더에 받는다. Windows PowerShell에서 해당 폴더로 이동한 뒤 아래 명령을 실행한다.

```powershell
$version = '0.1.0'
$file = "Lightroom_AI_Editor_v${version}_Windows_x64_Setup.exe"
$sha = (Get-FileHash -Algorithm SHA256 -LiteralPath $file).Hash.ToLowerInvariant()
if ((Get-Content -Raw .\SHA256SUMS.txt).Trim() -cne "$sha  $file") { throw 'SHA-256 mismatch' }
"SHA-256 OK"
```

파일명이나 해시가 다르면 실행하지 않는다. SHA-256은 전송 무결성을 확인하며 게시자 코드 서명은 포함되지 않는다. [Actions](https://github.com/NEO-82/lightroom-auto-work/actions/workflows/windows.yml)에서도 성공한 실행의 Summary에서 두 파일이 든 아티팩트를 받을 수 있다. Actions 다운로드는 로그인 및 보관 기한이 적용된다. 장기 배포는 Releases를 사용한다.

## 새 버전

1. 다음 버전의 소스와 변경 내역을 준비하고 루트 VERSION에 예를 들어 `0.1.1`을 한 줄로 기록한다. 프로그램 내부 버전 표기도 해당 개발 작업에서 맞춘다. 태그를 먼저 만들지 않는다.
2. PR로 Windows 빌드를 검사한 뒤 main에 반영한다. PR에서는 게시 권한을 사용하지 않는다. main 푸시 또는 main에서 실행한 Run workflow가 테스트, Inno Setup 빌드, 설치 파일 해시 검사, 설치 후 파일별 비교, 프로그램 실행 및 제거 검사를 수행한다.
3. 게시 작업이 같은 실행의 결과물을 다시 받아 검증한다. 해당 버전이 처음이면 대상 커밋으로 초안과 두 자산을 만들고, 다시 내려받아 검증한 후 공개한다. 이미 게시된 버전은 유지한다. 동일 버전의 재빌드는 Actions에서만 제공되며 릴리스 해시는 과거 설치본을 기준으로 한다.
4. 실패 시 실행 로그와 Releases의 초안, 태그를 점검한다. 초안이나 같은 이름의 태그가 남아 있으면 자동으로 덮어쓰지 않는다. 담당자가 원본 커밋과 두 파일을 확인한 뒤 정상 초안을 게시하거나 새 버전으로 다시 진행한다. 이전 공개 버전의 태그를 이동하거나 자산을 삭제하지 않는다.

## 권한과 데이터

저장소에 Actions가 활성화되어 있고 GitHub 공식 actions가 허용되어야 한다. 워크플로 파일 변경을 푸시하려면 저장소 Contents와 Workflows 쓰기 권한이 필요하다. 게시 작업은 GitHub가 실행마다 발급하는 GITHUB_TOKEN에 contents: write만 요청한다. 개인 토큰을 소스나 설정 파일에 저장하지 않는다. 조직 정책에서 쓰기를 막으면 관리자가 해당 제한을 확인한다.

실행 파일과 해시 목록만 Release에 첨부한다. GitHub는 태그별 소스 압축본도 자동 제공하므로 공개할 소스와 커밋 작성자 이메일을 사전에 점검한다. 고객 사진, 메타데이터, 개인 DB, 학습 자료, 비밀값, 설치 파일은 Git에 커밋하지 않는다. 배포 전 LICENSES.md의 조건을 검토한다.

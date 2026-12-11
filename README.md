# hwpx-migrator

**폴더째 HWP를 HWPX로 옮기는 Windows 일괄 변환기.** 변환은 설치된 한컴오피스 한글이 직접 하고, 이 도구는 그 앞뒤를 맡습니다. 변환할 수 있는 파일인지 미리 진단하고, 변환이 끝나면 다시 열어 검증하고, 검증을 통과한 원본만 보관 폴더로 옮깁니다.

교사가 몇 년 치 업무 자료(시험 원안지, 계획서, 공문)를 한 번에 HWPX로 바꾸려고 만들었습니다. 실제 PC의 HWP 5천여 개를 이 도구로 변환·검증했습니다.

**[⬇ 배포판 내려받기 (Windows, 설치 불필요)](https://github.com/juvilan/hwpx-migrator/releases/latest)** — ZIP을 풀고 `HwpxConverter.exe`를 실행하세요.

| [파일 찾기] — 사전 진단 결과 | 변환 완료 |
|---|---|
| ![파일 찾기 화면: 폴더별 HWP 개수와 사전 진단으로 걸러진 암호·빈 파일](docs/screenshot-scan.png) | ![변환 완료 화면: 5개 변환+보관, 2개 변환 불가](docs/screenshot-done.png) |

## 다른 변환기와 다른 점

| | 순수 변환 라이브러리 (HWP 이진 → XML 직접 변환) | **hwpx-migrator** |
|---|---|---|
| 변환 결과 | 한글 저장본과 대부분 같음 (속성 99% 수준) | 한글이 직접 저장 → **한글 저장본 그대로** |
| 실행 환경 | 어디서나 | Windows + 한글 설치 PC |
| 변환 후 검증 | 보통 없음 | HWPX를 다시 열어 **쪽수·본문 글자 대조** |
| 원본 처리 | 사용자 몫 | 검증 통과한 원본만 원래 폴더 구조 그대로 보관 |
| 대상 | 개발자 | **교사·사무직** (창 화면, 관리자 권한·Python 설치 불필요) |

한글이 없는 서버·맥에서 변환해야 한다면 [kordoc](https://github.com/chrisryugj/kordoc) 같은 순수 변환기가 맞습니다.

## 주요 기능

- **사전 진단**: [파일 찾기] 단계에서 파일 머리만 읽어 빈 파일·없는 파일·암호 문서·배포용 문서·손상 의심 파일을 미리 골라 개수를 보여 줍니다. 이 파일들은 한글을 띄우지 않고 건너뛰고, 끝나면 이유별 목록(`…_변환불가목록.txt`)을 남깁니다.
- **검증 후 보관**: 임시 이름으로 저장 → 다시 열어 쪽수·본문 대조 → 통과하면 정식 이름으로 바꾸고 원본을 보관 폴더로 이동. 중간에 멈춰도 만들다 만 HWPX가 남지 않습니다.
- **멈추지 않는 일괄 처리**: 한글이 질문 창을 띄우면 그 파일만 '확인 필요'로 건너뛰고, 3분 넘게 응답이 없으면 한글을 다시 띄워 다음 파일로 넘어갑니다. 사용자가 쓰던 한글 창은 건드리지 않습니다.
- **다시 실행하면 이어서**: 결과 기록(CSV)을 보고 이미 처리한 파일은 건너뜁니다.
- **형식 자동 판별**: 이름만 `.hwp`인 HWPX·한글 XML(HWPML)·HWP 3.x도 내용을 보고 알맞은 형식으로 엽니다.
- **설치 없는 배포판**: 전자서명된 공식 Python 실행 파일의 이름만 바꿔 쓰므로, 스마트 앱 컨트롤·백신의 '서명 없는 프로그램' 차단을 덜 받습니다.

## 한계

- 한컴오피스 한글(2018 이상 권장)이 설치된 Windows에서만 동작합니다. 한글 뷰어만 있으면 안 됩니다.
- **암호 문서는 변환하지 않습니다.** 한글 자동화로 암호를 넘기는 공식 방법이 없어, 한글에서 직접 열어 저장해야 합니다.
- 배포용(저장 금지) 문서도 변환하지 않습니다.
- 배포판에는 한컴 보안 모듈(`FilePathCheckerModule.dll`)을 넣지 않았습니다. 모듈이 없는 PC에서는 한글이 파일마다 접근 허용을 물을 수 있는데, 도구가 자동으로 '예'로 답하고 계속 변환합니다. 그래도 확인 창이 남는 파일은 '확인 필요'로 모아 둡니다. 모듈을 직접 넣는 방법은 [resources/README.md](resources/README.md)를 보세요.
- 그림 위치·표 모양 같은 레이아웃은 자동 비교하지 않습니다(한글이 직접 저장하므로 보통 같습니다).

## 사용법

### 창 화면 (GUI)

```bash
pip install -r requirements.txt
python gui.py
```

1. [폴더 추가]로 변환할 폴더 선택 (하위 폴더 포함). [내 PC 전체]는 Windows·Program Files 등을 자동 제외
2. 원본 처리 방식 선택: 보관 폴더로 이동(권장) 또는 그대로 두기
3. [파일 찾기] → 목록과 사전 진단 결과 확인 → [변환 시작]
4. 끝나면 [결과 기록 열기]로 CSV 확인

### 명령줄

```bash
python main.py scan --root "D:\자료" --list list.txt
python main.py run  --list list.txt --log log.csv --archive "D:\HWP_원본보관"
python main.py run  --list list.txt --log log.csv --limit 10   # 먼저 10개만 시험
```

## 배포판 만들기

```bash
python build/portable_build.py   # → dist/HwpxConverter/
```

Python 3.14(공식 설치본)과 `pywin32`·`olefile`이 설치된 환경에서 실행합니다. 한컴 보안 모듈 등 선택 파일은 [resources/README.md](resources/README.md)를 보세요.

## 테스트

```bash
python -m pytest tests/test_logic.py tests/test_precheck.py   # 한글 없이 도는 단위 테스트
python tests/integration_hwp.py <작업 폴더> <견본 폴더>          # 한글이 필요한 통합 테스트
```

## 구조

```
gui.py                 창 화면
main.py                명령줄
hwp2hwpx/
  scanner.py           HWP 파일 찾기 (시스템 폴더 제외)
  precheck.py          사전 진단 (FileHeader 읽기)
  convert.py           파일 1개 변환 + 검증 + 보관
  runner.py            일괄 처리, 질문 창·시간 초과 감시, 결과 기록
  hwp_com.py           한글 COM 래퍼 (이름 조회 실패 대비 DISPID 직접 호출)
  dialogs.py           한글 질문 창 감지
  security.py          한글 보안 모듈 등록 (HKCU, 관리자 권한 불필요)
  typelib.py           한글 형식 라이브러리 등록 복구
  diagnose.py          오류 시 진단 기록 (문서 내용은 기록하지 않음)
```

## 라이선스

[MIT](LICENSE)

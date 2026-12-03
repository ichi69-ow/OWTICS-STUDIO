# OWTICS-STUDIO 작업 맥락

사용자가 예전 대화 이름으로 작업을 부르면 [README.md](README.md)의 표에서 해당 폴더를 찾아 시작한다. 이전 결정과 남은 확인 항목은 [docs/work-history.md](docs/work-history.md)에 있다. 새 결정이나 검증 결과가 다음 작업에 영향을 주면 해당 항목을 갱신한다.

README 표에 없는 대화는 작업 기록의 ‘이전 대화 11개’와 ‘추가로 연결한 대화’에서 찾는다. 두 도구에 걸친 요청은 같은 문서의 ‘제작 흐름과 연동 지점’에서 입력·출력과 검증 상태를 먼저 확인한다.

현재 공통 결정과 프로그램별 경계는 [docs/studio-context.md](docs/studio-context.md)를 먼저 확인한다. 공통 규칙·기록은 공유하되 자막·화면 디자인은 프로그램별로 유지한다. 게임 개발·게임 복구 자료는 제작 작업의 기본 맥락에서 제외한다.

[docs/harness-research.md](docs/harness-research.md)는 공식 가이드와 소스를 대조한 연구안이다. 제안된 어댑터·스킬·훅·공용 상태를 구현된 기능으로 가정하지 않는다.

구현된 공통 작업실은 `apps/studio-hub/`다. 자료·교정 사전·검증 기록은 Git에서 제외한 `local/studio/`에 저장한다. 기존 앱 DB는 읽기 전용으로 조회한다. `shared/studio_shared.py`의 확인된 고유명사만 새 받아쓰기에 공유하며, 수동 자막·앱별 디자인은 일괄 변경하지 않는다.

공통 작업실 변경 시 `python -m unittest discover -s apps/studio-hub -p test_hub.py`, `node tools/studio-ui-check.cjs`로 검증한다. 시간·사용 이력 연결을 바꾸면 `python tools/studio_smoke.py`로 실제 MP4의 프레임 매핑도 확인한다. `python tools/studio_check.py`는 구문·집계 예제 검사이며 실제 앱 출력 성공을 대신하지 않는다. 소스 변경·설치본 반영·프로세스 재시작·실제 출력 확인을 별도 기록한다.

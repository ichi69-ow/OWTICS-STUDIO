# OWTICS-STUDIO

방송과 영상 편집 일을 한곳에서 이어가기 위한 Git 저장소다. 새 대화를 열 때 이 폴더를 프로젝트로 선택하면 아래의 소스와 작업 기록을 함께 볼 수 있다.

## 하던 일 찾기

| 사이드바에서 쓰던 대화 이름 | 이 저장소에서 열 곳 | 어디서 이어갈지 |
| --- | --- | --- |
| OBS 방송제작 프로그램 | [쇼츠 편집실](apps/short-studio/) · [프리미어 패널](apps/premiere-panel/) · [OBS 상태 트래커](apps/obs-tracker/) | 편집실 설치본은 v0.13.0이다. 프리미어에서 검수한 클립을 출력해 비공개 업로드 대기열로 보내는 흐름을 실제 시퀀스로 확인할 차례다. |
| 영상 사용량 확인 | [소스함 설계 가이드](projects/media-library/소스함_MAM_설계가이드.pdf) · [집계 예제](projects/media-library/usage_examples.py) | 설계 단계. 같은 효과음을 한 영상에 세 번 쓴 경우처럼 ‘사용한 영상 수’와 ‘배치 횟수’를 따로 센다. 실제 프리미어 타임라인 한 건으로 대조하는 게 다음 작업이다. |
| 영상편집 파일 구성 준비 | [미드시즌 편집기](apps/midseason-editor/) | 개인 영상 편집용이다. 레퍼런스는 `D:\편집 어시 레퍼런스\미드시즌.prproj`이며, 분석한 컷·스타일 자료는 `reference/`에 있다. |
| 대회영상 편집 개선 | [OW AutoCut](apps/ow-autocut/) | 녹화한 컷을 시간순으로 이어 붙이고 내 목소리에 자막을 단다. 현재 앱에서 불러오는 클립 연결 모듈과 진행률 화면을 함께 보관했다. |
| 썸네일 강조 작업 | [보정 PNG](assets/thumbnails/) · [HUD 화살표](assets/hud/) | 가운데 영웅과 폭발을 강조한 결과물 및 짧은·중간·긴 투명 화살표를 다시 쓸 수 있다. |
| 썸네일 색감 화질개선 | [당시 첨부한 1번.jpg](https://chatgpt.com/library?file_id=libfile_fde3_f-502a3eea12b88191b134d5bbc71f6ecd_a6ef49d5ae4081918d917a4a097ccd25&account_id=personal) | 북극곰과 사람이 또렷하게 보이도록 요청한 작업이다. 이 대화에 대응하는 보정 완료본은 확인이 필요하다. |

‘OBS 방송제작 프로그램’에서 진행했던 [커뮤니티 숏츠 생성기](apps/dc-shorts-studio/)도 보관했다. 게시글·댓글 자료로 세로 영상을 만드는 별도의 도구이며 확인한 소스 버전은 1.4.0이다.

이전 게임·데이터 대화의 결과물은 [선수 키우기와 카드 게임 HTML](projects/game-prototypes/workspace/) 및 [오버워치 메타 분석 HTML·소스](projects/overwatch-analysis/workspace/)에서도 찾을 수 있다. 생성 스크립트는 원래 상대 경로를 사용하므로 분석 프로젝트 폴더를 기준으로 실행한다.

[OWL 분석 데이터와 스크립트](projects/owl-data/), [영상 설명 카드와 타이틀 모션](assets/video-explainers/), [Riftwatch 소스](projects/game-prototypes/riftwatch/)와 [배포본·디자인 시안](projects/game-prototypes/wrap-up/)도 보관한다.

## 다음 대화에서

Codex에서 **OWTICS-STUDIO** 폴더를 열고 작업을 지목하면 된다. 예를 들어 “영상 사용량 확인 이어서. 효과음 하나를 쓴 프리미어 프로젝트로 집계를 검산하자”라고 하면 위 표에서 설계 가이드와 계산 예제를 바로 찾을 수 있다. 작업이 끝나면 바뀐 코드와 다음 확인 항목을 같은 커밋에 남긴다.

기존 대화의 결정과 확인 범위는 [작업 기록](docs/work-history.md)에서 볼 수 있다. 영상 원본, 사용자 설정, 계정 연결 정보, 처리 중인 작업은 각 프로그램이 쓰던 PC에 있다. 이 저장소는 개발용이며 첫 커밋에 프로그램 설치나 계정 연결 작업은 포함되지 않는다.

이전 정리에서 지목한 **대화 11개**와 추가 관련 대화는 [대화별 작업 인덱스](docs/work-history.md#이전-대화-11개)에서 찾을 수 있다. 작업 사이에 어떤 파일과 결정이 이어지는지는 [제작 흐름](docs/work-history.md#제작-흐름과-연동-지점)에 정리했다.

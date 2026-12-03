# 이전 게임 작업 복구 지점

2026-12-04 원본 네 곳의 파일 35,550개를 내용 기준으로 검사했다. 게임 전체를 중복 복사하는 대신 GitHub에 있는 기준 커밋과 현재 변경 ZIP을 함께 사용한다. ZIP은 기준 커밋 이후 달라졌거나 Git에 없던 파일을 원래 상대 경로로 보존한다. 기존 스튜디오 파일과 일치하는 내용은 `docs/recovery-audit/inventory.json`의 existing 경로에서 찾는다.

| 원본 | 기준 커밋 | 확인한 기존 GitHub 브랜치 | 변경 ZIP |
| --- | --- | --- | --- |
| leaderboard-03ec33 | 7fdec49c21f8eed6e531cca82ee0cfd5ad2e93a5 | claude/ability-b-impl-f99c70 | leaderboard-03ec33.zip |
| fable-design-cb2b2d | 41a4f031acce281e5c73fcabaaee457393f48aee | 위 브랜치의 조상 커밋 | fable-design-cb2b2d.zip |
| game-dev-chat-c085e3 | 2ce7e84103613986c2cea2d140ec60ba3d3d81e9 | claude/game-dev-chat-c085e3 | game-dev-chat-c085e3.zip |
| game-phase-3-wrap-up-a5e614 | 63b6ecd17b436044ebc2f4c490af2e3c385fa970 | claude/artloop-r3-1201의 조상 커밋 | game-phase-3-wrap-up-a5e614.zip |

복구할 때 기존 owtics-da GitHub 저장소를 별도 새 폴더에 복제하고 해당 기준 커밋을 체크아웃한다. 변경 ZIP을 덮어쓰고 existing 항목은 스튜디오에서 원래 경로에 복사한다. 기준 커밋에서 삭제된 항목은 `changes.json`의 deleted_from_baseline과 대조한다. ZIP만으로 전체 게임이 복원되는 것은 아니다.

모든 ZIP의 CRC와 각 파일의 SHA-256을 원본과 대조했다. `archives.json`은 ZIP 해시와 보존 개수를 기록한다. `.git`, `.claude`, 계정 관련 폴더, 가상 환경과 의존성 캐시는 이관 대상에서 제외했으므로 원본 폴더 전체를 삭제해도 된다는 뜻은 아니다. 실행 검증은 기존 작업 기록의 범위를 따른다.

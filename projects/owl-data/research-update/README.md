# OWL(오버워치 리그) 데이터 — 학습 노트

> ⚠️ **OWL ≠ OWCS.** 여기 데이터는 **오버워치 리그(2018~2023, 폐지)**다.
> 현재 owtics가 다루는 **OWCS(2024~)**와는 팀·선수·메타가 전부 다르다. 역사/레거시 참고용.

출처: Kaggle `sherrytp/overwatch-league-stats-lab` (OWL Stats Lab 공식 데이터 미러) + GitHub 선수 DB.

## 📦 파일
| 파일 | 내용 | 규모 |
|------|------|------|
| `statslab/match_map_stats.csv` | 맵 단위 경기 결과 | **9,696행 × 25열** |
| `statslab/phs_2021_1.csv` | 플레이어-영웅 스탯(2021 전반) | **285,068행 × 10열** |
| `players_clean.csv` | OWL 선수 DB | 165명 × 10열 |
| `statslab_summary.json` | 아래 요약의 기계판 | — |

---

## ① match_map_stats.csv — 맵 단위 경기 결과
**943경기 · 9,696맵 · 20팀 · 2018시즌~** (round_start_time 기준 2018-01-11 시작)

**데이터 사전(25열)**
- 시간: `round_start_time`, `round_end_time`
- 식별: `stage`(OWL Stage 1~4 + Title Matches, 19종), `match_id`, `game_number`, `map_round`
- 승패: `match_winner`, `map_winner`, `map_loser`, `winning/losing_team_final_map_score`
- 맵: `map_name`(21종), `control_round_name`
- 공수: `attacker`, `defender`, `team_one_name`, `team_two_name`
- 세부: `attacker/defender_payload_distance`, `_time_banked`, `_control_perecent`(원문 오타), `_round_end_score`

**학습 하이라이트**
- 최다 사용 맵: 볼스카야 796 · 왕의 길 662 · 아누비스 신전 661 · 리장 타워 637 · 일리오스 614 (2-2-2 이전 어썰트/하이브리드 중심)
- 매치 승리 최다(맵행 기준): **San Francisco Shock** · New York Excelsior · Philadelphia Fusion · LA Gladiators · LA Valiant → OWL 최강은 SF Shock

## ② phs_2021_1.csv — 플레이어-영웅 스탯
**2021-04-16 ~ 05-23 (1개 토너먼트, OWL 2021 초반) · 선수 154 · 팀 20 · 영웅 33 · 지표 355종**

**구조(10열, 롱포맷)**: `start_time, esports_match_id, tournament_title, map_type, map_name, player_name, team_name, stat_name, hero_name, stat_amount`
→ 한 행 = (선수, 영웅, 지표) 하나의 값. `stat_name`으로 피벗해서 쓴다.

**주요 지표(stat_name)**: Time Played/Alive, All Damage Done, Hero Damage Done, Barrier Damage Done, Eliminations, Deaths, Objective Time, Ultimates Earned/Used, Time Building/Holding Ultimate … (총 355종)

**학습 하이라이트 — 2021 영웅 사용시간 점유율 TOP**
D.Va 8.7% · Ana 7.7% · Winston 7.1% · Brigitte 7.0% · Tracer 6.3% · Baptiste 5.9% · McCree 5.9% · Lúcio 5.5% · Echo 5.2% · Reinhardt 4.6%
→ 더블실드/디아이브 메타(디바-윈스턴-트레이서-브리기테-아나)의 흔적.

---

## ③ 추가 Tableau viz 3종 조사 결과 (2026-11)
사용자가 준 OWL Stats Lab viz 3개를 조사한 결과. **셋 다 Tableau 데이터 export가 소유자에 의해 차단**됨(`allow_export_data:false` 등, TeamfightWinRates viz에서 직접 재확인) → 브라우저 추출 불가.

| viz | 대응 데이터 | 상태 |
|-----|------------|------|
| `StatsLab-TeamMatchStats/MatchStats` | 팀 단위 경기/맵 결과 = **`match_map_stats.csv`** | ✅ **이미 확보**(위 ①). 추가 불필요 |
| `StatsLab-KeyStatistics/MatchReport` | 선수/영웅 핵심 지표 = **phs 계열** | 🟡 **부분**: `phs_2021_1`만 확보. 전체 페이즈(phs_2018_1…2022)는 **공식 사이트(폐지)에만** 존재, 무료 미러 없음 |
| `StatsLab-TeamfightStatistics/TeamfightWinRates` | 교전(teamfight) 단위 통계 | ❌ **미확보**: Tableau export 차단 + **어떤 무료 미러에도 없음**(Kaggle sherrytp 미러엔 teamfight 테이블 없음). 공식 OWL 사이트 폐지로 원본 소스 소멸 |

**Teamfight 카테고리에 원래 있던 지표(참고, 데이터는 못 받음)**: Teamfight Win Rates, Win Rate Comparisons, Teamfight Stat Rates, Team First Death/Elimination Rates, Hero First Death/Elimination Rates, Clutch Final Blows.

**결론**: 3종 중 새로 받을 수 있는 데이터는 **없음**. match_map_stats는 보유, phs는 2021 일부만 존재(미러 한계), teamfight는 세상에 공개 미러가 없음. Kaggle 토큰을 받아도 sherrytp 미러의 동일 2파일뿐이라 추가 수확 없음.

---

## ⚠️ 한계 & 주의
- **phs는 2021 전반(1개 토너먼트)만** 미러에 포함. 매치 결과(match_map_stats)는 2018~2021대 폭넓게 있으나 플레이어-영웅 세부는 2021 일부만. 전체 페이즈 phs와 teamfight 데이터는 공개 미러가 없음.
- `attacker_control_perecent` 등 원본 컬럼명 오타 그대로 유지됨.
- 다시 받기: `workspace/owl_data/kaggle_dl.py` (Kaggle API, 토큰 필요 — `~/.kaggle/token.txt`에서 읽음).

## 출처
- Kaggle: https://www.kaggle.com/datasets/sherrytp/overwatch-league-stats-lab
- 선수 DB: https://github.com/qiushiyan/overwatcher

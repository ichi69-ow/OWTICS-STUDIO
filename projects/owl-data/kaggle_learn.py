# -*- coding: utf-8 -*-
import csv, collections, sys, pathlib, json
sys.stdout.reconfigure(encoding='utf-8')
D = pathlib.Path(__file__).resolve().parent / "statslab"
csv.field_size_limit(10**7)

# ---- match_map_stats ----
mm = list(csv.DictReader(open(D/"match_map_stats.csv", encoding="utf-8", errors="replace")))
stages = collections.Counter(r["stage"] for r in mm)
maps   = collections.Counter(r["map_name"] for r in mm)
teams  = set()
for r in mm: teams.add(r["team_one_name"]); teams.add(r["team_two_name"])
wins   = collections.Counter(r["match_winner"] for r in mm)
times  = [r["round_start_time"] for r in mm if r["round_start_time"]]
n_match = len(set(r["match_id"] for r in mm))
print("### match_map_stats")
print("맵 행:", len(mm), "| 고유 경기:", n_match, "| 팀:", len(teams))
print("기간:", min(times)[:10], "~", max(times)[:10])
print("스테이지(시즌) 수:", len(stages))
print("스테이지 예:", list(stages)[:8])
print("고유 맵:", len(maps), "| TOP5:", maps.most_common(5))
print("매치 승리 최다 팀 TOP5:", wins.most_common(5))

# ---- phs_2021_1 ----
hero_time = collections.Counter()
stat_names = collections.Counter()
heroes = set(); players=set(); phteams=set(); tours=set(); ptimes=[]
with open(D/"phs_2021_1.csv", encoding="utf-8", errors="replace") as fp:
    rd = csv.DictReader(fp)
    first = rd.fieldnames[0]  # has BOM
    for r in rd:
        sn = r["stat_name"]; stat_names[sn]+=1
        hn = r["hero_name"]; heroes.add(hn); players.add(r["player_name"])
        phteams_add = r["team_name"]; phteams.add(phteams_add); tours.add(r["tournament_title"])
        if r[first]: ptimes.append(r[first])
        if sn.strip().lower()=="time played" and hn and hn.lower()!="all heroes":
            try: hero_time[hn]+=float(r["stat_amount"])
            except: pass
print("\n### phs_2021_1 (플레이어-영웅 스탯)")
print("행:", 285068, "| 선수:", len(players), "| 팀:", len(phteams), "| 영웅:", len(heroes), "| 토너먼트:", len(tours))
if ptimes: print("기간:", min(ptimes)[:10], "~", max(ptimes)[:10])
print("지표(stat_name) 종류:", len(stat_names))
print("지표 TOP15:", [s for s,_ in stat_names.most_common(15)])
tp = hero_time.most_common(12)
tot = sum(hero_time.values()) or 1
print("영웅 사용시간 TOP12 (Time Played 합, 점유율):")
for h,v in tp: print(f"   {h:16s} {v/tot*100:5.1f}%")

# save a compact learned-summary json
summary = {
 "match_map_stats": {"rows":len(mm),"matches":n_match,"teams":len(teams),
    "period":[min(times)[:10],max(times)[:10]],"stages":len(stages),
    "maps":len(maps),"top_maps":maps.most_common(8),"top_winners":wins.most_common(8)},
 "phs_2021_1": {"rows":285068,"players":len(players),"teams":len(phteams),"heroes":len(heroes),
    "tournaments":len(tours),"stat_names":list(stat_names),
    "top_hero_playtime_pct":[(h,round(v/tot*100,1)) for h,v in tp]},
}
json.dump(summary, open(D.parent/"statslab_summary.json","w",encoding="utf-8"), ensure_ascii=False, indent=2)
print("\nstatslab_summary.json 저장")

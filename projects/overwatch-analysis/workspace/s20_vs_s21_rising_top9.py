import os
import sys
sys.stdout.reconfigure(encoding='utf-8')

import deltalake
import duckdb
import pandas as pd
import base64
import json
from pathlib import Path

# === 필수 설정 ===
storage_options = {
    'AWS_REGION': 'ap-northeast-1',
    'AWS_ACCESS_KEY_ID': os.environ['AWS_ACCESS_KEY_ID'],
    'AWS_SECRET_ACCESS_KEY': os.environ['AWS_SECRET_ACCESS_KEY'],
    'AWS_SESSION_TOKEN': os.environ['AWS_SESSION_TOKEN'],
    'AWS_REQUEST_PAYER': 'true',
}

dt = deltalake.DeltaTable(
    's3://owtics-private/hero-rates-global/transformed',
    storage_options=storage_options,
)
conn = duckdb.connect(':memory:')
conn.register('hero_rates_global', dt.to_pyarrow_table())

# === 시즌 시작일 & game_mode ===
S19_START = '2025-10-09'  # S20 약 9주 전 (추정)
S19_MODE = '1'
S20_START = '2025-12-11'
S20_MODE = '1'
S21_START = '2026-02-11'
S21_MODE = '2'
SKIP_DAYS = 5  # 시즌 초반 스파이크 제외 일수

# tier='All' 존재 여부 체크
tier_all_check = conn.execute(f"""
    SELECT COUNT(*) FROM hero_rates_global
    WHERE game_mode = '{S21_MODE}' AND region = 'Asia' AND input = 'PC'
      AND map = 'all-maps' AND tier = 'All'
      AND crawled_at::DATE >= '{S21_START}'
      AND pick_rate IS NOT NULL
""").fetchone()[0]

USE_TIER_ALL = tier_all_check > 0
tier_filter = "tier = 'All'" if USE_TIER_ALL else "tier NOT IN ('All')"
print(f"tier='All' 사용: {USE_TIER_ALL}")

# === S21 경과 일수 계산 → 같은 기간으로 S20 비교 ===
s21_latest = conn.execute(f"""
    SELECT MAX(crawled_at::DATE) FROM hero_rates_global
    WHERE game_mode = '{S21_MODE}' AND region = 'Asia' AND input = 'PC'
      AND map = 'all-maps' AND {tier_filter}
      AND crawled_at::DATE >= '{S21_START}' AND pick_rate IS NOT NULL
""").fetchone()[0]

from datetime import datetime
s21_start_dt = datetime.strptime(S21_START, '%Y-%m-%d').date()
s20_start_dt = datetime.strptime(S20_START, '%Y-%m-%d').date()
s19_start_dt = datetime.strptime(S19_START, '%Y-%m-%d').date()
elapsed_days = (s21_latest - s21_start_dt).days  # S21 경과 일수

s20_end_dt = s20_start_dt + pd.Timedelta(days=elapsed_days)
s19_end_dt = s19_start_dt + pd.Timedelta(days=elapsed_days)

# 초반 스파이크 제외 시작일 (평균 계산용)
s19_skip_dt = s19_start_dt + pd.Timedelta(days=SKIP_DAYS)
s20_skip_dt = s20_start_dt + pd.Timedelta(days=SKIP_DAYS)
s21_skip_dt = s21_start_dt + pd.Timedelta(days=SKIP_DAYS)

actual_days = elapsed_days - SKIP_DAYS  # 실제 비교 일수

print(f"S21 기간: {S21_START} ~ {s21_latest} ({elapsed_days}일 경과)")
print(f"  → 초반 {SKIP_DAYS}일 제외: {s21_skip_dt} ~ {s21_latest} ({actual_days}일 비교)")
print(f"S20 동일 기간: {S20_START} ~ {s20_end_dt.strftime('%Y-%m-%d')} ({elapsed_days}일)")
print(f"  → 초반 {SKIP_DAYS}일 제외: {s20_skip_dt} ~ {s20_end_dt.strftime('%Y-%m-%d')} ({actual_days}일 비교)")
print(f"S19 동일 기간: {S19_START} ~ {s19_end_dt.strftime('%Y-%m-%d')} ({elapsed_days}일)")
print(f"  → 초반 {SKIP_DAYS}일 제외: {s19_skip_dt} ~ {s19_end_dt.strftime('%Y-%m-%d')} ({actual_days}일 비교)")

# === 기간 전체 평균으로 메타지수 비교 (초반 SKIP_DAYS일 제외) ===
# S20: Day 6 ~ Day N 평균 (초반 스파이크 제외)
# S21: Day 6 ~ Day N 평균 (초반 스파이크 제외)
change_query = f"""
WITH s20_avg AS (
    SELECT
        hero_name, hero_role,
        AVG(pick_rate) as pick_rate,
        AVG(win_rate) as win_rate,
        AVG(pick_rate) * 0.7 + AVG(win_rate) * 0.3 as meta_index
    FROM hero_rates_global
    WHERE region = 'Asia' AND input = 'PC' AND game_mode = '{S20_MODE}'
      AND map = 'all-maps' AND {tier_filter}
      AND pick_rate IS NOT NULL AND win_rate IS NOT NULL
      AND crawled_at::DATE >= '{s20_skip_dt.strftime('%Y-%m-%d')}'
      AND crawled_at::DATE <= '{s20_end_dt.strftime('%Y-%m-%d')}'
    GROUP BY hero_name, hero_role
),
s21_avg AS (
    SELECT
        hero_name, hero_role,
        AVG(pick_rate) as pick_rate,
        AVG(win_rate) as win_rate,
        AVG(pick_rate) * 0.7 + AVG(win_rate) * 0.3 as meta_index
    FROM hero_rates_global
    WHERE region = 'Asia' AND input = 'PC' AND game_mode = '{S21_MODE}'
      AND map = 'all-maps' AND {tier_filter}
      AND pick_rate IS NOT NULL AND win_rate IS NOT NULL
      AND crawled_at::DATE >= '{s21_skip_dt.strftime('%Y-%m-%d')}'
      AND crawled_at::DATE <= '{s21_latest}'
    GROUP BY hero_name, hero_role
)
SELECT
    s21.hero_name, s21.hero_role,
    ROUND(s20.meta_index, 2) as old_meta,
    ROUND(s21.meta_index, 2) as new_meta,
    ROUND(s21.meta_index - s20.meta_index, 2) as meta_change,
    ROUND(s20.pick_rate, 2) as old_pick,
    ROUND(s21.pick_rate, 2) as new_pick,
    ROUND(s21.pick_rate - s20.pick_rate, 2) as pick_change,
    ROUND(s20.win_rate, 2) as old_win,
    ROUND(s21.win_rate, 2) as new_win,
    ROUND(s21.win_rate - s20.win_rate, 2) as win_change
FROM s21_avg s21
JOIN s20_avg s20 ON s21.hero_name = s20.hero_name
ORDER BY meta_change DESC
"""

df = conn.execute(change_query).fetchdf()
print(f"\n비교 가능 영웅: {len(df)}명")

avg_meta_change = df['meta_change'].mean()
avg_pick_change = df['pick_change'].mean()
avg_win_change = df['win_change'].mean()
print(f"전체 평균 메타 변화: {avg_meta_change:.2f}")

# === 역할군별 TOP 5 ===
top_tanks = df[df['hero_role'] == 'TANK'].nlargest(5, 'meta_change')
top_damage = df[df['hero_role'] == 'DAMAGE'].nlargest(5, 'meta_change')
top_support = df[df['hero_role'] == 'SUPPORT'].nlargest(5, 'meta_change')
top15 = pd.concat([top_tanks, top_damage, top_support]).sort_values('meta_change', ascending=False)

print(f"\nTOP 15:")
for _, row in top15.iterrows():
    print(f"  {row['hero_name']:15s} ({row['hero_role']:8s}) {row['meta_change']:+.2f}")

# === 일별 데이터 (툴팁 그래프: S19 vs S20 vs S21 동일 Day축) ===
# S19 일별 (Day 1 ~ Day N) - 그래프 참고용
s19_daily_query = f"""
SELECT
    hero_name, hero_role,
    crawled_at::DATE as date,
    (crawled_at::DATE - '{S19_START}'::DATE) + 1 as day_num,
    AVG(pick_rate) as pick_rate,
    AVG(win_rate) as win_rate,
    AVG(pick_rate) * 0.7 + AVG(win_rate) * 0.3 as meta_index
FROM hero_rates_global
WHERE region = 'Asia' AND input = 'PC' AND game_mode = '{S19_MODE}'
  AND map = 'all-maps' AND {tier_filter}
  AND pick_rate IS NOT NULL AND win_rate IS NOT NULL
  AND crawled_at::DATE >= '{S19_START}'
  AND crawled_at::DATE <= '{s19_end_dt.strftime('%Y-%m-%d')}'
GROUP BY hero_name, hero_role, crawled_at::DATE
ORDER BY hero_name, date
"""
s19_daily = conn.execute(s19_daily_query).fetchdf()
print(f"S19 일별 데이터: {len(s19_daily)}행")

# S20 일별 (Day 1 ~ Day N)
s20_daily_query = f"""
SELECT
    hero_name, hero_role,
    crawled_at::DATE as date,
    (crawled_at::DATE - '{S20_START}'::DATE) + 1 as day_num,
    AVG(pick_rate) as pick_rate,
    AVG(win_rate) as win_rate,
    AVG(pick_rate) * 0.7 + AVG(win_rate) * 0.3 as meta_index
FROM hero_rates_global
WHERE region = 'Asia' AND input = 'PC' AND game_mode = '{S20_MODE}'
  AND map = 'all-maps' AND {tier_filter}
  AND pick_rate IS NOT NULL AND win_rate IS NOT NULL
  AND crawled_at::DATE >= '{S20_START}'
  AND crawled_at::DATE <= '{s20_end_dt.strftime('%Y-%m-%d')}'
GROUP BY hero_name, hero_role, crawled_at::DATE
ORDER BY hero_name, date
"""
s20_daily = conn.execute(s20_daily_query).fetchdf()

# S21 일별 (Day 1 ~ Day N)
s21_daily_query = f"""
SELECT
    hero_name, hero_role,
    crawled_at::DATE as date,
    (crawled_at::DATE - '{S21_START}'::DATE) + 1 as day_num,
    AVG(pick_rate) as pick_rate,
    AVG(win_rate) as win_rate,
    AVG(pick_rate) * 0.7 + AVG(win_rate) * 0.3 as meta_index
FROM hero_rates_global
WHERE region = 'Asia' AND input = 'PC' AND game_mode = '{S21_MODE}'
  AND map = 'all-maps' AND {tier_filter}
  AND pick_rate IS NOT NULL AND win_rate IS NOT NULL
  AND crawled_at::DATE >= '{S21_START}'
  AND crawled_at::DATE <= '{s21_latest}'
GROUP BY hero_name, hero_role, crawled_at::DATE
ORDER BY hero_name, date
"""
s21_daily = conn.execute(s21_daily_query).fetchdf()

# === 영웅 이름 매핑 ===
hero_name_kr = {
    'Ana': '아나', 'Kiriko': '키리코', 'Cassidy': '캐서디', 'Ashe': '애쉬',
    'Sigma': '시그마', 'Wuyang': '우양', 'Genji': '겐지', 'Soldier: 76': '솔저',
    'Illari': '일리아리', 'Zenyatta': '젠야타', 'Sojourn': '소전', 'Moira': '모이라',
    'Bastion': '바스티온', 'Reaper': '리퍼', 'Winston': '윈스턴', 'Zarya': '자리야',
    'Hanzo': '한조', 'Mercy': '메르시', 'Juno': '주노', 'Orisa': '오리사',
    'Baptiste': '바티스트', 'Reinhardt': '라인하르트', 'D.Va': '디바', 'Doomfist': '둠피스트',
    'Mei': '메이', 'Symmetra': '시메트라', 'Tracer': '트레이서', 'Pharah': '파라',
    'Venture': '벤처', 'Vendetta': '벤데타', 'Echo': '에코', 'Freja': '프레야',
    'Junkrat': '정크랫', 'Lúcio': '루시우', 'Ramattra': '라마트라', 'Junker Queen': '정커퀸',
    'Widowmaker': '위도우메이커', 'Sombra': '솜브라', 'Wrecking Ball': '레킹볼',
    'Brigitte': '브리기테', 'Torbjörn': '토르비욘', 'Hazard': '해저드',
    'Roadhog': '로드호그', 'Lifeweaver': '라이프위버', 'Mauga': '마우가',
    'Emre': '엠레', 'Anran': '안란', 'Mizuki': '미즈키',
    'Jetpack Cat': '제트팩 캣', 'Domina': '도미나',
}

hero_icon_files = {
    'Ana': '아나.png', 'Kiriko': '키리코.png', 'Cassidy': '캐서디.png', 'Ashe': '애쉬.png',
    'Sigma': '시그마.png', 'Wuyang': '우양.webp', 'Genji': '겐지.png', 'Soldier: 76': '솔저.png',
    'Illari': '일리아리.png', 'Zenyatta': '젠야타.png', 'Sojourn': '소전.png', 'Moira': '모이라.png',
    'Bastion': '바스티온.png', 'Reaper': '리퍼.png', 'Winston': '윈스턴.png', 'Zarya': '자리야.png',
    'Hanzo': '한조.png', 'Mercy': '메르시.png', 'Juno': '주노.png', 'Orisa': '오리사.png',
    'Baptiste': '바티스트.png', 'Reinhardt': '라인하르트.png', 'D.Va': '디바.png', 'Doomfist': '둠피스트.png',
    'Mei': '메이.png', 'Symmetra': '시메트라.png', 'Tracer': '트레이서.png', 'Pharah': '파라.png',
    'Venture': '벤처.png', 'Vendetta': '벤데타.webp', 'Echo': '에코.png', 'Freja': '프레야.webp',
    'Junkrat': '정크랫.png', 'Lúcio': '루시우.png', 'Ramattra': '라마트라.png', 'Junker Queen': '정커퀸.png',
    'Widowmaker': '위도우메이커.png', 'Sombra': '솜브라.png', 'Wrecking Ball': '레킹볼.webp',
    'Brigitte': '브리기테.png', 'Torbjörn': '토르비욘.png', 'Hazard': '해저드.webp',
    'Roadhog': '로드호그.png', 'Lifeweaver': '라이프위버.webp', 'Mauga': '마우가.png',
    'Emre': '엠레.png', 'Anran': '안란.png', 'Mizuki': '미즈키.png',
    'Jetpack Cat': '제트팩 캣.png', 'Domina': '도미나.png',
}

hero_colors = {
    'Ana': '#6E84A3', 'Kiriko': '#D64B4B', 'Wuyang': '#C4A35A', 'Illari': '#F5A623',
    'Zenyatta': '#F9D74A', 'Moira': '#8E44AD', 'Mercy': '#F8E165', 'Juno': '#5BC0EB',
    'Baptiste': '#3AAFA9', 'Lúcio': '#7ED321', 'Brigitte': '#B87333', 'Lifeweaver': '#FF69B4',
    'Sigma': '#7B8D8E', 'Winston': '#5D6E7E', 'Zarya': '#E91E8C', 'Orisa': '#2ECC71',
    'Reinhardt': '#7F8C8D', 'D.Va': '#FF6B9D', 'Doomfist': '#8B4513', 'Ramattra': '#6B5B95',
    'Junker Queen': '#DAA520', 'Wrecking Ball': '#E67E22', 'Hazard': '#27AE60',
    'Roadhog': '#A0522D', 'Mauga': '#C0392B', 'Cassidy': '#8B0000', 'Ashe': '#2C3E50',
    'Genji': '#00FF00', 'Soldier: 76': '#3498DB', 'Sojourn': '#1ABC9C', 'Bastion': '#95A5A6',
    'Reaper': '#1C1C1C', 'Hanzo': '#BDC3C7', 'Mei': '#5DADE2', 'Symmetra': '#00CED1',
    'Tracer': '#FF9500', 'Pharah': '#2980B9', 'Venture': '#E74C3C', 'Vendetta': '#9B59B6',
    'Echo': '#87CEEB', 'Freja': '#4A90A4', 'Junkrat': '#F39C12', 'Widowmaker': '#8E44AD',
    'Sombra': '#9B59B6', 'Torbjörn': '#D35400',
}

def load_icon_base64(hero_en):
    icon_file = hero_icon_files.get(hero_en)
    if not icon_file:
        return ''
    icon_path = Path(f'docs/hero/{icon_file}')
    if not icon_path.exists():
        return ''
    with open(icon_path, 'rb') as f:
        data = f.read()
    ext = icon_path.suffix.lower()
    mime = 'image/webp' if ext == '.webp' else 'image/png'
    return f'data:{mime};base64,{base64.b64encode(data).decode()}'

def get_daily_triple(hero_en):
    """S19/S20/S21 일별 데이터를 Day 번호로 정렬하여 반환"""
    max_day = elapsed_days + 1

    def fill_arr(daily_df, hero_en):
        h = daily_df[daily_df['hero_name'] == hero_en].sort_values('day_num')
        arr = [None] * max_day
        for _, r in h.iterrows():
            d = int(r['day_num'])
            if 1 <= d <= max_day:
                arr[d-1] = round(float(r['meta_index']), 2)
        return arr

    return {
        'days': list(range(1, max_day + 1)),
        's19': fill_arr(s19_daily, hero_en),
        's20': fill_arr(s20_daily, hero_en),
        's21': fill_arr(s21_daily, hero_en),
    }

# === 엠레 (신규영웅) S21 전용 데이터 ===
emre_query = f"""
SELECT
    hero_name, hero_role,
    AVG(pick_rate) as pick_rate,
    AVG(win_rate) as win_rate,
    AVG(pick_rate) * 0.7 + AVG(win_rate) * 0.3 as meta_index
FROM hero_rates_global
WHERE region = 'Asia' AND input = 'PC' AND game_mode = '{S21_MODE}'
  AND map = 'all-maps' AND {tier_filter}
  AND hero_name = 'Emre'
  AND pick_rate IS NOT NULL AND win_rate IS NOT NULL
  AND crawled_at::DATE >= '{s21_skip_dt.strftime('%Y-%m-%d')}'
  AND crawled_at::DATE <= '{s21_latest}'
GROUP BY hero_name, hero_role
"""
emre_df = conn.execute(emre_query).fetchdf()
emre_data = None
if len(emre_df) > 0:
    er = emre_df.iloc[0]
    emre_daily = get_daily_triple('Emre')
    emre_data = {
        'rank': 0,
        'name': hero_name_kr.get('Emre', 'Emre'),
        'nameEn': 'Emre',
        'role': str(er['hero_role']),
        'isNewHero': True,
        'oldMeta': 0, 'newMeta': round(float(er['meta_index']), 2),
        'metaChange': 0,
        'oldPick': 0, 'newPick': round(float(er['pick_rate']), 2),
        'pickChange': 0,
        'oldWin': 0, 'newWin': round(float(er['win_rate']), 2),
        'winChange': 0,
        'color': hero_colors.get('Emre', '#888888'),
        'icon': load_icon_base64('Emre'),
        'daily': emre_daily,
    }
    print(f"\n엠레 (S21 기준점): 메타={emre_data['newMeta']:.2f}, 픽률={emre_data['newPick']:.2f}%, 승률={emre_data['newWin']:.2f}%")

# === 데이터 조립 ===
heroes_data = []
for i, row in enumerate(top15.itertuples(), 1):
    hero_en = row.hero_name
    heroes_data.append({
        'rank': i,
        'name': hero_name_kr.get(hero_en, hero_en),
        'nameEn': hero_en,
        'role': row.hero_role,
        'oldMeta': float(row.old_meta),
        'newMeta': float(row.new_meta),
        'metaChange': float(row.meta_change),
        'oldPick': float(row.old_pick),
        'newPick': float(row.new_pick),
        'pickChange': float(row.pick_change),
        'oldWin': float(row.old_win),
        'newWin': float(row.new_win),
        'winChange': float(row.win_change),
        'color': hero_colors.get(hero_en, '#888888'),
        'icon': load_icon_base64(hero_en),
        'daily': get_daily_triple(hero_en),
    })

emre_js = json.dumps(emre_data, ensure_ascii=False) if emre_data else 'null'
heroes_js = json.dumps(heroes_data, ensure_ascii=False)

s20_period = f"{s20_skip_dt.strftime('%Y-%m-%d')} ~ {s20_end_dt.strftime('%Y-%m-%d')}"
s21_period = f"{s21_skip_dt.strftime('%Y-%m-%d')} ~ {s21_latest}"

# === HTML 생성 ===
html = f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>S20 → S21:1 꿀빨 TOP15</title>
    <style>
        * {{ margin:0; padding:0; box-sizing:border-box; }}
        body {{ background:#0a0a0f; font-family:'Malgun Gothic',sans-serif; color:#fff; min-height:100vh; padding:20px; }}
        .container {{ max-width:1000px; margin:0 auto; }}

        .header {{
            background:linear-gradient(135deg,#1a1a2e,#16213e);
            padding:25px 30px; border-radius:16px 16px 0 0;
            text-align:center; border-bottom:3px solid #e94560;
        }}
        .header h1 {{
            font-size:32px; font-weight:900;
            background:linear-gradient(90deg,#e94560,#ff6b6b);
            -webkit-background-clip:text; -webkit-text-fill-color:transparent;
            background-clip:text; margin-bottom:8px;
        }}
        .header .subtitle {{ color:#aaa; font-size:14px; margin-bottom:8px; }}
        .badges {{ display:flex; justify-content:center; gap:8px; flex-wrap:wrap; margin-top:8px; }}
        .badge {{ padding:5px 14px; border-radius:20px; font-size:12px; font-weight:600; }}
        .badge.s20 {{ background:rgba(150,150,150,0.15); color:#999; border:1px solid rgba(150,150,150,0.3); }}
        .badge.s21 {{ background:rgba(233,69,96,0.2); color:#e94560; border:1px solid rgba(233,69,96,0.3); }}
        .badge.info {{ background:rgba(255,255,255,0.05); color:#888; border:1px solid rgba(255,255,255,0.1); }}
        .badge.days {{ background:rgba(74,222,128,0.1); color:#4ade80; border:1px solid rgba(74,222,128,0.2); }}

        .table {{ background:#12121a; border-radius:0 0 16px 16px; overflow:hidden; }}
        .row {{
            display:grid;
            grid-template-columns: 50px 36px 60px 1fr 140px 140px 130px;
            align-items:center; padding:14px 20px;
            border-bottom:1px solid #1a1a2e;
            transition:all 0.3s ease; cursor:pointer;
            position:relative; gap:10px;
        }}
        .row:hover {{ background:#1a1a2e; transform:translateX(5px); }}
        .row:nth-child(odd) {{ background:#0f0f17; }}
        .row:nth-child(even) {{ background:#12121a; }}
        .row:nth-child(odd):hover, .row:nth-child(even):hover {{ background:#1a1a2e; }}
        .row.baseline {{
            background:linear-gradient(90deg,rgba(100,100,100,0.1),rgba(100,100,100,0.05));
            border:1px dashed #444; cursor:default;
        }}
        .row.baseline:hover {{ background:linear-gradient(90deg,rgba(100,100,100,0.1),rgba(100,100,100,0.05)); transform:none; }}
        .row.new-hero {{
            background:linear-gradient(90deg,rgba(0,200,255,0.06),rgba(0,200,255,0.02));
            border:1px solid rgba(0,200,255,0.2);
        }}
        .row.new-hero:hover {{ background:linear-gradient(90deg,rgba(0,200,255,0.1),rgba(0,200,255,0.04)); }}
        .new-badge {{ display:inline-block; padding:2px 8px; border-radius:10px; font-size:10px; font-weight:700; background:rgba(0,200,255,0.2); color:#00c8ff; border:1px solid rgba(0,200,255,0.3); }}
        .new-hero-label {{ font-size:10px; color:#00c8ff; margin-top:2px; }}

        .color-bar {{ position:absolute; left:0; top:0; bottom:0; width:5px; }}
        .rank {{ font-size:22px; font-weight:900; color:#e94560; text-align:center; }}
        .rank.baseline-rank {{ font-size:14px; color:#666; }}
        .role-icon {{ width:28px; height:28px; display:flex; align-items:center; justify-content:center; }}
        .role-icon svg {{ width:22px; height:22px; }}
        .hero-icon {{ width:50px; height:50px; border-radius:10px; border:2px solid #333; object-fit:cover; }}
        .hero-info {{ min-width:0; }}
        .hero-name {{ font-size:17px; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
        .hero-role-text {{ font-size:11px; color:#666; margin-top:2px; }}

        .stat-box {{ text-align:center; }}
        .stat-label {{ font-size:10px; color:#555; margin-bottom:4px; }}
        .stat-values {{ display:flex; align-items:center; justify-content:center; gap:6px; }}
        .stat-old {{ font-size:13px; color:#666; text-decoration:line-through; }}
        .stat-arrow {{ color:#555; font-size:10px; }}
        .stat-new {{ font-size:15px; font-weight:700; color:#fff; }}
        .stat-change {{ font-size:11px; margin-top:3px; }}
        .positive {{ color:#4ade80; }} .negative {{ color:#f87171; }} .neutral {{ color:#888; }}

        .meta-change {{ text-align:right; }}
        .meta-change .big {{ font-size:22px; font-weight:900; }}
        .meta-change .detail {{ font-size:11px; color:#666; margin-top:2px; }}

        .baseline-info {{ grid-column:4/8; text-align:center; color:#888; font-size:13px; }}
        .baseline-info .label {{ font-weight:600; color:#aaa; }}
        .baseline-info .values {{ margin-top:4px; font-size:12px; color:#666; }}

        /* 툴팁 */
        .tooltip {{
            position:fixed; display:none; background:#1a1a2e;
            border:1px solid #333; border-radius:12px; padding:15px;
            z-index:1000; width:500px; box-shadow:0 10px 40px rgba(0,0,0,0.5);
        }}
        .tooltip.active {{ display:block; }}
        .tooltip-header {{ display:flex; align-items:center; margin-bottom:12px; padding-bottom:10px; border-bottom:1px solid #333; }}
        .tooltip-header img {{ width:45px; height:45px; border-radius:8px; margin-right:12px; }}
        .tooltip-header .info {{ flex:1; }}
        .tooltip-header .name {{ font-size:18px; font-weight:700; }}
        .tooltip-header .role {{ color:#888; font-size:12px; }}
        .tooltip-header .period {{ font-size:11px; color:#e94560; background:rgba(233,69,96,0.15); padding:3px 8px; border-radius:10px; }}
        .chart-container {{ height:180px; position:relative; }}
        .chart-legend {{ display:flex; justify-content:center; gap:16px; margin-bottom:8px; }}
        .chart-legend span {{ font-size:10px; display:flex; align-items:center; gap:4px; }}
        .chart-legend .dot {{ width:10px; height:3px; border-radius:2px; }}
        .tooltip-stats {{ display:flex; justify-content:space-around; margin-top:12px; padding-top:12px; border-top:1px solid #333; }}
        .tooltip-stat {{ text-align:center; }}
        .tooltip-stat .label {{ font-size:11px; color:#888; }}
        .tooltip-stat .value {{ font-size:16px; font-weight:700; margin-top:2px; }}

        .controls {{ margin-top:20px; text-align:center; }}
        .controls button {{
            background:rgba(233,69,96,0.15); border:1px solid #e94560; color:#e94560;
            padding:12px 28px; border-radius:8px; cursor:pointer;
            font-size:14px; font-weight:600; margin:0 5px; transition:all 0.3s;
        }}
        .controls button:hover {{ background:#e94560; color:#fff; }}

        .legend {{
            display:flex; justify-content:center; gap:20px; margin-top:15px;
            padding:10px; background:rgba(255,255,255,0.03); border-radius:8px;
        }}
        .legend-item {{ display:flex; align-items:center; gap:6px; font-size:12px; color:#888; }}
        .legend-item svg {{ width:18px; height:18px; }}
    </style>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/chartjs-plugin-annotation"></script>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>S20 → S21:1 꿀빨 TOP 15</h1>
            <div class="subtitle">시즌 변경 후 메타지수가 가장 크게 상승한 숨은 꿀빨캐 (역할군별 5명)</div>
            <div class="badges">
                <span class="badge s20">S20 {s20_period}</span>
                <span class="badge s21">S21:1 {s21_period}</span>
                <span class="badge days">초반 {SKIP_DAYS}일 제외 · Day {SKIP_DAYS+1}~{elapsed_days} 평균 비교</span>
                <span class="badge info">아시아 · PC · 경쟁전 · 전체 티어</span>
            </div>
        </div>
        <div class="table" id="heroTable"></div>
        <div class="legend">
            <div class="legend-item">
                <svg viewBox="0 0 100 100" fill="#E25555"><rect x="15" y="10" width="18" height="65" rx="3"/><polygon points="24,5 15,20 33,20"/><rect x="41" y="10" width="18" height="65" rx="3"/><polygon points="50,5 41,20 59,20"/><rect x="67" y="10" width="18" height="65" rx="3"/><polygon points="76,5 67,20 85,20"/><rect x="15" y="80" width="18" height="15" rx="2"/><rect x="41" y="80" width="18" height="15" rx="2"/><rect x="67" y="80" width="18" height="15" rx="2"/></svg>
                <span>딜러</span>
            </div>
            <div class="legend-item">
                <svg viewBox="0 0 100 100" fill="#5A8FD4"><path d="M50 5 C20 5 5 25 5 50 C5 75 25 95 50 95 C75 95 95 75 95 50 C95 25 80 5 50 5"/></svg>
                <span>탱커</span>
            </div>
            <div class="legend-item">
                <svg viewBox="0 0 100 100" fill="#5AD45A"><rect x="35" y="10" width="30" height="80" rx="8"/><rect x="10" y="35" width="80" height="30" rx="8"/></svg>
                <span>서포터</span>
            </div>
        </div>
    </div>

    <div class="tooltip" id="tooltip">
        <div class="tooltip-header">
            <img id="tooltipIcon" src="" alt="">
            <div class="info">
                <div class="name" id="tooltipName"></div>
                <div class="role" id="tooltipRole"></div>
            </div>
            <div class="period">Day 1~{elapsed_days} 추이 (Day {SKIP_DAYS+1}~부터 평균 산출)</div>
        </div>
        <div class="chart-legend">
            <span><div class="dot" style="background:#555;background:repeating-linear-gradient(90deg,#555 0,#555 4px,transparent 4px,transparent 7px)"></div><span style="color:#555">S19</span></span>
            <span><div class="dot" style="background:#888;background:repeating-linear-gradient(90deg,#888 0,#888 6px,transparent 6px,transparent 10px)"></div><span style="color:#888">S20</span></span>
            <span><div class="dot" style="background:#e94560"></div><span style="color:#e94560">S21:1</span></span>
        </div>
        <div class="chart-container"><canvas id="tooltipChart"></canvas></div>
        <div class="tooltip-stats">
            <div class="tooltip-stat"><div class="label">픽률 변화</div><div class="value" id="tooltipPick"></div></div>
            <div class="tooltip-stat"><div class="label">승률 변화</div><div class="value" id="tooltipWin"></div></div>
            <div class="tooltip-stat"><div class="label">메타지수 변화</div><div class="value" id="tooltipMeta"></div></div>
        </div>
    </div>

    <div class="controls">
        <button id="playBtn">▶ 애니메이션 재생</button>
        <button id="resetBtn">↺ 처음부터</button>
    </div>

    <script>
    (function() {{
        const heroes = {heroes_js};
        const emreData = {emre_js};
        const avgMetaChange = {avg_meta_change:.2f};
        const avgPickChange = {avg_pick_change:.2f};
        const avgWinChange = {avg_win_change:.2f};
        const elapsedDays = {elapsed_days};

        const roleIcons = {{
            'DAMAGE': '<svg viewBox="0 0 100 100" fill="#E25555"><rect x="15" y="10" width="18" height="65" rx="3"/><polygon points="24,5 15,20 33,20"/><rect x="41" y="10" width="18" height="65" rx="3"/><polygon points="50,5 41,20 59,20"/><rect x="67" y="10" width="18" height="65" rx="3"/><polygon points="76,5 67,20 85,20"/><rect x="15" y="80" width="18" height="15" rx="2"/><rect x="41" y="80" width="18" height="15" rx="2"/><rect x="67" y="80" width="18" height="15" rx="2"/></svg>',
            'TANK': '<svg viewBox="0 0 100 100" fill="#5A8FD4"><path d="M50 5 C20 5 5 25 5 50 C5 75 25 95 50 95 C75 95 95 75 95 50 C95 25 80 5 50 5"/></svg>',
            'SUPPORT': '<svg viewBox="0 0 100 100" fill="#5AD45A"><rect x="35" y="10" width="30" height="80" rx="8"/><rect x="10" y="35" width="80" height="30" rx="8"/></svg>'
        }};
        const roleNames = {{ 'TANK':'탱커', 'DAMAGE':'딜러', 'SUPPORT':'서포터' }};

        const table = document.getElementById('heroTable');
        let chart = null;

        function fmtChg(val) {{
            if (val > 0.005) return `<span class="positive">▲${{val.toFixed(2)}}</span>`;
            if (val < -0.005) return `<span class="negative">▼${{Math.abs(val).toFixed(2)}}</span>`;
            return `<span class="neutral">-</span>`;
        }}

        function createRow(hero, idx) {{
            const row = document.createElement('div');
            row.className = 'row';
            row.dataset.index = idx;
            const metaColor = hero.metaChange > 0 ? '#4ade80' : '#f87171';
            const metaArrow = hero.metaChange > 0 ? '▲' : '▼';
            row.innerHTML = `
                <div class="color-bar" style="background:${{hero.color}}"></div>
                <div class="rank">${{hero.rank}}</div>
                <div class="role-icon">${{roleIcons[hero.role]}}</div>
                <img class="hero-icon" src="${{hero.icon}}" alt="${{hero.name}}">
                <div class="hero-info">
                    <div class="hero-name">${{hero.name}}</div>
                    <div class="hero-role-text">${{roleNames[hero.role]}}</div>
                </div>
                <div class="stat-box">
                    <div class="stat-label">픽률 (기간 평균)</div>
                    <div class="stat-values">
                        <span class="stat-old">${{hero.oldPick.toFixed(1)}}%</span>
                        <span class="stat-arrow">→</span>
                        <span class="stat-new">${{hero.newPick.toFixed(1)}}%</span>
                    </div>
                    <div class="stat-change">${{fmtChg(hero.pickChange)}}</div>
                </div>
                <div class="stat-box">
                    <div class="stat-label">승률 (기간 평균)</div>
                    <div class="stat-values">
                        <span class="stat-old">${{hero.oldWin.toFixed(1)}}%</span>
                        <span class="stat-arrow">→</span>
                        <span class="stat-new">${{hero.newWin.toFixed(1)}}%</span>
                    </div>
                    <div class="stat-change">${{fmtChg(hero.winChange)}}</div>
                </div>
                <div class="meta-change">
                    <div class="big" style="color:${{metaColor}}">${{metaArrow}}${{Math.abs(hero.metaChange).toFixed(2)}}</div>
                    <div class="detail">${{hero.oldMeta.toFixed(1)}} → ${{hero.newMeta.toFixed(1)}}</div>
                </div>
            `;
            return row;
        }}

        function createEmreRow() {{
            if (!emreData) return null;
            const row = document.createElement('div');
            row.className = 'row new-hero';
            row.dataset.emre = 'true';
            row.innerHTML = `
                <div class="color-bar" style="background:#00c8ff"></div>
                <div class="rank" style="color:#00c8ff; font-size:14px;">NEW</div>
                <div class="role-icon">${{roleIcons[emreData.role]}}</div>
                <img class="hero-icon" src="${{emreData.icon}}" alt="${{emreData.name}}" style="border-color:#00c8ff">
                <div class="hero-info">
                    <div class="hero-name">${{emreData.name}} <span class="new-badge">S21 신규</span></div>
                    <div class="new-hero-label">신규영웅 기준점 (S21 값만 표시)</div>
                </div>
                <div class="stat-box">
                    <div class="stat-label">픽률 (S21)</div>
                    <div class="stat-values">
                        <span class="stat-new" style="color:#00c8ff">${{emreData.newPick.toFixed(1)}}%</span>
                    </div>
                </div>
                <div class="stat-box">
                    <div class="stat-label">승률 (S21)</div>
                    <div class="stat-values">
                        <span class="stat-new" style="color:#00c8ff">${{emreData.newWin.toFixed(1)}}%</span>
                    </div>
                </div>
                <div class="meta-change">
                    <div class="big" style="color:#00c8ff">${{emreData.newMeta.toFixed(2)}}</div>
                    <div class="detail" style="color:#00c8ff">S21 메타지수</div>
                </div>
            `;
            return row;
        }}

        function createBaseline() {{
            const row = document.createElement('div');
            row.className = 'row baseline';
            row.innerHTML = `
                <div class="rank baseline-rank">REF</div>
                <div class="role-icon">
                    <svg viewBox="0 0 24 24" fill="#666" width="20" height="20">
                        <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-1 17.93c-3.95-.49-7-3.85-7-7.93 0-.62.08-1.21.21-1.79L9 15v1c0 1.1.9 2 2 2v1.93zm6.9-2.54c-.26-.81-1-1.39-1.9-1.39h-1v-3c0-.55-.45-1-1-1H8v-2h2c.55 0 1-.45 1-1V7h2c1.1 0 2-.9 2-2v-.41c2.93 1.19 5 4.06 5 7.41 0 2.08-.8 3.97-2.1 5.39z"/>
                    </svg>
                </div>
                <div class="baseline-info">
                    <div class="label">전체 영웅 평균 변화량 (S20 vs S21 · Day{SKIP_DAYS+1}~{elapsed_days} 기간 평균, 초반 {SKIP_DAYS}일 제외)</div>
                    <div class="values">
                        메타지수 ${{fmtChg(avgMetaChange)}} · 픽률 ${{fmtChg(avgPickChange)}} · 승률 ${{fmtChg(avgWinChange)}}
                    </div>
                </div>
            `;
            return row;
        }}

        function renderTable() {{
            table.innerHTML = '';
            heroes.forEach((h, i) => table.appendChild(createRow(h, i)));
            const emreRow = createEmreRow();
            if (emreRow) table.appendChild(emreRow);
            table.appendChild(createBaseline());
        }}

        // 툴팁
        const tooltip = document.getElementById('tooltip');
        let ttTimeout;

        function showTooltip(e, hero) {{
            clearTimeout(ttTimeout);
            document.getElementById('tooltipIcon').src = hero.icon;
            document.getElementById('tooltipName').textContent = hero.name;
            document.getElementById('tooltipRole').textContent = roleNames[hero.role];
            document.getElementById('tooltipPick').innerHTML = fmtChg(hero.pickChange);
            document.getElementById('tooltipWin').innerHTML = fmtChg(hero.winChange);
            document.getElementById('tooltipMeta').innerHTML = fmtChg(hero.metaChange);

            if (chart) chart.destroy();
            const ctx = document.getElementById('tooltipChart').getContext('2d');

            const labels = hero.daily.days.map(d => 'D' + d);

            chart = new Chart(ctx, {{
                type: 'line',
                data: {{
                    labels: labels,
                    datasets: [
                        {{
                            label: 'S19',
                            data: hero.daily.s19,
                            borderColor: '#555',
                            backgroundColor: 'transparent',
                            fill: false, tension: 0.3,
                            pointRadius: 0, pointHoverRadius: 3,
                            borderWidth: 1.5,
                            borderDash: [4, 3],
                            spanGaps: true,
                        }},
                        {{
                            label: 'S20',
                            data: hero.daily.s20,
                            borderColor: '#888',
                            backgroundColor: 'rgba(150,150,150,0.05)',
                            fill: false, tension: 0.3,
                            pointRadius: 0, pointHoverRadius: 4,
                            borderWidth: 2,
                            borderDash: [6, 4],
                            spanGaps: true,
                        }},
                        {{
                            label: 'S21:1',
                            data: hero.daily.s21,
                            borderColor: '#e94560',
                            backgroundColor: 'rgba(233,69,96,0.1)',
                            fill: true, tension: 0.3,
                            pointRadius: 0, pointHoverRadius: 5,
                            pointHoverBackgroundColor: '#e94560',
                            borderWidth: 2.5,
                            spanGaps: true,
                        }}
                    ]
                }},
                options: {{
                    responsive: true,
                    maintainAspectRatio: false,
                    interaction: {{ mode:'index', intersect:false }},
                    plugins: {{
                        legend: {{ display:false }},
                        annotation: {{
                            annotations: {{
                                skipLine: {{
                                    type: 'line',
                                    xMin: {SKIP_DAYS} - 0.5,
                                    xMax: {SKIP_DAYS} - 0.5,
                                    borderColor: 'rgba(255,200,0,0.5)',
                                    borderWidth: 1.5,
                                    borderDash: [4, 3],
                                    label: {{
                                        display: true,
                                        content: 'Day {SKIP_DAYS} 제외선',
                                        position: 'start',
                                        backgroundColor: 'rgba(255,200,0,0.15)',
                                        color: 'rgba(255,200,0,0.7)',
                                        font: {{ size: 9 }},
                                        padding: 3
                                    }}
                                }}
                            }}
                        }},
                        tooltip: {{
                            backgroundColor:'rgba(10,10,15,0.9)',
                            borderColor:'#333', borderWidth:1,
                            titleColor:'#aaa', bodyFont:{{ size:11 }},
                            callbacks: {{
                                label: ctx => {{
                                    if (ctx.parsed.y === null) return null;
                                    return ctx.dataset.label + ': ' + ctx.parsed.y.toFixed(1);
                                }}
                            }}
                        }}
                    }},
                    scales: {{
                        x: {{ ticks:{{ color:'#666', font:{{size:8}}, maxTicksLimit:10 }}, grid:{{ color:'rgba(255,255,255,0.03)' }} }},
                        y: {{ ticks:{{ color:'#888', font:{{size:9}} }}, grid:{{ color:'rgba(255,255,255,0.05)' }} }}
                    }}
                }}
            }});

            const rect = e.target.closest('.row').getBoundingClientRect();
            let left = rect.right + 15;
            let top = rect.top - 80;
            if (left + 520 > window.innerWidth) left = rect.left - 520;
            if (left < 10) left = (window.innerWidth - 500) / 2;
            if (top < 10) top = 10;
            if (top + 380 > window.innerHeight) top = window.innerHeight - 390;

            tooltip.style.left = left + 'px';
            tooltip.style.top = top + 'px';
            tooltip.classList.add('active');
        }}

        function hideTooltip() {{ ttTimeout = setTimeout(() => tooltip.classList.remove('active'), 150); }}

        table.addEventListener('mouseover', e => {{
            const row = e.target.closest('.row:not(.baseline)');
            if (!row) return;
            if (row.dataset.index !== undefined) showTooltip(e, heroes[parseInt(row.dataset.index)]);
            else if (row.dataset.emre && emreData) showTooltip(e, emreData);
        }});
        table.addEventListener('mouseout', e => {{ if (e.target.closest('.row')) hideTooltip(); }});
        tooltip.addEventListener('mouseover', () => clearTimeout(ttTimeout));
        tooltip.addEventListener('mouseout', hideTooltip);

        // 애니메이션
        let animating = false;
        document.getElementById('playBtn').addEventListener('click', function() {{
            if (animating) return;
            animating = true;
            this.textContent = '재생 중...';
            table.innerHTML = '';
            heroes.forEach((hero, i) => {{
                setTimeout(() => {{
                    const row = createRow(hero, i);
                    row.style.opacity = '0';
                    row.style.transform = 'translateY(-15px)';
                    table.appendChild(row);
                    requestAnimationFrame(() => {{
                        row.style.transition = 'all 0.4s cubic-bezier(0.4,0,0.2,1)';
                        row.style.opacity = '1';
                        row.style.transform = 'translateY(0)';
                    }});
                }}, i * 250);
            }});
            setTimeout(() => {{
                const emreRow = createEmreRow();
                if (emreRow) {{
                    emreRow.style.opacity = '0';
                    table.appendChild(emreRow);
                    requestAnimationFrame(() => {{ emreRow.style.transition = 'all 0.5s ease'; emreRow.style.opacity = '1'; }});
                }}
                setTimeout(() => {{
                    const bl = createBaseline();
                    bl.style.opacity = '0';
                    table.appendChild(bl);
                    requestAnimationFrame(() => {{ bl.style.transition = 'all 0.5s ease'; bl.style.opacity = '1'; }});
                    animating = false;
                    document.getElementById('playBtn').textContent = '▶ 애니메이션 재생';
                }}, 300);
            }}, heroes.length * 250 + 300);
        }});
        document.getElementById('resetBtn').addEventListener('click', function() {{
            animating = false;
            document.getElementById('playBtn').textContent = '▶ 애니메이션 재생';
            renderTable();
        }});

        renderTable();
    }})();
    </script>
</body>
</html>'''

output_path = 'workspace/s20_vs_s21_rising_top9.html'
with open(output_path, 'w', encoding='utf-8') as f:
    f.write(html)
print(f"\n완료! {output_path}")

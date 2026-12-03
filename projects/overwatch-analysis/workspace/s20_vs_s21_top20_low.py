import os
import sys
sys.stdout.reconfigure(encoding='utf-8')

import deltalake
import duckdb
import pandas as pd
import base64
import json
from pathlib import Path

# === 필수 설정 (수정 금지) ===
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

# ============================================================
# 설정
TIER_FILTER = "tier IN ('Bronze', 'Silver', 'Gold')"
TIER_LABEL = '브론즈~골드'

# S20: game_mode='1', Day1(12/11)~Day10(12/21)
S20_MODE = '1'
S20_START, S20_END = '2025-12-11', '2025-12-21'

# S21:1: game_mode='2', Day1(02/11)~Day10(02/21)
S21_MODE = '2'
S21_START, S21_END = '2026-02-11', '2026-02-21'
# ============================================================

BASE_FILTER = "region='Asia' AND input='PC' AND map='all-maps' AND pick_rate IS NOT NULL AND win_rate IS NOT NULL"

# === S20 첫 10일 평균 ===
s20_df = conn.execute(f"""
SELECT hero_name, hero_role,
    ROUND(AVG(pick_rate), 2) as pick_rate,
    ROUND(AVG(win_rate), 2) as win_rate,
    ROUND(AVG(pick_rate)*0.7 + AVG(win_rate)*0.3, 2) as meta_index
FROM hero_rates_global
WHERE {BASE_FILTER} AND game_mode='{S20_MODE}' AND {TIER_FILTER}
  AND crawled_at::DATE >= '{S20_START}' AND crawled_at::DATE <= '{S20_END}'
GROUP BY hero_name, hero_role ORDER BY meta_index DESC
""").fetchdf()
s20_df['rank'] = range(1, len(s20_df) + 1)

# === S21 첫 10일 평균 ===
s21_df = conn.execute(f"""
SELECT hero_name, hero_role,
    ROUND(AVG(pick_rate), 2) as pick_rate,
    ROUND(AVG(win_rate), 2) as win_rate,
    ROUND(AVG(pick_rate)*0.7 + AVG(win_rate)*0.3, 2) as meta_index
FROM hero_rates_global
WHERE {BASE_FILTER} AND game_mode='{S21_MODE}' AND {TIER_FILTER}
  AND crawled_at::DATE >= '{S21_START}' AND crawled_at::DATE <= '{S21_END}'
GROUP BY hero_name, hero_role ORDER BY meta_index DESC
""").fetchdf()
s21_df['rank'] = range(1, len(s21_df) + 1)

print(f"S20 Day1~10: {len(s20_df)}영웅 / S21:1 Day1~10: {len(s21_df)}영웅 ({TIER_LABEL})")

# === 일별 메타지수 데이터 (툴팁 그래프용) ===
s20_daily = conn.execute(f"""
SELECT hero_name, hero_role,
    crawled_at::DATE as date,
    AVG(pick_rate) as pick_rate, AVG(win_rate) as win_rate,
    AVG(pick_rate)*0.7 + AVG(win_rate)*0.3 as meta_index
FROM hero_rates_global
WHERE {BASE_FILTER} AND game_mode='{S20_MODE}' AND {TIER_FILTER}
  AND crawled_at::DATE >= '{S20_START}' AND crawled_at::DATE <= '{S20_END}'
GROUP BY hero_name, hero_role, crawled_at::DATE ORDER BY hero_name, date
""").fetchdf()

s21_daily = conn.execute(f"""
SELECT hero_name, hero_role,
    crawled_at::DATE as date,
    AVG(pick_rate) as pick_rate, AVG(win_rate) as win_rate,
    AVG(pick_rate)*0.7 + AVG(win_rate)*0.3 as meta_index
FROM hero_rates_global
WHERE {BASE_FILTER} AND game_mode='{S21_MODE}' AND {TIER_FILTER}
  AND crawled_at::DATE >= '{S21_START}' AND crawled_at::DATE <= '{S21_END}'
GROUP BY hero_name, hero_role, crawled_at::DATE ORDER BY hero_name, date
""").fetchdf()

# 시즌 시작일 기준 Day 번호 부여
s20_start_date = pd.Timestamp(S20_START)
s21_start_date = pd.Timestamp(S21_START)

def get_daily_meta(df, hero_en, start_date):
    h = df[df['hero_name'] == hero_en].sort_values('date')
    days = []
    metas = []
    for _, row in h.iterrows():
        day_num = (pd.Timestamp(row['date']) - start_date).days + 1
        if 1 <= day_num <= 10:
            days.append(day_num)
            metas.append(round(float(row['meta_index']), 2))
    return {'days': days, 'metas': metas}

print(f"S20 일별: {len(s20_daily)}행 / S21 일별: {len(s21_daily)}행")
print(f"S20 날짜: {sorted(s20_daily['date'].unique())}")
print(f"S21 날짜: {sorted(s21_daily['date'].unique())}")

# === 머지 ===
merged = pd.merge(s20_df, s21_df, on=['hero_name','hero_role'], suffixes=('_s20','_s21'), how='outer')
merged['meta_change'] = merged['meta_index_s21'] - merged['meta_index_s20']
merged['pick_change'] = merged['pick_rate_s21'] - merged['pick_rate_s20']
merged['win_change'] = merged['win_rate_s21'] - merged['win_rate_s20']
merged['rank_change'] = merged['rank_s20'] - merged['rank_s21']

merged_with_s21 = merged[merged['rank_s21'].notna()].sort_values('rank_s21')
s20_top20 = set(s20_df.head(20)['hero_name'])
s21_top20 = set(s21_df.head(20)['hero_name'])
display_all = merged_with_s21[merged_with_s21['hero_name'].isin(s20_top20 | s21_top20)]

print(f"표시: {len(display_all)}명")

for _, row in display_all.iterrows():
    s21r = int(row['rank_s21'])
    is_new = pd.isna(row['rank_s20'])
    if is_new:
        print(f"  S21 #{s21r:2d} (NEW)    | {row['hero_name']:20s} | 메타: {row['meta_index_s21']:.2f}")
    else:
        print(f"  S21 #{s21r:2d} (S20 #{int(row['rank_s20']):2d}) | {row['hero_name']:20s} | Δ: {row['meta_change']:+.2f}")

# === 매핑 ===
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
    'Emre': '#2ECC71', 'Anran': '#C0392B', 'Mizuki': '#E74C3C',
    'Jetpack Cat': '#F39C12', 'Domina': '#8E44AD',
}
role_colors = {'TANK': '#5A8FD4', 'DAMAGE': '#E25555', 'SUPPORT': '#5AD45A'}

def load_icon_base64(hero_en):
    icon_file = hero_icon_files.get(hero_en)
    if not icon_file: return ''
    icon_path = Path(f'docs/hero/{icon_file}')
    if not icon_path.exists(): return ''
    with open(icon_path, 'rb') as f: data = f.read()
    ext = icon_path.suffix.lower()
    mime = 'image/webp' if ext == '.webp' else 'image/png'
    return f'data:{mime};base64,{base64.b64encode(data).decode()}'

# === JSON ===
rows_data = []
for _, row in display_all.iterrows():
    hero_en = row['hero_name']
    is_new = pd.isna(row['rank_s20'])
    rows_data.append({
        'heroEn': hero_en,
        'heroKr': hero_name_kr.get(hero_en, hero_en),
        'role': row['hero_role'],
        'roleColor': role_colors.get(row['hero_role'], '#888'),
        'heroColor': hero_colors.get(hero_en, '#888'),
        'icon': load_icon_base64(hero_en),
        'isNew': is_new,
        's20Rank': int(row['rank_s20']) if pd.notna(row.get('rank_s20')) else None,
        's21Rank': int(row['rank_s21']) if pd.notna(row.get('rank_s21')) else None,
        's20Meta': float(row['meta_index_s20']) if pd.notna(row.get('meta_index_s20')) else None,
        's21Meta': float(row['meta_index_s21']) if pd.notna(row.get('meta_index_s21')) else None,
        's20Pick': float(row['pick_rate_s20']) if pd.notna(row.get('pick_rate_s20')) else None,
        's21Pick': float(row['pick_rate_s21']) if pd.notna(row.get('pick_rate_s21')) else None,
        's20Win': float(row['win_rate_s20']) if pd.notna(row.get('win_rate_s20')) else None,
        's21Win': float(row['win_rate_s21']) if pd.notna(row.get('win_rate_s21')) else None,
        'metaChange': float(row['meta_change']) if pd.notna(row.get('meta_change')) else None,
        'pickChange': float(row['pick_change']) if pd.notna(row.get('pick_change')) else None,
        'winChange': float(row['win_change']) if pd.notna(row.get('win_change')) else None,
        's20Daily': get_daily_meta(s20_daily, hero_en, s20_start_date),
        's21Daily': get_daily_meta(s21_daily, hero_en, s21_start_date),
    })

role_stats = {}
for role in ['TANK', 'DAMAGE', 'SUPPORT']:
    role_stats[role] = {
        's20_meta': round(float(s20_df[s20_df['hero_role']==role]['meta_index'].mean()), 2),
        's21_meta': round(float(s21_df[s21_df['hero_role']==role]['meta_index'].mean()), 2),
        's20_pick': round(float(s20_df[s20_df['hero_role']==role]['pick_rate'].mean()), 1),
        's21_pick': round(float(s21_df[s21_df['hero_role']==role]['pick_rate'].mean()), 1),
        's20_win': round(float(s20_df[s20_df['hero_role']==role]['win_rate'].mean()), 1),
        's21_win': round(float(s21_df[s21_df['hero_role']==role]['win_rate'].mean()), 1),
    }

all_json = json.dumps(rows_data, ensure_ascii=False)
role_json = json.dumps(role_stats, ensure_ascii=False)

# ============================================================
# HTML
# ============================================================
html = f'''<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<title>시즌 20 vs 21:1 메타 비교</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{ background:#0a0a0f; font-family:'Malgun Gothic',sans-serif; color:#fff; padding:16px; }}
.container {{ max-width:1400px; margin:0 auto; }}

.header {{
    background:linear-gradient(135deg,#1a1a2e,#16213e);
    padding:22px 28px; border-radius:14px; text-align:center;
    border-bottom:3px solid #e94560; margin-bottom:16px;
}}
.header h1 {{
    font-size:28px; font-weight:900;
    background:linear-gradient(90deg,#e94560,#ff6b6b);
    -webkit-background-clip:text; -webkit-text-fill-color:transparent;
    background-clip:text; margin-bottom:6px;
}}
.header .sub {{ color:#aaa; font-size:13px; }}
.badges {{ display:flex; justify-content:center; gap:8px; margin-top:10px; flex-wrap:wrap; }}
.badge {{ padding:4px 12px; border-radius:16px; font-size:11px; font-weight:600; }}
.badge.s20 {{ background:rgba(150,150,150,0.15); color:#999; border:1px solid rgba(150,150,150,0.3); }}
.badge.s21 {{ background:rgba(233,69,96,0.2); color:#e94560; border:1px solid rgba(233,69,96,0.3); }}
.badge.info {{ background:rgba(255,255,255,0.05); color:#888; border:1px solid rgba(255,255,255,0.1); }}

.role-cards {{ display:grid; grid-template-columns:repeat(3,1fr); gap:12px; margin-bottom:16px; }}
.role-card {{ background:#12121a; border-radius:10px; padding:14px; border:1px solid #1a1a2e; }}
.role-card h3 {{ font-size:13px; margin-bottom:10px; display:flex; align-items:center; gap:6px; }}
.role-card h3 svg {{ width:18px; height:18px; }}
.rstat {{ display:flex; justify-content:space-between; padding:4px 0; font-size:11px; border-bottom:1px solid rgba(255,255,255,0.03); }}
.rstat:last-child {{ border:none; }}
.rstat .lbl {{ color:#666; }}
.rstat .val {{ font-weight:600; }}

.tbl-wrap {{ background:#12121a; border-radius:12px; overflow:hidden; margin-bottom:12px; }}
.tbl-title {{
    padding:12px 16px; font-size:14px; font-weight:700;
    border-bottom:2px solid #1a1a2e; display:flex; align-items:center; gap:8px;
}}
.tbl-title .dot {{ width:8px; height:8px; border-radius:50%; }}

.hdr-row {{
    display:grid;
    grid-template-columns: 40px 38px 1fr 75px 65px 65px 22px 75px 65px 65px 75px 65px 65px 22px 40px;
    padding:8px 12px; font-size:10px; color:#555;
    border-bottom:1px solid #1a1a2e; gap:4px; align-items:center; text-align:center;
}}
.hdr-row .hero-col {{ text-align:left; }}
.zone-s20 {{ color:#999; }} .zone-chg {{ color:#e94560; }} .zone-s21 {{ color:#e94560; }}

.data-row {{
    display:grid;
    grid-template-columns: 40px 38px 1fr 75px 65px 65px 22px 75px 65px 65px 75px 65px 65px 22px 40px;
    padding:8px 12px; gap:4px; align-items:center;
    border-bottom:1px solid rgba(255,255,255,0.02);
    position:relative; transition:background 0.2s; cursor:pointer;
}}
.data-row:hover {{ background:rgba(255,255,255,0.03); }}
.data-row:nth-child(odd) {{ background:#0f0f17; }}
.data-row:nth-child(even) {{ background:#12121a; }}
.data-row:nth-child(odd):hover,.data-row:nth-child(even):hover {{ background:#1a1a2e; }}

.cbar {{ position:absolute; left:0; top:0; bottom:0; width:4px; }}
.rk {{ font-size:16px; font-weight:900; color:#e94560; text-align:center; }}
.hero-img {{ width:34px; height:34px; border-radius:7px; border:2px solid #333; object-fit:cover; }}
.hero-col {{ min-width:0; }}
.hname {{ font-size:14px; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.hrole {{ font-size:10px; margin-top:1px; }}
.val-cell {{ text-align:center; font-size:12px; }}
.val-cell.bold {{ font-weight:700; }}
.val-cell.dim {{ color:#666; }}
.sep {{ width:1px; background:#1a1a2e; height:80%; justify-self:center; align-self:center; min-height:20px; }}
.positive {{ color:#4ade80; }} .negative {{ color:#f87171; }} .neutral {{ color:#555; }}
.rank-badge {{ display:inline-block; padding:2px 6px; border-radius:4px; font-size:10px; font-weight:700; }}
.rank-badge.up {{ background:rgba(74,222,128,0.15); color:#4ade80; }}
.rank-badge.down {{ background:rgba(248,113,113,0.15); color:#f87171; }}
.rank-badge.same {{ background:rgba(255,255,255,0.05); color:#666; }}
.rank-badge.new {{ background:rgba(168,85,247,0.2); color:#a855f7; }}

/* 툴팁 */
.tooltip {{
    position:fixed; display:none; background:#1a1a2e; border:1px solid #333;
    border-radius:12px; padding:16px; z-index:1000; width:380px;
    box-shadow:0 10px 40px rgba(0,0,0,0.6);
    pointer-events:auto;
}}
.tooltip.active {{ display:block; }}
.tt-header {{
    display:flex; align-items:center; margin-bottom:12px;
    padding-bottom:10px; border-bottom:1px solid #333;
}}
.tt-header img {{ width:42px; height:42px; border-radius:8px; margin-right:10px; }}
.tt-header .info {{ flex:1; }}
.tt-header .name {{ font-size:16px; font-weight:700; }}
.tt-header .role {{ color:#888; font-size:11px; }}
.tt-header .period {{ font-size:10px; color:#e94560; background:rgba(233,69,96,0.15); padding:3px 8px; border-radius:10px; }}
.chart-box {{ position:relative; height:180px; overflow:hidden; }}
.chart-box canvas {{ max-width:100%; max-height:100%; }}
.tt-stats {{
    display:flex; justify-content:space-around; margin-top:10px;
    padding-top:10px; border-top:1px solid #333;
}}
.tt-stat {{ text-align:center; }}
.tt-stat .lbl {{ font-size:10px; color:#888; }}
.tt-stat .val {{ font-size:14px; font-weight:700; margin-top:2px; }}

.legend {{
    display:flex; justify-content:center; gap:16px; padding:10px;
    background:rgba(255,255,255,0.02); border-radius:8px; margin-top:12px;
}}
.legend-item {{ display:flex; align-items:center; gap:5px; font-size:11px; color:#888; }}
.legend-item svg {{ width:16px; height:16px; }}
</style>
</head>
<body>
<div class="container">
    <div class="header">
        <h1>시즌 20 vs 21:1 메타 비교</h1>
        <div class="sub">두 시즌 개막 첫 10일 메타지수 TOP 20 비교 · S21:1 순위 기준</div>
        <div class="badges">
            <span class="badge s20">S20 첫 10일 (2025.12.11~12.21)</span>
            <span class="badge s21">S21:1 첫 10일 (2026.02.11~02.21)</span>
            <span class="badge info">아시아 · PC · 경쟁전 · {TIER_LABEL}</span>
        </div>
    </div>

    <div class="role-cards" id="roleCards"></div>

    <div class="tbl-wrap">
        <div class="tbl-title">
            <div class="dot" style="background:#e94560"></div>
            <span style="color:#e94560">시즌 21:1</span>
            <span style="color:#555; margin:0 4px;">vs</span>
            <div class="dot" style="background:#999"></div>
            <span style="color:#999">시즌 20</span>
            <span style="color:#555; margin-left:8px; font-size:12px; font-weight:400;">메타지수 TOP 20 (S21 순위 기준) · 마우스오버 시 메타지수 Day 추이</span>
        </div>
        <div class="hdr-row">
            <div class="zone-s21">S21#</div><div></div>
            <div class="hero-col">영웅</div>
            <div class="zone-s20">S20 메타</div><div class="zone-s20">S20 픽률</div><div class="zone-s20">S20 승률</div>
            <div></div>
            <div class="zone-chg">Δ메타</div><div class="zone-chg">Δ픽률</div><div class="zone-chg">Δ승률</div>
            <div class="zone-s21">S21 메타</div><div class="zone-s21">S21 픽률</div><div class="zone-s21">S21 승률</div>
            <div></div>
            <div class="zone-s20">S20#</div>
        </div>
        <div id="mainTable"></div>
    </div>

    <div class="legend">
        <div class="legend-item"><svg viewBox="0 0 100 100" fill="#E25555"><rect x="15" y="10" width="18" height="65" rx="3"/><polygon points="24,5 15,20 33,20"/><rect x="41" y="10" width="18" height="65" rx="3"/><polygon points="50,5 41,20 59,20"/><rect x="67" y="10" width="18" height="65" rx="3"/><polygon points="76,5 67,20 85,20"/><rect x="15" y="80" width="18" height="15" rx="2"/><rect x="41" y="80" width="18" height="15" rx="2"/><rect x="67" y="80" width="18" height="15" rx="2"/></svg><span>딜러</span></div>
        <div class="legend-item"><svg viewBox="0 0 100 100" fill="#5A8FD4"><path d="M50 5 C20 5 5 25 5 50 C5 75 25 95 50 95 C75 95 95 75 95 50 C95 25 80 5 50 5" /></svg><span>탱커</span></div>
        <div class="legend-item"><svg viewBox="0 0 100 100" fill="#5AD45A"><rect x="35" y="10" width="30" height="80" rx="8"/><rect x="10" y="35" width="80" height="30" rx="8"/></svg><span>서포터</span></div>
        <div class="legend-item"><span style="color:#999; font-size:14px;">━</span> S20 (회색)</div>
        <div class="legend-item"><span style="color:#e94560; font-size:14px;">━</span> S21 (빨강)</div>
        <div class="legend-item"><span class="rank-badge new" style="font-size:10px">NEW</span> 신규 영웅</div>
    </div>
</div>

<!-- 툴팁: 메타지수 단일 그래프 -->
<div class="tooltip" id="tooltip">
    <div class="tt-header">
        <img id="ttIcon" src="" alt="">
        <div class="info">
            <div class="name" id="ttName"></div>
            <div class="role" id="ttRole"></div>
        </div>
        <div class="period">메타지수 Day 1~10</div>
    </div>
    <div class="chart-box">
        <canvas id="ttMetaChart"></canvas>
    </div>
    <div class="tt-stats">
        <div class="tt-stat"><div class="lbl">Δ 메타지수</div><div class="val" id="ttMeta"></div></div>
        <div class="tt-stat"><div class="lbl">Δ 픽률</div><div class="val" id="ttPick"></div></div>
        <div class="tt-stat"><div class="lbl">Δ 승률</div><div class="val" id="ttWin"></div></div>
    </div>
</div>

<script>
(function() {{
    const rows = {all_json};
    const roleStats = {role_json};
    const roleIcons = {{
        'DAMAGE': '<svg viewBox="0 0 100 100" fill="#E25555"><rect x="15" y="10" width="18" height="65" rx="3"/><polygon points="24,5 15,20 33,20"/><rect x="41" y="10" width="18" height="65" rx="3"/><polygon points="50,5 41,20 59,20"/><rect x="67" y="10" width="18" height="65" rx="3"/><polygon points="76,5 67,20 85,20"/><rect x="15" y="80" width="18" height="15" rx="2"/><rect x="41" y="80" width="18" height="15" rx="2"/><rect x="67" y="80" width="18" height="15" rx="2"/></svg>',
        'TANK': '<svg viewBox="0 0 100 100" fill="#5A8FD4"><path d="M50 5 C20 5 5 25 5 50 C5 75 25 95 50 95 C75 95 95 75 95 50 C95 25 80 5 50 5" /></svg>',
        'SUPPORT': '<svg viewBox="0 0 100 100" fill="#5AD45A"><rect x="35" y="10" width="30" height="80" rx="8"/><rect x="10" y="35" width="80" height="30" rx="8"/></svg>'
    }};
    const roleNames = {{ 'TANK':'탱커', 'DAMAGE':'딜러', 'SUPPORT':'서포터' }};

    function fmt(v,d=1) {{ return v!==null&&v!==undefined?v.toFixed(d):'-'; }}
    function fmtChg(v,d=2) {{
        if(v===null||v===undefined) return '<span class="neutral">-</span>';
        if(v>0.005) return `<span class="positive">+${{v.toFixed(d)}}</span>`;
        if(v<-0.005) return `<span class="negative">${{v.toFixed(d)}}</span>`;
        return '<span class="neutral">0</span>';
    }}

    // 역할군 카드
    const cardsEl = document.getElementById('roleCards');
    ['TANK','DAMAGE','SUPPORT'].forEach(role => {{
        const s = roleStats[role];
        const card = document.createElement('div');
        card.className = 'role-card';
        card.innerHTML = `
            <h3>${{roleIcons[role]}} ${{roleNames[role]}}</h3>
            <div class="rstat"><span class="lbl">메타지수</span><span class="val">${{s.s20_meta}} → ${{s.s21_meta}} ${{fmtChg(s.s21_meta-s.s20_meta)}}</span></div>
            <div class="rstat"><span class="lbl">픽률</span><span class="val">${{s.s20_pick}}% → ${{s.s21_pick}}% ${{fmtChg(s.s21_pick-s.s20_pick,1)}}</span></div>
            <div class="rstat"><span class="lbl">승률</span><span class="val">${{s.s20_win}}% → ${{s.s21_win}}% ${{fmtChg(s.s21_win-s.s20_win,1)}}</span></div>
        `;
        cardsEl.appendChild(card);
    }});

    // 테이블
    const table = document.getElementById('mainTable');
    rows.forEach((r, idx) => {{
        const el = document.createElement('div');
        el.className = 'data-row';
        el.dataset.index = idx;
        const s21rk = r.s21Rank!==null?r.s21Rank:'-';
        const s20Disp = r.isNew?'<span class="rank-badge new">NEW</span>':r.s20Rank;
        el.innerHTML = `
            <div class="cbar" style="background:${{r.heroColor}}"></div>
            <div class="rk">${{s21rk}}</div>
            ${{r.icon?`<img class="hero-img" src="${{r.icon}}" alt="${{r.heroKr}}">`:`<div class="hero-img" style="background:#222;display:flex;align-items:center;justify-content:center;font-size:10px;color:#555">${{r.heroKr[0]}}</div>`}}
            <div class="hero-col">
                <div class="hname">${{r.heroKr}}</div>
                <div class="hrole" style="color:${{r.roleColor}}">${{roleNames[r.role]}}</div>
            </div>
            <div class="val-cell bold dim">${{r.isNew?'-':fmt(r.s20Meta,2)}}</div>
            <div class="val-cell dim">${{r.isNew?'-':fmt(r.s20Pick)+'%'}}</div>
            <div class="val-cell dim">${{r.isNew?'-':fmt(r.s20Win)+'%'}}</div>
            <div class="sep"></div>
            <div class="val-cell bold">${{r.isNew?'<span class="rank-badge new">NEW</span>':fmtChg(r.metaChange)}}</div>
            <div class="val-cell">${{r.isNew?'':fmtChg(r.pickChange,1)}}</div>
            <div class="val-cell">${{r.isNew?'':fmtChg(r.winChange,1)}}</div>
            <div class="val-cell bold">${{fmt(r.s21Meta,2)}}</div>
            <div class="val-cell">${{fmt(r.s21Pick)}}%</div>
            <div class="val-cell">${{fmt(r.s21Win)}}%</div>
            <div class="sep"></div>
            <div style="text-align:center">${{s20Disp}}</div>
        `;
        table.appendChild(el);
    }});

    // === 툴팁: 메타지수 단일 그래프 (S20=회색, S21=빨강) ===
    const tooltip = document.getElementById('tooltip');
    let metaChart = null, ttTimeout;

    function makeMetaChart(ctx, s20d, s21d, heroColor) {{
        // X축: Day 1 ~ Day 10
        const labels = Array.from({{length:10}}, (_,i) => 'Day '+(i+1));

        // Day번호 → 값 매핑
        const s20vals = labels.map((_,i) => {{
            const dayNum = i+1;
            const idx = s20d.days.indexOf(dayNum);
            return idx>=0 ? s20d.metas[idx] : null;
        }});
        const s21vals = labels.map((_,i) => {{
            const dayNum = i+1;
            const idx = s21d.days.indexOf(dayNum);
            return idx>=0 ? s21d.metas[idx] : null;
        }});

        return new Chart(ctx, {{
            type: 'line',
            data: {{
                labels: labels,
                datasets: [
                    {{
                        label: 'S20',
                        data: s20vals,
                        borderColor: '#888',
                        backgroundColor: 'rgba(150,150,150,0.08)',
                        fill: true,
                        tension: 0.3,
                        pointRadius: 4,
                        pointBackgroundColor: '#888',
                        pointBorderColor: '#aaa',
                        borderWidth: 2,
                        spanGaps: true,
                    }},
                    {{
                        label: 'S21:1',
                        data: s21vals,
                        borderColor: '#e94560',
                        backgroundColor: 'rgba(233,69,96,0.1)',
                        fill: true,
                        tension: 0.3,
                        pointRadius: 5,
                        pointBackgroundColor: '#e94560',
                        pointBorderColor: '#ff6b6b',
                        borderWidth: 2.5,
                        spanGaps: true,
                    }}
                ]
            }},
            options: {{
                responsive: true,
                maintainAspectRatio: false,
                layout: {{ padding: {{ top: 4, right: 8, bottom: 0, left: 0 }} }},
                interaction: {{ mode:'index', intersect:false }},
                plugins: {{
                    legend: {{
                        position:'top',
                        labels:{{ color:'#aaa', font:{{size:10, weight:'bold'}}, boxWidth:14, padding:8 }}
                    }},
                    tooltip: {{
                        backgroundColor: 'rgba(0,0,0,0.8)',
                        titleFont: {{ size:11 }},
                        bodyFont: {{ size:11 }},
                        callbacks: {{
                            label: function(ctx) {{
                                return ctx.dataset.label + ': ' + (ctx.parsed.y !== null ? ctx.parsed.y.toFixed(2) : '데이터 없음');
                            }}
                        }}
                    }}
                }},
                scales: {{
                    x: {{
                        ticks:{{ color:'#666', font:{{size:9}} }},
                        grid:{{ color:'rgba(255,255,255,0.04)' }}
                    }},
                    y: {{
                        title: {{ display:true, text:'메타지수', color:'#555', font:{{size:9}} }},
                        ticks:{{ color:'#888', font:{{size:9}} }},
                        grid:{{ color:'rgba(255,255,255,0.04)' }},
                        beginAtZero:false
                    }}
                }}
            }}
        }});
    }}

    function showTooltip(e, hero) {{
        clearTimeout(ttTimeout);
        document.getElementById('ttIcon').src = hero.icon;
        document.getElementById('ttName').textContent = hero.heroKr;
        document.getElementById('ttRole').textContent = roleNames[hero.role];
        document.getElementById('ttMeta').innerHTML = hero.isNew?'<span class="rank-badge new">NEW</span>':fmtChg(hero.metaChange);
        document.getElementById('ttPick').innerHTML = hero.isNew?'-':fmtChg(hero.pickChange,1);
        document.getElementById('ttWin').innerHTML = hero.isNew?'-':fmtChg(hero.winChange,1);

        if(metaChart) metaChart.destroy();

        metaChart = makeMetaChart(
            document.getElementById('ttMetaChart').getContext('2d'),
            hero.s20Daily, hero.s21Daily, hero.heroColor
        );

        const rect = e.target.closest('.data-row').getBoundingClientRect();
        const ttW = 380, ttH = 320, gap = 12;
        let left = rect.right + gap;
        if (left + ttW > window.innerWidth - 10) left = rect.left - ttW - gap;
        if (left < 10) left = Math.max(10, (window.innerWidth - ttW) / 2);
        let top = rect.top + (rect.height/2) - (ttH/2);
        if (top < 10) top = 10;
        if (top + ttH > window.innerHeight - 10) top = window.innerHeight - ttH - 10;
        tooltip.style.left = left + 'px';
        tooltip.style.top = top + 'px';
        tooltip.classList.add('active');
    }}

    function hideTooltip() {{ ttTimeout = setTimeout(()=>tooltip.classList.remove('active'), 200); }}

    table.addEventListener('mouseover', e => {{
        const row = e.target.closest('.data-row');
        if(row && row.dataset.index!==undefined) showTooltip(e, rows[parseInt(row.dataset.index)]);
    }});
    table.addEventListener('mouseout', e => {{ if(e.target.closest('.data-row')) hideTooltip(); }});
    tooltip.addEventListener('mouseover', ()=>clearTimeout(ttTimeout));
    tooltip.addEventListener('mouseout', hideTooltip);
}})();
</script>
</body>
</html>
'''

with open('workspace/s20_vs_s21_top20_low.html', 'w', encoding='utf-8') as f:
    f.write(html)

print(f"\nHTML 저장 완료: workspace/s20_vs_s21_top20_low.html")

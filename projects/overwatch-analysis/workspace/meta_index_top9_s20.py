import os
import sys
sys.stdout.reconfigure(encoding='utf-8')

import deltalake
import duckdb
import pandas as pd
import base64
import json
from pathlib import Path
from datetime import datetime

# === 필수 설정 (수정 금지) ===
storage_options = {
    'AWS_REGION': 'ap-northeast-1',
    'AWS_ACCESS_KEY_ID': os.environ['AWS_ACCESS_KEY_ID'],
    'AWS_SECRET_ACCESS_KEY': os.environ['AWS_SECRET_ACCESS_KEY'],
    'AWS_SESSION_TOKEN': os.environ['AWS_SESSION_TOKEN'],
    'AWS_REQUEST_PAYER': 'true',
}

# === Delta 테이블 로드 ===
dt = deltalake.DeltaTable(
    's3://owtics-private/hero-rates-global/transformed',
    storage_options=storage_options,
)

conn = duckdb.connect(':memory:')
conn.register('hero_rates_global', dt.to_pyarrow_table())

# === 날짜 범위 파악 ===
# 고티어(Diamond, Master, Grandmaster) 기준으로 날짜 확인
date_info = conn.execute("""
    SELECT
        MAX(crawled_at::DATE) as latest_date,
        MAX(crawled_at::DATE) - INTERVAL '90 days' as three_months_ago
    FROM hero_rates_global
    WHERE region = 'Asia'
      AND input = 'PC'
      AND game_mode = '1'
      AND tier IN ('Diamond', 'Master', 'Grandmaster')
      AND map = 'all-maps'
""").fetchone()

latest_date = date_info[0]
three_months_ago = date_info[1]

# 시즌20 시작 시점 탐지: 영웅 수가 45→50으로 변한 경계
# 45영웅 마지막 날짜 = 시즌20 직전 기준선
s20_boundary = conn.execute("""
    WITH date_hero_counts AS (
        SELECT
            crawled_at::DATE as date,
            COUNT(DISTINCT hero_name) as hero_count
        FROM hero_rates_global
        WHERE region = 'Asia'
          AND input = 'PC'
          AND game_mode = '1'
          AND tier = 'Diamond'
          AND map = 'all-maps'
          AND pick_rate IS NOT NULL
        GROUP BY date
    )
    SELECT
        MAX(CASE WHEN hero_count <= 45 THEN date END) as last_pre_s20,
        MIN(CASE WHEN hero_count >= 50 THEN date END) as first_s20
    FROM date_hero_counts
""").fetchone()

baseline_date = s20_boundary[0]  # 시즌20 직전 마지막 데이터
s20_start_date = s20_boundary[1]  # 시즌20 첫 데이터

print(f"시즌20 직전 마지막 데이터: {baseline_date}")
print(f"시즌20 첫 데이터: {s20_start_date}")
print(f"현재 최신 데이터: {latest_date}")
print(f"그래프 범위: {three_months_ago.strftime('%Y.%m.%d')} ~ {latest_date.strftime('%Y.%m.%d')}")

# === 3개월간 일별 데이터 (고티어 평균) ===
daily_query = """
SELECT
    hero_name,
    hero_role,
    crawled_at::DATE as date,
    AVG(pick_rate) as pick_rate,
    AVG(win_rate) as win_rate,
    AVG(pick_rate) * 0.7 + AVG(win_rate) * 0.3 as meta_index
FROM hero_rates_global
WHERE region = 'Asia'
  AND input = 'PC'
  AND game_mode = '1'
  AND tier IN ('Diamond', 'Master', 'Grandmaster')
  AND map = 'all-maps'
  AND pick_rate IS NOT NULL
  AND win_rate IS NOT NULL
  AND crawled_at::DATE >= ?::DATE
GROUP BY hero_name, hero_role, crawled_at::DATE
ORDER BY hero_name, date
"""

daily_df = conn.execute(daily_query, [three_months_ago]).fetchdf()

# === 메타지수 변화량 계산 ===
# 기준선: 시즌20 직전 데이터 (baseline_date 포함 7일간)
# 현재: 최신 데이터 (latest_date 포함 7일간)
change_query = """
WITH baseline_data AS (
    SELECT
        hero_name,
        hero_role,
        AVG(pick_rate) as pick_rate,
        AVG(win_rate) as win_rate,
        AVG(pick_rate) * 0.7 + AVG(win_rate) * 0.3 as meta_index
    FROM hero_rates_global
    WHERE region = 'Asia'
      AND input = 'PC'
      AND game_mode = '1'
      AND tier IN ('Diamond', 'Master', 'Grandmaster')
      AND map = 'all-maps'
      AND pick_rate IS NOT NULL
      AND win_rate IS NOT NULL
      AND crawled_at::DATE >= ?::DATE - INTERVAL '7 days'
      AND crawled_at::DATE <= ?::DATE
    GROUP BY hero_name, hero_role
),
current_data AS (
    SELECT
        hero_name,
        hero_role,
        AVG(pick_rate) as pick_rate,
        AVG(win_rate) as win_rate,
        AVG(pick_rate) * 0.7 + AVG(win_rate) * 0.3 as meta_index
    FROM hero_rates_global
    WHERE region = 'Asia'
      AND input = 'PC'
      AND game_mode = '1'
      AND tier IN ('Diamond', 'Master', 'Grandmaster')
      AND map = 'all-maps'
      AND pick_rate IS NOT NULL
      AND win_rate IS NOT NULL
      AND crawled_at::DATE >= ?::DATE - INTERVAL '7 days'
    GROUP BY hero_name, hero_role
)
SELECT
    c.hero_name,
    c.hero_role,
    ROUND(b.meta_index, 2) as old_meta_index,
    ROUND(c.meta_index, 2) as new_meta_index,
    ROUND(c.meta_index - b.meta_index, 2) as meta_change,
    ROUND(b.pick_rate, 2) as old_pick_rate,
    ROUND(c.pick_rate, 2) as new_pick_rate,
    ROUND(c.pick_rate - b.pick_rate, 2) as pick_change,
    ROUND(b.win_rate, 2) as old_win_rate,
    ROUND(c.win_rate, 2) as new_win_rate,
    ROUND(c.win_rate - b.win_rate, 2) as win_change
FROM current_data c
JOIN baseline_data b ON c.hero_name = b.hero_name
ORDER BY meta_change DESC
"""

df = conn.execute(change_query, [baseline_date, baseline_date, latest_date]).fetchdf()

# 전체 평균 변화량
avg_meta_change = df['meta_change'].mean()
avg_pick_change = df['pick_change'].mean()
avg_win_change = df['win_change'].mean()

print(f"\n전체 평균 메타지수 변화: {avg_meta_change:.2f}")
print(f"비교 영웅 수: {len(df)}명 (신규 영웅은 기준선 데이터 없어 제외)\n")

# 역할군별 TOP 3
top_tanks = df[df['hero_role'] == 'TANK'].nlargest(3, 'meta_change')
top_damage = df[df['hero_role'] == 'DAMAGE'].nlargest(3, 'meta_change')
top_support = df[df['hero_role'] == 'SUPPORT'].nlargest(3, 'meta_change')

top9 = pd.concat([top_tanks, top_damage, top_support]).sort_values('meta_change', ascending=False)

print("=== TOP 9 떡상 영웅 (고티어) ===")
for i, row in enumerate(top9.itertuples(), 1):
    print(f"  {i}. {row.hero_name} ({row.hero_role}) | 메타변화: {row.meta_change:+.2f} | 픽률: {row.old_pick_rate:.1f}→{row.new_pick_rate:.1f} | 승률: {row.old_win_rate:.1f}→{row.new_win_rate:.1f}")

# === 영웅 이름 한글화 ===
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

def hex_to_rgb(hex_color):
    hex_color = hex_color.lstrip('#')
    return ','.join(str(int(hex_color[i:i+2], 16)) for i in (0, 2, 4))

def load_icon_base64(hero_en):
    icon_file = hero_icon_files.get(hero_en)
    if not icon_file:
        return None
    icon_path = Path(f'docs/hero/{icon_file}')
    if not icon_path.exists():
        return None
    with open(icon_path, 'rb') as f:
        data = f.read()
    ext = icon_path.suffix.lower()
    mime = 'image/webp' if ext == '.webp' else 'image/png'
    return f'data:{mime};base64,{base64.b64encode(data).decode()}'

def get_daily_data(hero_en):
    hero_daily = daily_df[daily_df['hero_name'] == hero_en].sort_values('date')
    dates = hero_daily['date'].dt.strftime('%m/%d').tolist()
    pick_rates = hero_daily['pick_rate'].round(2).tolist()
    win_rates = hero_daily['win_rate'].round(2).tolist()
    meta_indices = hero_daily['meta_index'].round(2).tolist()
    return {
        'dates': dates,
        'pickRates': pick_rates,
        'winRates': win_rates,
        'metaIndices': meta_indices
    }

# === 히어로 데이터 구성 ===
heroes_data = []
for i, row in enumerate(top9.itertuples(), 1):
    hero_en = row.hero_name
    hero_kr = hero_name_kr.get(hero_en, hero_en)
    color = hero_colors.get(hero_en, '#888888')
    icon_b64 = load_icon_base64(hero_en)
    daily_data = get_daily_data(hero_en)

    heroes_data.append({
        'rank': i,
        'name': hero_kr,
        'nameEn': hero_en,
        'role': row.hero_role,
        'oldMeta': float(row.old_meta_index),
        'newMeta': float(row.new_meta_index),
        'metaChange': float(row.meta_change),
        'oldPick': float(row.old_pick_rate),
        'newPick': float(row.new_pick_rate),
        'pickChange': float(row.pick_change),
        'oldWin': float(row.old_win_rate),
        'newWin': float(row.new_win_rate),
        'winChange': float(row.win_change),
        'color': color,
        'colorRgb': hex_to_rgb(color),
        'icon': icon_b64 or '',
        'daily': daily_data
    })

heroes_js = json.dumps(heroes_data, ensure_ascii=False)

date_range_str = f"{baseline_date.strftime('%Y.%m.%d')} → {latest_date.strftime('%Y.%m.%d')}"
graph_range_str = f"{three_months_ago.strftime('%Y.%m.%d')} ~ {latest_date.strftime('%Y.%m.%d')}"

# 시즌20 시작 시점의 그래프 인덱스 계산 (일별 데이터에서)
# baseline_date 이후 첫 번째 데이터 포인트를 찾아서 annotation 표시
sample_hero = top9.iloc[0].hero_name
sample_daily = daily_df[daily_df['hero_name'] == sample_hero].sort_values('date')
s20_marker_index = len(sample_daily[sample_daily['date'] <= pd.Timestamp(baseline_date)])

html_content = f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>시즌 20 떡상 명단 TOP9</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            background: #0a0a0f;
            font-family: 'Malgun Gothic', sans-serif;
            color: #fff;
            min-height: 100vh;
            padding: 20px;
        }}
        .container {{
            max-width: 1000px;
            margin: 0 auto;
        }}
        .header {{
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
            padding: 25px 30px;
            border-radius: 16px 16px 0 0;
            text-align: center;
            border-bottom: 3px solid #e94560;
        }}
        .header h1 {{
            font-size: 32px;
            font-weight: 900;
            background: linear-gradient(90deg, #e94560, #ff6b6b);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
            margin-bottom: 8px;
        }}
        .header .subtitle {{
            color: #aaa;
            font-size: 14px;
            margin-bottom: 5px;
        }}
        .header .date-range {{
            display: inline-block;
            background: rgba(233, 69, 96, 0.2);
            color: #e94560;
            padding: 6px 16px;
            border-radius: 20px;
            font-size: 13px;
            font-weight: 600;
            margin-top: 8px;
        }}
        .header .region-info {{
            color: #666;
            font-size: 12px;
            margin-top: 8px;
        }}
        .table {{
            background: #12121a;
            border-radius: 0 0 16px 16px;
            overflow: hidden;
        }}
        .row {{
            display: grid;
            grid-template-columns: 50px 36px 60px 1fr 140px 140px 130px;
            align-items: center;
            padding: 14px 20px;
            border-bottom: 1px solid #1a1a2e;
            transition: all 0.3s ease;
            cursor: pointer;
            position: relative;
            gap: 10px;
        }}
        .row:hover {{
            background: #1a1a2e;
            transform: translateX(5px);
        }}
        .row:nth-child(odd) {{ background: #0f0f17; }}
        .row:nth-child(even) {{ background: #12121a; }}
        .row:nth-child(odd):hover, .row:nth-child(even):hover {{ background: #1a1a2e; }}
        .row.baseline {{
            background: linear-gradient(90deg, rgba(100,100,100,0.1) 0%, rgba(100,100,100,0.05) 100%);
            border: 1px dashed #444;
            cursor: default;
        }}
        .row.baseline:hover {{
            background: linear-gradient(90deg, rgba(100,100,100,0.1) 0%, rgba(100,100,100,0.05) 100%);
            transform: none;
        }}
        .color-bar {{
            position: absolute;
            left: 0;
            top: 0;
            bottom: 0;
            width: 5px;
        }}
        .rank {{
            font-size: 22px;
            font-weight: 900;
            color: #e94560;
            text-align: center;
        }}
        .rank.baseline-rank {{
            font-size: 14px;
            color: #666;
        }}
        .role-icon {{
            width: 28px;
            height: 28px;
            display: flex;
            align-items: center;
            justify-content: center;
        }}
        .role-icon svg {{
            width: 22px;
            height: 22px;
        }}
        .hero-icon {{
            width: 50px;
            height: 50px;
            border-radius: 10px;
            border: 2px solid #333;
            object-fit: cover;
        }}
        .hero-info {{
            min-width: 0;
        }}
        .hero-name {{
            font-size: 17px;
            font-weight: 700;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }}
        .hero-role-text {{
            font-size: 11px;
            color: #666;
            margin-top: 2px;
        }}
        .stat-box {{
            text-align: center;
        }}
        .stat-label {{
            font-size: 10px;
            color: #555;
            margin-bottom: 4px;
        }}
        .stat-values {{
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
        }}
        .stat-old {{
            font-size: 13px;
            color: #666;
            text-decoration: line-through;
        }}
        .stat-arrow {{
            color: #555;
            font-size: 10px;
        }}
        .stat-new {{
            font-size: 15px;
            font-weight: 700;
            color: #fff;
        }}
        .stat-change {{
            font-size: 11px;
            margin-top: 3px;
        }}
        .positive {{ color: #4ade80; }}
        .negative {{ color: #f87171; }}
        .neutral {{ color: #888; }}
        .meta-change {{
            text-align: right;
        }}
        .meta-change .big {{
            font-size: 22px;
            font-weight: 900;
        }}
        .meta-change .big.positive {{ color: #4ade80; }}
        .meta-change .big.negative {{ color: #f87171; }}
        .meta-change .detail {{
            font-size: 11px;
            color: #666;
            margin-top: 2px;
        }}
        .baseline-info {{
            grid-column: 4 / 8;
            text-align: center;
            color: #888;
            font-size: 13px;
        }}
        .baseline-info .label {{
            font-weight: 600;
            color: #aaa;
        }}
        .baseline-info .values {{
            margin-top: 4px;
            font-size: 12px;
            color: #666;
        }}

        /* 툴팁 */
        .tooltip {{
            position: fixed;
            display: none;
            background: #1a1a2e;
            border: 1px solid #333;
            border-radius: 12px;
            padding: 15px;
            z-index: 1000;
            width: 500px;
            box-shadow: 0 10px 40px rgba(0,0,0,0.5);
        }}
        .tooltip.active {{ display: block; }}
        .tooltip-header {{
            display: flex;
            align-items: center;
            margin-bottom: 12px;
            padding-bottom: 10px;
            border-bottom: 1px solid #333;
        }}
        .tooltip-header img {{
            width: 45px;
            height: 45px;
            border-radius: 8px;
            margin-right: 12px;
        }}
        .tooltip-header .info {{
            flex: 1;
        }}
        .tooltip-header .name {{
            font-size: 18px;
            font-weight: 700;
        }}
        .tooltip-header .role {{
            color: #888;
            font-size: 12px;
        }}
        .tooltip-header .period {{
            font-size: 11px;
            color: #e94560;
            background: rgba(233,69,96,0.15);
            padding: 3px 8px;
            border-radius: 10px;
        }}
        .chart-container {{
            height: 180px;
            position: relative;
        }}
        .tooltip-stats {{
            display: flex;
            justify-content: space-around;
            margin-top: 12px;
            padding-top: 12px;
            border-top: 1px solid #333;
        }}
        .tooltip-stat {{
            text-align: center;
        }}
        .tooltip-stat .label {{
            font-size: 11px;
            color: #888;
        }}
        .tooltip-stat .value {{
            font-size: 16px;
            font-weight: 700;
            margin-top: 2px;
        }}

        .controls {{
            margin-top: 20px;
            text-align: center;
        }}
        .controls button {{
            background: rgba(233, 69, 96, 0.15);
            border: 1px solid #e94560;
            color: #e94560;
            padding: 12px 28px;
            border-radius: 8px;
            cursor: pointer;
            font-size: 14px;
            font-weight: 600;
            margin: 0 5px;
            transition: all 0.3s;
        }}
        .controls button:hover {{
            background: #e94560;
            color: #fff;
        }}

        .legend {{
            display: flex;
            justify-content: center;
            gap: 20px;
            margin-top: 15px;
            padding: 10px;
            background: rgba(255,255,255,0.03);
            border-radius: 8px;
        }}
        .legend-item {{
            display: flex;
            align-items: center;
            gap: 6px;
            font-size: 12px;
            color: #888;
        }}
        .legend-item svg {{
            width: 18px;
            height: 18px;
        }}
    </style>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/chartjs-plugin-annotation"></script>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>시즌 20 떡상 명단 TOP 9</h1>
            <div class="subtitle">시즌 20 개막 전후 메타지수 상승폭이 가장 큰 영웅 (역할군별 3명)</div>
            <div class="date-range">{date_range_str}</div>
            <div class="region-info">아시아 서버 · PC · 경쟁전 · 고티어 (다이아~그마)</div>
        </div>
        <div class="table" id="heroTable"></div>
        <div class="legend">
            <div class="legend-item">
                <svg viewBox="0 0 100 100" fill="#E25555"><rect x="15" y="10" width="18" height="65" rx="3"/><polygon points="24,5 15,20 33,20"/><rect x="41" y="10" width="18" height="65" rx="3"/><polygon points="50,5 41,20 59,20"/><rect x="67" y="10" width="18" height="65" rx="3"/><polygon points="76,5 67,20 85,20"/><rect x="15" y="80" width="18" height="15" rx="2"/><rect x="41" y="80" width="18" height="15" rx="2"/><rect x="67" y="80" width="18" height="15" rx="2"/></svg>
                <span>딜러</span>
            </div>
            <div class="legend-item">
                <svg viewBox="0 0 100 100" fill="#5A8FD4"><path d="M50 5 C20 5 5 25 5 50 C5 75 25 95 50 95 C75 95 95 75 95 50 C95 25 80 5 50 5" /></svg>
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
            <div class="period">3개월 추이 (고티어)</div>
        </div>
        <div class="chart-container">
            <canvas id="tooltipChart"></canvas>
        </div>
        <div class="tooltip-stats">
            <div class="tooltip-stat">
                <div class="label">픽률 변화</div>
                <div class="value" id="tooltipPick"></div>
            </div>
            <div class="tooltip-stat">
                <div class="label">승률 변화</div>
                <div class="value" id="tooltipWin"></div>
            </div>
            <div class="tooltip-stat">
                <div class="label">메타지수 변화</div>
                <div class="value" id="tooltipMeta"></div>
            </div>
        </div>
    </div>

    <div class="controls">
        <button id="playBtn">애니메이션 재생</button>
        <button id="resetBtn">처음부터</button>
    </div>

    <script>
    (function() {{
        const heroes = {heroes_js};
        const avgMetaChange = {avg_meta_change:.2f};
        const avgPickChange = {avg_pick_change:.2f};
        const avgWinChange = {avg_win_change:.2f};
        const s20MarkerIndex = {s20_marker_index};

        const roleIcons = {{
            'DAMAGE': '<svg viewBox="0 0 100 100" fill="#E25555"><rect x="15" y="10" width="18" height="65" rx="3"/><polygon points="24,5 15,20 33,20"/><rect x="41" y="10" width="18" height="65" rx="3"/><polygon points="50,5 41,20 59,20"/><rect x="67" y="10" width="18" height="65" rx="3"/><polygon points="76,5 67,20 85,20"/><rect x="15" y="80" width="18" height="15" rx="2"/><rect x="41" y="80" width="18" height="15" rx="2"/><rect x="67" y="80" width="18" height="15" rx="2"/></svg>',
            'TANK': '<svg viewBox="0 0 100 100" fill="#5A8FD4"><path d="M50 5 C20 5 5 25 5 50 C5 75 25 95 50 95 C75 95 95 75 95 50 C95 25 80 5 50 5" /></svg>',
            'SUPPORT': '<svg viewBox="0 0 100 100" fill="#5AD45A"><rect x="35" y="10" width="30" height="80" rx="8"/><rect x="10" y="35" width="80" height="30" rx="8"/></svg>'
        }};

        const roleNames = {{
            'TANK': '탱커',
            'DAMAGE': '딜러',
            'SUPPORT': '서포터'
        }};

        const table = document.getElementById('heroTable');
        let chart = null;

        function formatChange(val, showSign = true) {{
            if (val > 0) return `<span class="positive">${{showSign ? '+' : ''}}${{val.toFixed(2)}}</span>`;
            if (val < 0) return `<span class="negative">${{val.toFixed(2)}}</span>`;
            return `<span class="neutral">-</span>`;
        }}

        function createHeroRow(hero, index) {{
            const row = document.createElement('div');
            row.className = 'row';
            row.dataset.index = index;
            const changeClass = hero.metaChange >= 0 ? 'positive' : 'negative';
            const changeSign = hero.metaChange >= 0 ? '+' : '';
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
                    <div class="stat-label">픽률</div>
                    <div class="stat-values">
                        <span class="stat-old">${{hero.oldPick.toFixed(1)}}%</span>
                        <span class="stat-arrow">→</span>
                        <span class="stat-new">${{hero.newPick.toFixed(1)}}%</span>
                    </div>
                    <div class="stat-change">${{formatChange(hero.pickChange)}}</div>
                </div>
                <div class="stat-box">
                    <div class="stat-label">승률</div>
                    <div class="stat-values">
                        <span class="stat-old">${{hero.oldWin.toFixed(1)}}%</span>
                        <span class="stat-arrow">→</span>
                        <span class="stat-new">${{hero.newWin.toFixed(1)}}%</span>
                    </div>
                    <div class="stat-change">${{formatChange(hero.winChange)}}</div>
                </div>
                <div class="meta-change">
                    <div class="big ${{changeClass}}">${{changeSign}}${{hero.metaChange.toFixed(2)}}</div>
                    <div class="detail">${{hero.oldMeta.toFixed(1)}} → ${{hero.newMeta.toFixed(1)}}</div>
                </div>
            `;
            return row;
        }}

        function createBaselineRow() {{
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
                    <div class="label">전체 영웅 평균 변화량 (기준선)</div>
                    <div class="values">
                        메타지수 ${{formatChange(avgMetaChange)}} |
                        픽률 ${{formatChange(avgPickChange)}} |
                        승률 ${{formatChange(avgWinChange)}}
                    </div>
                </div>
            `;
            return row;
        }}

        function renderTable() {{
            table.innerHTML = '';
            heroes.forEach((hero, i) => {{
                table.appendChild(createHeroRow(hero, i));
            }});
            table.appendChild(createBaselineRow());
        }}

        // 툴팁
        const tooltip = document.getElementById('tooltip');
        let tooltipTimeout;

        function showTooltip(e, hero) {{
            clearTimeout(tooltipTimeout);

            document.getElementById('tooltipIcon').src = hero.icon;
            document.getElementById('tooltipName').textContent = hero.name;
            document.getElementById('tooltipRole').textContent = roleNames[hero.role];
            document.getElementById('tooltipPick').innerHTML = formatChange(hero.pickChange);
            document.getElementById('tooltipWin').innerHTML = formatChange(hero.winChange);
            document.getElementById('tooltipMeta').innerHTML = formatChange(hero.metaChange);

            if (chart) chart.destroy();
            const ctx = document.getElementById('tooltipChart').getContext('2d');

            chart = new Chart(ctx, {{
                type: 'line',
                data: {{
                    labels: hero.daily.dates,
                    datasets: [
                        {{
                            label: '픽률',
                            data: hero.daily.pickRates,
                            borderColor: '#3498db',
                            backgroundColor: 'rgba(52, 152, 219, 0.1)',
                            fill: true,
                            tension: 0.3,
                            yAxisID: 'y',
                            pointRadius: 0,
                            borderWidth: 2
                        }},
                        {{
                            label: '승률',
                            data: hero.daily.winRates,
                            borderColor: '#e74c3c',
                            backgroundColor: 'rgba(231, 76, 60, 0.1)',
                            fill: true,
                            tension: 0.3,
                            yAxisID: 'y1',
                            pointRadius: 0,
                            borderWidth: 2
                        }}
                    ]
                }},
                options: {{
                    responsive: true,
                    maintainAspectRatio: false,
                    interaction: {{ mode: 'index', intersect: false }},
                    plugins: {{
                        legend: {{
                            position: 'top',
                            labels: {{ color: '#888', font: {{ size: 10 }}, boxWidth: 12 }}
                        }},
                        annotation: {{
                            annotations: {{
                                s20Line: {{
                                    type: 'line',
                                    xMin: s20MarkerIndex,
                                    xMax: s20MarkerIndex,
                                    borderColor: 'rgba(233, 69, 96, 0.6)',
                                    borderWidth: 2,
                                    borderDash: [5, 5],
                                    label: {{
                                        display: true,
                                        content: 'S20 개막',
                                        position: 'start',
                                        backgroundColor: 'rgba(233, 69, 96, 0.8)',
                                        color: '#fff',
                                        font: {{ size: 9 }}
                                    }}
                                }}
                            }}
                        }}
                    }},
                    scales: {{
                        x: {{
                            ticks: {{ color: '#555', font: {{ size: 8 }}, maxRotation: 0, maxTicksLimit: 10 }},
                            grid: {{ color: 'rgba(255,255,255,0.03)' }}
                        }},
                        y: {{
                            type: 'linear',
                            position: 'left',
                            title: {{ display: true, text: '픽률%', color: '#3498db', font: {{ size: 9 }} }},
                            ticks: {{ color: '#3498db', font: {{ size: 8 }} }},
                            grid: {{ color: 'rgba(255,255,255,0.03)' }}
                        }},
                        y1: {{
                            type: 'linear',
                            position: 'right',
                            title: {{ display: true, text: '승률%', color: '#e74c3c', font: {{ size: 9 }} }},
                            ticks: {{ color: '#e74c3c', font: {{ size: 8 }} }},
                            grid: {{ drawOnChartArea: false }}
                        }}
                    }}
                }}
            }});

            const rect = e.target.closest('.row').getBoundingClientRect();
            let left = rect.right + 15;
            let top = rect.top - 80;

            if (left + 520 > window.innerWidth) left = rect.left - 520;
            if (top < 10) top = 10;
            if (top + 380 > window.innerHeight) top = window.innerHeight - 390;

            tooltip.style.left = left + 'px';
            tooltip.style.top = top + 'px';
            tooltip.classList.add('active');
        }}

        function hideTooltip() {{
            tooltipTimeout = setTimeout(() => tooltip.classList.remove('active'), 150);
        }}

        table.addEventListener('mouseover', (e) => {{
            const row = e.target.closest('.row:not(.baseline)');
            if (row && row.dataset.index !== undefined) {{
                showTooltip(e, heroes[parseInt(row.dataset.index)]);
            }}
        }});

        table.addEventListener('mouseout', (e) => {{
            if (e.target.closest('.row')) hideTooltip();
        }});

        tooltip.addEventListener('mouseover', () => clearTimeout(tooltipTimeout));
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
                    const row = createHeroRow(hero, i);
                    row.style.opacity = '0';
                    row.style.transform = 'translateY(-15px)';
                    table.appendChild(row);

                    requestAnimationFrame(() => {{
                        row.style.transition = 'all 0.4s cubic-bezier(0.4, 0, 0.2, 1)';
                        row.style.opacity = '1';
                        row.style.transform = 'translateY(0)';
                    }});
                }}, i * 250);
            }});

            setTimeout(() => {{
                const baseline = createBaselineRow();
                baseline.style.opacity = '0';
                table.appendChild(baseline);
                requestAnimationFrame(() => {{
                    baseline.style.transition = 'all 0.5s ease';
                    baseline.style.opacity = '1';
                }});
                animating = false;
                document.getElementById('playBtn').textContent = '애니메이션 재생';
            }}, heroes.length * 250 + 300);
        }});

        document.getElementById('resetBtn').addEventListener('click', function() {{
            animating = false;
            document.getElementById('playBtn').textContent = '애니메이션 재생';
            renderTable();
        }});

        renderTable();
    }})();
    </script>
</body>
</html>
'''

with open('workspace/rising_top9_s20.html', 'w', encoding='utf-8') as f:
    f.write(html_content)

print(f"\nHTML 파일 저장 완료: workspace/rising_top9_s20.html")

import os
import sys
sys.stdout.reconfigure(encoding='utf-8')

import deltalake
import duckdb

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

# 1. 사용 가능한 tier 값 확인
print("=== 사용 가능한 tier 값 ===")
tiers = conn.execute("""
    SELECT DISTINCT tier
    FROM hero_rates_global
    WHERE region = 'Asia'
    ORDER BY tier
""").fetchall()
for t in tiers:
    print(f"  {t[0]}")

# 2. 최근 날짜 범위 확인
print("\n=== 날짜 범위 ===")
dates = conn.execute("""
    SELECT
        MIN(crawled_at::DATE) as min_date,
        MAX(crawled_at::DATE) as max_date
    FROM hero_rates_global
    WHERE region = 'Asia'
""").fetchone()
print(f"  전체: {dates[0]} ~ {dates[1]}")

# 3. 최근 2개월간 날짜별 데이터 분포 (시즌 전환 시점 파악)
print("\n=== 최근 2개월 날짜별 데이터 수 (tier별) ===")
dist = conn.execute("""
    SELECT
        crawled_at::DATE as date,
        tier,
        COUNT(*) as cnt
    FROM hero_rates_global
    WHERE region = 'Asia'
      AND input = 'PC'
      AND game_mode = '1'
      AND map = 'all-maps'
      AND crawled_at::DATE >= (SELECT MAX(crawled_at::DATE) - INTERVAL '60 days' FROM hero_rates_global WHERE region = 'Asia')
    GROUP BY date, tier
    ORDER BY date, tier
""").fetchall()

# 날짜별 고유 티어 표시
current_date = None
for row in dist:
    date, tier, cnt = row
    if date != current_date:
        if current_date is not None:
            print()
        print(f"  {date}:", end="")
        current_date = date
    print(f" {tier}({cnt})", end="")
print()

# 4. 고티어(Diamond, Master, Grandmaster) 데이터 최근 확인
print("\n=== 고티어 데이터 존재 여부 (최근 7일) ===")
high_tier = conn.execute("""
    SELECT
        tier,
        COUNT(DISTINCT hero_name) as hero_count,
        COUNT(*) as total_rows,
        MIN(crawled_at::DATE) as min_date,
        MAX(crawled_at::DATE) as max_date
    FROM hero_rates_global
    WHERE region = 'Asia'
      AND input = 'PC'
      AND game_mode = '1'
      AND map = 'all-maps'
      AND tier IN ('Diamond', 'Master', 'Grandmaster')
      AND crawled_at::DATE >= (SELECT MAX(crawled_at::DATE) - INTERVAL '7 days' FROM hero_rates_global WHERE region = 'Asia')
    GROUP BY tier
    ORDER BY tier
""").fetchall()
for row in high_tier:
    print(f"  {row[0]}: {row[1]}영웅, {row[2]}행, {row[3]}~{row[4]}")

# 5. 영웅 수 확인
print("\n=== 전체 영웅 수 ===")
hero_count = conn.execute("""
    SELECT COUNT(DISTINCT hero_name)
    FROM hero_rates_global
    WHERE region = 'Asia'
      AND input = 'PC'
      AND game_mode = '1'
      AND map = 'all-maps'
      AND crawled_at::DATE >= (SELECT MAX(crawled_at::DATE) - INTERVAL '7 days' FROM hero_rates_global WHERE region = 'Asia')
""").fetchone()
print(f"  {hero_count[0]}명")

# 6. 신규 영웅 확인
print("\n=== 신규 영웅 데이터 확인 ===")
new_heroes = conn.execute("""
    SELECT hero_name, hero_role,
           MIN(crawled_at::DATE) as first_seen,
           MAX(crawled_at::DATE) as last_seen,
           COUNT(*) as data_count
    FROM hero_rates_global
    WHERE region = 'Asia'
      AND input = 'PC'
      AND game_mode = '1'
      AND tier = 'All'
      AND map = 'all-maps'
      AND hero_name IN ('Emre', 'Anran', 'Mizuki', 'Jetpack Cat', 'Domina')
    GROUP BY hero_name, hero_role
    ORDER BY first_seen
""").fetchall()
for row in new_heroes:
    print(f"  {row[0]} ({row[1]}): {row[2]} ~ {row[3]}, {row[4]}행")

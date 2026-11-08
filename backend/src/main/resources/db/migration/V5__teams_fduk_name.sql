-- 적용된 마이그레이션은 수정하지 않는다. 변경은 V6부터 새 파일로
-- 기준: docs/PLAN.md 9절 collect-football-data-uk(팀 이름은 teams 매핑 필요), 10-1절 teams의 출처별 칸
-- football-data.co.uk CSV(E0.csv)의 HomeTeam·AwayTeam 표기. 2026/27 20팀, 2026-11-08 받은 CSV의 이름 그대로

ALTER TABLE teams ADD COLUMN fduk_name varchar(50) UNIQUE;

UPDATE teams SET fduk_name = v.fduk_name
FROM (VALUES
    (1044, 'Bournemouth'),
    (57, 'Arsenal'),
    (58, 'Aston Villa'),
    (402, 'Brentford'),
    (397, 'Brighton'),
    (61, 'Chelsea'),
    (1076, 'Coventry'),
    (354, 'Crystal Palace'),
    (62, 'Everton'),
    (63, 'Fulham'),
    (322, 'Hull'),
    (349, 'Ipswich'),
    (341, 'Leeds'),
    (64, 'Liverpool'),
    (65, 'Man City'),
    (66, 'Man United'),
    (67, 'Newcastle'),
    (351, 'Nott''m Forest'),
    (71, 'Sunderland'),
    (73, 'Tottenham')
) AS v (team_id, fduk_name)
WHERE teams.team_id = v.team_id;

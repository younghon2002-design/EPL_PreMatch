-- 팀 시즌 기록 응답 시간 측정용 한 시즌 크기 가짜 데이터 (시즌 2031). TeamSeasonStatsTimingTests만 쓴다. 실제 기록 아님.
-- 20팀이 홈·원정 한 번씩 380경기(모두 FINISHED, 경기마다 두 팀 통계 16항목), 팀-경기마다 평점 14행(1만 640행).
-- 아스널(57)의 평점 선수 14명은 짝(apifootball_id)과 경기 기록이 있어 top 계산도 돈다. 여러 번 실행해도 된다.
-- id: 경기 996000~996399, 선수 99961~99974, API 선수 97xxxx (team-season-seed.sql과 겹치지 않는다)

INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, home_score, away_score)
SELECT 996000 + (h.i - 1) * 20 + (a.i - 1), 2031, ((h.i + a.i) % 38) + 1,
       timestamptz '2031-08-01 14:00:00+00' + ((h.i - 1) * 20 + (a.i - 1)) * interval '15 hours',
       h.team_id, a.team_id, 'FINISHED', (h.i + a.i) % 4, (h.i * 3 + a.i) % 3
FROM (SELECT team_id, row_number() OVER (ORDER BY team_id) AS i FROM teams) h
JOIN (SELECT team_id, row_number() OVER (ORDER BY team_id) AS i FROM teams) a ON h.team_id <> a.team_id
ON CONFLICT (match_id) DO NOTHING;

INSERT INTO match_stats (match_id, home_stats, away_stats, fetched_at)
SELECT m.match_id, x.arrs[1], x.arrs[2], m.kickoff_at + interval '3 hours'
FROM matches m
CROSS JOIN LATERAL (
    SELECT array_agg(jsonb_build_array(
        jsonb_build_object('type', 'Shots on Goal', 'value', 2 + (m.match_id + s) % 6),
        jsonb_build_object('type', 'Shots off Goal', 'value', 3 + (m.match_id + s) % 5),
        jsonb_build_object('type', 'Total Shots', 'value', 8 + (m.match_id + s) % 10),
        jsonb_build_object('type', 'Blocked Shots', 'value', (m.match_id + s) % 4),
        jsonb_build_object('type', 'Fouls', 'value', 7 + (m.match_id + s) % 8),
        jsonb_build_object('type', 'Corner Kicks', 'value', 2 + (m.match_id + s) % 7),
        jsonb_build_object('type', 'Offsides', 'value', (m.match_id + s) % 3),
        jsonb_build_object('type', 'Ball Possession', 'value', (40 + (m.match_id + s) % 21) || '%'),
        jsonb_build_object('type', 'Yellow Cards', 'value', CASE WHEN (m.match_id + s) % 5 <> 0 THEN (m.match_id + s) % 4 END),
        jsonb_build_object('type', 'Red Cards', 'value', CASE WHEN (m.match_id + s) % 9 = 0 THEN 1 END),
        jsonb_build_object('type', 'Goalkeeper Saves', 'value', 1 + (m.match_id + s) % 5),
        jsonb_build_object('type', 'Total passes', 'value', 350 + (m.match_id + s) % 200),
        jsonb_build_object('type', 'Passes accurate', 'value', (350 + (m.match_id + s) % 200) * 4 / 5),
        jsonb_build_object('type', 'Passes %', 'value', '80%'),
        jsonb_build_object('type', 'expected_goals', 'value', to_char(0.3 + ((m.match_id + s) % 25) / 10.0, 'FM0.00')),
        jsonb_build_object('type', 'goals_prevented', 'value', '0.10')
    ) ORDER BY s) AS arrs
    FROM generate_series(0, 1) AS s
) x
WHERE m.season = 2031
ON CONFLICT (match_id) DO NOTHING;

INSERT INTO match_player_ratings (match_id, apifootball_player_id, team_id, apifootball_name, minutes, rating, fetched_at)
SELECT m.match_id, 970000 + t.i * 100 + k, t.team_id, 'Timing ' || t.i || '-' || k, 90,
       6 + ((m.match_id + k) % 30) / 10.0, m.kickoff_at + interval '3 hours'
FROM matches m
JOIN (SELECT team_id, row_number() OVER (ORDER BY team_id) AS i FROM teams) t
  ON t.team_id IN (m.home_team_id, m.away_team_id)
CROSS JOIN generate_series(1, 14) AS k
WHERE m.season = 2031
ON CONFLICT (match_id, apifootball_player_id) DO NOTHING;

INSERT INTO players (player_id, team_id, web_name, position, status, minutes, apifootball_id)
SELECT 99960 + k, 57, 'Timing' || k, 'MID', 'a', 3420, 970000 + t.i * 100 + k
FROM (SELECT team_id, row_number() OVER (ORDER BY team_id) AS i FROM teams) t
CROSS JOIN generate_series(1, 14) AS k
WHERE t.team_id = 57
ON CONFLICT (player_id) DO NOTHING;

INSERT INTO player_match_stats (player_id, match_id, team_id, started, minutes)
SELECT p.player_id, m.match_id, 57, true, 90
FROM players p JOIN matches m ON m.season = 2031 AND 57 IN (m.home_team_id, m.away_team_id)
WHERE p.player_id BETWEEN 99961 AND 99974
ON CONFLICT (player_id, match_id) DO NOTHING;

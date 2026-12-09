-- 팀 시즌 기록 API(GET /api/teams/{id}/season-stats) 운영 확인. 읽기만 한다(BEGIN READ ONLY … ROLLBACK).
-- 쓰는 법(infra/runbook.md 1-m): 아래 params 줄의 시즌·팀 id만 바꿔 SSM psql에 붙여 넣고, 행마다 API 응답과 비교한다.
--   goalsFor … cleanSheets 행: value·per_match·rank·league_avg·matches = metrics.<항목>의 value·perMatch·rank·leagueAvg·matches
--   rating 행: value(= per_match) = rating.value, rank·league_avg = rating.rank·leagueAvg, matches = rating.ratedMatches
--   record.* 행: value = record.<필드>, standings = 순위표(/api/standings)의 같은 칸(승점 삭감이 있으면 points만 다르다)
--   rating.unlinkedPlayers 행: 이 팀 평점에 들어갔지만 선수 짝(players.apifootball_id)이 없어 top에 못 들어가는 선수 수(value)와
--     그 평점 행 수(matches)
-- 경기가 없는 항목은 행이 없다(API는 value·perMatch·rank가 null).
-- API 코드와 따로 쓴 SQL이다. 백엔드 테스트(TeamSeasonStatsApiTests)가 이 파일을 테스트 시드에 돌려 API와 같은지 본다.
-- 통계 원본에 숫자로 바꿀 수 없는 문자열이 있으면 이 SQL은 형 변환 오류로 멈춘다(API는 그 값을 빼고 계산한다. 로컬 원본 100경기에는 없었다).
BEGIN READ ONLY;
WITH params AS (SELECT 2026::smallint AS season, 57 AS team_id),
done AS (
    SELECT m.match_id, m.home_team_id, m.away_team_id, m.home_score, m.away_score
    FROM matches m JOIN params p ON m.season = p.season
    WHERE m.status IN ('FINISHED', 'AWARDED') AND m.home_score IS NOT NULL AND m.away_score IS NOT NULL
),
side AS (
    SELECT d.match_id, d.home_team_id AS team_id, d.home_score AS gf, d.away_score AS ga,
           s.home_stats AS own, s.away_stats AS opp
    FROM done d LEFT JOIN match_stats s ON s.match_id = d.match_id
    UNION ALL
    SELECT d.match_id, d.away_team_id, d.away_score, d.home_score, s.away_stats, s.home_stats
    FROM done d LEFT JOIN match_stats s ON s.match_id = d.match_id
),
obj AS (
    SELECT side.team_id, side.gf, side.ga,
           (SELECT jsonb_object_agg(e ->> 'type', e -> 'value') FROM jsonb_array_elements(side.own) e
            WHERE e ->> 'type' IS NOT NULL) AS o,
           (SELECT jsonb_object_agg(e ->> 'type', e -> 'value') FROM jsonb_array_elements(side.opp) e
            WHERE e ->> 'type' IS NOT NULL) AS q
    FROM side
),
v AS (
    SELECT obj.team_id, x.metric, x.num, x.den
    FROM obj CROSS JOIN LATERAL (VALUES
        ('goalsFor', obj.gf::numeric, 1::numeric),
        ('goalsAgainst', obj.ga, 1),
        ('xg', (o ->> 'expected_goals')::numeric, 1),
        ('xga', (q ->> 'expected_goals')::numeric, 1),
        ('shots', (o ->> 'Total Shots')::numeric, 1),
        ('shotsOnTarget', (o ->> 'Shots on Goal')::numeric, 1),
        ('shotsAgainst', (q ->> 'Total Shots')::numeric, 1),
        ('possession', replace(o ->> 'Ball Possession', '%', '')::numeric, 1),
        ('passAccuracy', (o ->> 'Passes accurate')::numeric, (o ->> 'Total passes')::numeric),
        ('corners', (o ->> 'Corner Kicks')::numeric, 1),
        ('fouls', (o ->> 'Fouls')::numeric, 1),
        ('yellowCards', CASE WHEN o -> 'Yellow Cards' IS NOT NULL THEN coalesce((o ->> 'Yellow Cards')::numeric, 0) END, 1),
        ('redCards', CASE WHEN o -> 'Red Cards' IS NOT NULL THEN coalesce((o ->> 'Red Cards')::numeric, 0) END, 1),
        ('cleanSheets', CASE WHEN obj.ga = 0 THEN 1 ELSE 0 END, 1)
    ) AS x (metric, num, den)
    WHERE x.num IS NOT NULL AND x.den > 0
),
t AS (
    SELECT team_id, metric, count(*) AS matches, sum(num) AS total,
           CASE WHEN metric IN ('possession', 'passAccuracy') THEN 1 ELSE 2 END AS dp,
           CASE metric WHEN 'passAccuracy' THEN 100 * sum(num) / sum(den)
                       WHEN 'possession' THEN avg(num)
                       ELSE sum(num) / count(*) END AS exact
    FROM v GROUP BY team_id, metric
),
shown AS (SELECT t.*, round(exact, dp) AS per_match FROM t),
ranked AS (
    SELECT shown.*,
           rank() OVER (PARTITION BY metric ORDER BY CASE WHEN metric IN
               ('goalsAgainst', 'xga', 'shotsAgainst', 'fouls', 'yellowCards', 'redCards') THEN per_match ELSE -per_match END) AS rnk,
           round(avg(per_match) OVER (PARTITION BY metric), dp) AS league_avg
    FROM shown
),
rm AS (
    SELECT r.team_id, r.match_id, avg(r.rating) AS match_avg
    FROM current_match_player_ratings r JOIN done d ON d.match_id = r.match_id
    WHERE r.rating IS NOT NULL
    GROUP BY r.team_id, r.match_id
),
rt AS (SELECT team_id, count(*) AS matches, round(avg(match_avg), 2) AS per_match FROM rm GROUP BY team_id),
rr AS (SELECT rt.*, rank() OVER (ORDER BY per_match DESC) AS rnk, round(avg(per_match) OVER (), 2) AS league_avg FROM rt),
rec AS (
    SELECT count(*) AS played, count(*) FILTER (WHERE gf > ga) AS won, count(*) FILTER (WHERE gf = ga) AS draw,
           count(*) FILTER (WHERE gf < ga) AS lost
    FROM side JOIN params p ON side.team_id = p.team_id
),
st AS (SELECT s.* FROM standings s JOIN params p ON s.season = p.season AND s.team_id = p.team_id),
unlinked AS (
    SELECT count(DISTINCT r.apifootball_player_id) AS players, count(*) AS rating_rows
    FROM current_match_player_ratings r JOIN done d ON d.match_id = r.match_id JOIN params p ON r.team_id = p.team_id
    WHERE r.rating IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM players pl WHERE pl.apifootball_id = r.apifootball_player_id)
)
SELECT ranked.metric AS item,
       CASE WHEN ranked.metric IN ('possession', 'passAccuracy') THEN ranked.per_match
            WHEN ranked.metric IN ('xg', 'xga') THEN round(ranked.total, 2)
            ELSE round(ranked.total, 0) END AS value,
       ranked.per_match, ranked.rnk AS rank, ranked.league_avg, ranked.matches, NULL::integer AS standings
FROM ranked JOIN params p ON ranked.team_id = p.team_id
UNION ALL
SELECT 'rating', rr.per_match, rr.per_match, rr.rnk, rr.league_avg, rr.matches, NULL
FROM rr JOIN params p ON rr.team_id = p.team_id
UNION ALL
SELECT x.item, x.value, NULL, NULL, NULL, NULL, x.standings
FROM rec CROSS JOIN LATERAL (VALUES
    ('record.played', rec.played, (SELECT played::integer FROM st)),
    ('record.won', rec.won, (SELECT won::integer FROM st)),
    ('record.draw', rec.draw, (SELECT draw::integer FROM st)),
    ('record.lost', rec.lost, (SELECT lost::integer FROM st)),
    ('record.points', 3 * rec.won + rec.draw, (SELECT points::integer FROM st))
) AS x (item, value, standings)
UNION ALL
SELECT 'rating.unlinkedPlayers', unlinked.players, NULL, NULL, NULL, unlinked.rating_rows, NULL FROM unlinked
ORDER BY 1;
ROLLBACK;

-- 개발용 가짜 데이터. 실제 경기·기록 아님
-- 테스트(@Sql)와 로컬 확인에 같이 쓴다. 테스트 폴더에 있어 app.jar와 RDS에는 들어가지 않는다.
-- 여러 번 실행해도 오류·중복이 없도록 모든 INSERT는 이미 있는 행을 건너뛴다.
-- id는 실제 데이터와 겹치지 않게 경기 9900xx, 선수 99xxx를 쓴다. 팀은 V2 시드의 실제 20개 팀.

-- 경기: 10라운드는 끝난 경기(고정 시각), 11·12라운드는 예정 경기(실행 시점 기준 미래)
-- 990001은 KST 2026-11-01 00:30 킥오프(UTC로는 10-31) — KST 날짜 경계 확인용
INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, home_score, away_score)
VALUES
    (990001, 2026, 10, '2026-10-31T15:30:00Z', 57, 397, 'FINISHED', 2, 1),
    (990002, 2026, 10, '2026-10-31T12:30:00Z', 64, 65, 'FINISHED', 1, 1),
    (990003, 2026, 10, '2026-11-01T14:00:00Z', 66, 73, 'FINISHED', 0, 2),
    (990004, 2026, 10, '2026-11-01T16:30:00Z', 61, 62, 'FINISHED', 3, 0),
    (990005, 2026, 11, date_trunc('hour', now()) + interval '2 days', 397, 64, 'TIMED', NULL, NULL),
    (990006, 2026, 11, date_trunc('hour', now()) + interval '3 days', 65, 57, 'TIMED', NULL, NULL),
    (990007, 2026, 11, date_trunc('hour', now()) + interval '3 days 2 hours', 73, 61, 'TIMED', NULL, NULL),
    (990008, 2026, 11, date_trunc('hour', now()) + interval '4 days', 62, 66, 'TIMED', NULL, NULL),
    (990009, 2026, 12, date_trunc('hour', now()) + interval '9 days', 57, 1044, 'TIMED', NULL, NULL),
    (990010, 2026, 12, date_trunc('hour', now()) + interval '9 days 2 hours', 349, 397, 'TIMED', NULL, NULL)
ON CONFLICT (match_id) DO NOTHING;

-- 예측: 예정 경기에 elo-baseline-v1 (합 1). 990005에는 다른 모델 행도 하나 넣어 설정된 모델만 보이는지 확인한다
INSERT INTO predictions (match_id, model_version, p_home, p_draw, p_away, predicted_at)
VALUES
    (990005, 'elo-baseline-v1', 0.3100, 0.2600, 0.4300, now() - interval '1 hour'),
    (990006, 'elo-baseline-v1', 0.4200, 0.2700, 0.3100, now() - interval '1 hour'),
    (990007, 'elo-baseline-v1', 0.3800, 0.2800, 0.3400, now() - interval '1 hour'),
    (990008, 'elo-baseline-v1', 0.2900, 0.2700, 0.4400, now() - interval '1 hour'),
    (990009, 'elo-baseline-v1', 0.6100, 0.2200, 0.1700, now() - interval '1 hour'),
    (990010, 'elo-baseline-v1', 0.3000, 0.2800, 0.4200, now() - interval '1 hour'),
    (990005, 'logreg-v1', 0.3500, 0.2500, 0.4000, now() - interval '1 hour')
ON CONFLICT (match_id, model_version) DO NOTHING;

-- 순위표 20행: played·goal_diff·points는 승무패·득실에서 계산한다
INSERT INTO standings (season, team_id, position, played, won, draw, lost, goals_for, goals_against, goal_diff, points, form)
SELECT 2026, team_id, position, w + d + l, w, d, l, gf, ga, gf - ga, 3 * w + d, form
FROM (VALUES
    (57, 1, 8, 1, 1, 22, 8, 'W,W,D,W,W'),
    (65, 2, 7, 2, 1, 21, 9, 'W,D,W,W,L'),
    (64, 3, 6, 3, 1, 19, 10, 'D,W,W,D,W'),
    (61, 4, 6, 2, 2, 18, 11, 'W,L,W,W,D'),
    (397, 5, 5, 3, 2, 17, 13, 'L,W,D,W,W'),
    (73, 6, 5, 2, 3, 16, 14, 'W,W,L,D,L'),
    (67, 7, 4, 4, 2, 14, 11, 'D,D,W,L,W'),
    (58, 8, 4, 3, 3, 13, 12, 'L,W,D,W,L'),
    (66, 9, 4, 3, 3, 12, 13, 'L,L,W,D,W'),
    (62, 10, 4, 2, 4, 11, 13, 'W,L,L,W,D'),
    (354, 11, 3, 4, 3, 10, 11, 'D,W,D,L,D'),
    (402, 12, 3, 3, 4, 12, 15, 'L,D,W,L,W'),
    (63, 13, 3, 3, 4, 11, 14, 'W,L,D,L,D'),
    (1044, 14, 3, 2, 5, 10, 15, 'L,W,L,D,L'),
    (351, 15, 2, 5, 3, 9, 12, 'D,D,L,W,D'),
    (341, 16, 2, 4, 4, 9, 14, 'L,D,W,L,D'),
    (71, 17, 2, 3, 5, 8, 15, 'L,L,D,W,L'),
    (349, 18, 2, 2, 6, 7, 16, 'L,W,L,L,D'),
    (1076, 19, 1, 4, 5, 8, 17, 'D,L,L,D,L'),
    (322, 20, 1, 3, 6, 6, 18, 'L,L,D,L,L')
) AS v (team_id, position, w, d, l, gf, ga, form)
ON CONFLICT (season, team_id) DO NOTHING;

-- 선수: 아스널·브라이턴은 포지션별 15명, 다른 팀은 몇 명씩. 이름은 가짜다
-- 선수 순위 동률 확인용: Adams(10+2), Carter(6+6), Baker(8+4)는 모두 공격포인트 12
--   → Adams·Carter는 출전 시간 850으로 같아 이름순, Baker는 900분이라 뒤
INSERT INTO players (player_id, team_id, web_name, position, status, news, news_added_at, chance_of_playing_next,
                     minutes, starts, goals, assists)
VALUES
    -- 아스널 (57)
    (99001, 57, 'Holt', 'GKP', 'a', '', NULL, NULL, 900, 10, 0, 0),
    (99002, 57, 'Varga', 'GKP', 'a', '', NULL, NULL, 0, 0, 0, 0),
    (99003, 57, 'Okafor', 'DEF', 'a', '', NULL, NULL, 900, 10, 1, 1),
    (99004, 57, 'Lindqvist', 'DEF', 'a', '', NULL, NULL, 870, 10, 0, 2),
    (99005, 57, 'Moreau', 'DEF', 'i', 'Hamstring injury - Expected back 22 Nov', '2026-11-02T09:00:00Z', 0, 610, 7, 1, 0),
    (99006, 57, 'Tanaka', 'DEF', 'a', '', NULL, NULL, 540, 6, 0, 1),
    (99007, 57, 'Reyes', 'DEF', 'a', '', NULL, NULL, 300, 3, 0, 0),
    (99008, 57, 'Carter', 'MID', 'a', '', NULL, NULL, 850, 10, 6, 6),
    (99009, 57, 'Novak', 'MID', 'd', 'Knock - 75% chance of playing', '2026-11-03T18:30:00Z', 75, 800, 9, 2, 4),
    (99010, 57, 'Brennan', 'MID', 'a', '', NULL, NULL, 720, 8, 1, 3),
    (99011, 57, 'Sato', 'MID', 'a', '', NULL, NULL, 400, 4, 0, 1),
    (99012, 57, 'Duarte', 'MID', 'a', '', NULL, NULL, 150, 1, 0, 0),
    (99013, 57, 'Adams', 'FWD', 'a', '', NULL, NULL, 850, 10, 10, 2),
    (99014, 57, 'Ilic', 'FWD', 'a', '', NULL, NULL, 380, 3, 3, 1),
    (99015, 57, 'Mensah', 'FWD', 'a', '', NULL, NULL, 90, 0, 0, 0),
    -- 브라이턴 (397)
    (99101, 397, 'Vermeer', 'GKP', 'a', '', NULL, NULL, 900, 10, 0, 0),
    (99102, 397, 'Pike', 'GKP', 'a', '', NULL, NULL, 0, 0, 0, 0),
    (99103, 397, 'Haddad', 'DEF', 'a', '', NULL, NULL, 900, 10, 0, 1),
    (99104, 397, 'Kowalski', 'DEF', 'a', '', NULL, NULL, 860, 10, 1, 0),
    (99105, 397, 'Ndiaye', 'DEF', 's', 'Suspended until 9 Nov', '2026-11-01T17:00:00Z', 0, 780, 9, 0, 0),
    (99106, 397, 'Fischer', 'DEF', 'a', '', NULL, NULL, 450, 5, 0, 1),
    (99107, 397, 'Quinn', 'DEF', 'a', '', NULL, NULL, 200, 2, 0, 0),
    (99108, 397, 'Baker', 'MID', 'a', '', NULL, NULL, 900, 10, 8, 4),
    (99109, 397, 'Rossi', 'MID', 'a', '', NULL, NULL, 820, 9, 2, 5),
    (99110, 397, 'Yilmaz', 'MID', 'd', 'Illness - 50% chance of playing', '2026-11-04T10:15:00Z', 50, 610, 7, 1, 2),
    (99111, 397, 'Osei', 'MID', 'a', '', NULL, NULL, 350, 3, 0, 1),
    (99112, 397, 'Park', 'MID', 'a', '', NULL, NULL, 120, 1, 0, 0),
    (99113, 397, 'Lopez', 'FWD', 'i', 'Knee injury - Unknown return date', '2026-10-28T12:00:00Z', 0, 500, 6, 4, 1),
    (99114, 397, 'Hughes', 'FWD', 'a', '', NULL, NULL, 640, 7, 5, 1),
    (99115, 397, 'Kone', 'FWD', 'a', '', NULL, NULL, 210, 1, 1, 0),
    -- 다른 팀 몇 명씩
    (99201, 64, 'Silva', 'FWD', 'a', '', NULL, NULL, 880, 10, 9, 2),
    (99202, 64, 'Evans', 'MID', 'a', '', NULL, NULL, 840, 10, 3, 7),
    (99203, 64, 'Mertens', 'DEF', 'i', 'Ankle injury - Expected back 30 Nov', '2026-11-01T08:00:00Z', 0, 400, 5, 0, 0),
    (99301, 65, 'Berg', 'FWD', 'a', '', NULL, NULL, 860, 10, 8, 3),
    (99302, 65, 'Alvarez', 'MID', 'a', '', NULL, NULL, 800, 9, 4, 5),
    (99303, 65, 'Dubois', 'GKP', 'a', '', NULL, NULL, 900, 10, 0, 0),
    (99401, 61, 'Palmer', 'MID', 'a', '', NULL, NULL, 870, 10, 6, 4),
    (99402, 61, 'Nunez', 'FWD', 'd', 'Groin - 25% chance of playing', '2026-11-04T07:00:00Z', 25, 600, 7, 5, 1),
    (99501, 73, 'Kim', 'FWD', 'a', '', NULL, NULL, 810, 9, 7, 3),
    (99502, 73, 'Walsh', 'DEF', 'a', '', NULL, NULL, 900, 10, 1, 2),
    (99601, 66, 'Hale', 'MID', 'a', '', NULL, NULL, 780, 9, 3, 2),
    (99701, 62, 'Doyle', 'FWD', 'a', '', NULL, NULL, 700, 8, 4, 1)
ON CONFLICT (player_id) DO NOTHING;

-- 뉴스 6건: 두 팀 기사(990001 경기 리뷰) 1건, titleKo가 없는 기사 1건, 리그 전체 기사(team_ids 비어 있음) 1건
-- article_id는 실제 규칙처럼 URL의 SHA-256 해시
INSERT INTO news_articles (article_id, source, team_ids, title, title_ko, summary_src, summary_ko, url, published_at)
SELECT encode(sha256(convert_to(url, 'UTF8')), 'hex'), source, team_ids, title, title_ko, summary_src, summary_ko, url,
       published_at::timestamptz
FROM (VALUES
    ('bbc', '{57,397}'::integer[], 'Arsenal edge Brighton in late thriller', '아스널, 브라이턴에 막판 결승골로 승리',
     'A stoppage-time winner settled a tense London evening.', '추가시간 결승골로 아스널이 브라이턴을 2-1로 꺾었다.',
     'https://example.com/dev/arsenal-brighton-review', '2026-11-01T00:40:00Z'),
    ('sky', '{57}'::integer[], 'Moreau faces three weeks out', '모로, 3주 결장 예상',
     'The defender limped off with a hamstring problem.', '수비수 모로가 햄스트링 부상으로 약 3주간 결장한다.',
     'https://example.com/dev/moreau-injury', '2026-11-02T10:00:00Z'),
    ('athletic', '{57}'::integer[], 'Inside Arsenal''s pressing structure', NULL,
     'How the leaders win the ball back so quickly.', NULL,
     'https://example.com/dev/arsenal-pressing', '2026-11-04T08:00:00Z'),
    ('bbc', '{397}'::integer[], 'Brighton boss backs Lopez to return stronger', '브라이턴 감독 "로페스, 더 강해져 돌아올 것"',
     'The forward is out with a knee injury.', '무릎 부상으로 이탈한 로페스에 대해 감독이 신뢰를 보였다.',
     'https://example.com/dev/lopez-return', '2026-11-03T15:20:00Z'),
    ('sky', '{64}'::integer[], 'Liverpool and Man City share the points', '리버풀과 맨시티, 1-1 무승부',
     'Silva and Berg traded goals at Anfield.', '실바와 베르크가 한 골씩 주고받았다.',
     'https://example.com/dev/liverpool-city', '2026-10-31T14:30:00Z'),
    ('athletic', '{}'::integer[], 'Premier League power rankings: week 10', '프리미어리그 파워 랭킹: 10라운드',
     'Our weekly look at all 20 clubs.', '20개 구단의 이번 주 흐름을 정리했다.',
     'https://example.com/dev/power-rankings-10', '2026-11-05T06:00:00Z')
) AS v (source, team_ids, title, title_ko, summary_src, summary_ko, url, published_at)
ON CONFLICT (article_id) DO NOTHING;

-- 수집 실행 기록: success·failed 섞기. collect-clubelo는 성공 기록이 없어 lastSuccessAt이 null이 된다
INSERT INTO collection_runs (source, started_at, finished_at, status, item_count, error)
SELECT v.source, v.started_at::timestamptz, v.finished_at::timestamptz, v.status, v.item_count, v.error
FROM (VALUES
    ('collect-football-data', '2026-11-04T00:00:00Z', '2026-11-04T00:00:12Z', 'success', 380, NULL),
    ('collect-football-data', '2026-11-05T00:00:00Z', '2026-11-05T00:00:11Z', 'success', 380, NULL),
    ('collect-fpl', '2026-11-04T23:00:00Z', '2026-11-04T23:00:30Z', 'success', 670, NULL),
    ('collect-fpl', '2026-11-05T05:00:00Z', '2026-11-05T05:00:05Z', 'failed', 0, 'HTTP 503 from upstream'),
    ('collect-news', '2026-11-05T04:00:00Z', '2026-11-05T04:01:10Z', 'success', 42, NULL),
    ('collect-news', '2026-11-05T06:00:00Z', '2026-11-05T06:00:20Z', 'failed', 0, 'RSS timeout'),
    ('collect-clubelo', '2026-11-05T01:00:00Z', '2026-11-05T01:00:03Z', 'failed', 0, 'HTTP 502')
) AS v (source, started_at, finished_at, status, item_count, error)
WHERE NOT EXISTS (
    SELECT 1 FROM collection_runs r WHERE r.source = v.source AND r.started_at = v.started_at::timestamptz
);

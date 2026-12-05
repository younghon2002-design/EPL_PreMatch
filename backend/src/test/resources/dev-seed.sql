-- 개발용 가짜 데이터. 실제 경기·기록 아님
-- 테스트(@Sql)와 로컬 확인에 같이 쓴다. 테스트 폴더에 있어 app.jar와 RDS에는 들어가지 않는다.
-- 여러 번 실행해도 오류·중복이 없도록 모든 INSERT는 이미 있는 행을 건너뛴다.
-- id는 실제 데이터와 겹치지 않게 경기 9900xx, 선수 99xxx를 쓴다. 팀은 V2 시드의 실제 20개 팀.

-- 경기: 10라운드는 끝난 경기(고정 시각), 11·12라운드는 예정 경기(실행 시점 기준 미래). 2-2b에서 추가한 경기는 각 행 위 주석 참고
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
    (990010, 2026, 12, date_trunc('hour', now()) + interval '9 days 2 hours', 349, 397, 'TIMED', NULL, NULL),
    -- 2-2b: 연기됐다가 10라운드 뒤에 치른 경기(시즌 주요 선발 계산용). 990012가 아스널의 가장 최근 경기
    (990011, 2026, 7, '2026-11-02T19:30:00Z', 57, 58, 'FINISHED', 2, 0),
    (990013, 2026, 8, '2026-11-03T19:45:00Z', 397, 63, 'FINISHED', 0, 1),
    (990012, 2026, 8, '2026-11-04T19:45:00Z', 67, 57, 'FINISHED', 1, 1),
    -- 2-2b 투표 확인용: 990014 투표 가능, 990015 연기, 990016 상태는 TIMED지만 킥오프가 지남
    (990014, 2026, 12, date_trunc('hour', now()) + interval '5 days', 354, 402, 'TIMED', NULL, NULL),
    (990015, 2026, 11, date_trunc('hour', now()) + interval '1 day', 58, 67, 'POSTPONED', NULL, NULL),
    (990016, 2026, 11, date_trunc('hour', now()) - interval '1 hour', 63, 351, 'TIMED', NULL, NULL),
    -- 2-2b 지난 시즌 아스널-브라이턴 6경기. 12-01부터 최근 맞대결은 지난 시즌을 아래 fduk_results에서 읽으므로 이 행들은
    -- 맞대결에 나오지 않는다(운영 DB처럼 지난 시즌이 matches에도 있는 경우)
    (990101, 2025, 21, '2026-01-10T15:00:00Z', 397, 57, 'FINISHED', 1, 1),
    (990102, 2025, 5, '2025-09-20T14:00:00Z', 57, 397, 'FINISHED', 3, 1),
    (990103, 2024, 27, '2025-03-01T15:00:00Z', 397, 57, 'FINISHED', 2, 0),
    (990104, 2024, 7, '2024-10-05T14:00:00Z', 57, 397, 'FINISHED', 1, 0),
    (990105, 2023, 32, '2024-04-06T16:30:00Z', 397, 57, 'FINISHED', 0, 3),
    (990106, 2023, 17, '2023-12-17T14:00:00Z', 57, 397, 'FINISHED', 2, 0)
ON CONFLICT (match_id) DO NOTHING;

-- 최근 맞대결의 지난 시즌 기록(12-01): 위 990101~990106과 같은 6경기. 990001 기준 최근 5개만 나와야 하므로 2023-12-17은 빠진다
INSERT INTO fduk_results (season, match_date, home_name, away_name, home_score, away_score)
VALUES
    (2025, '2026-01-10', 'Brighton', 'Arsenal', 1, 1),
    (2025, '2025-09-20', 'Arsenal', 'Brighton', 3, 1),
    (2024, '2025-03-01', 'Brighton', 'Arsenal', 2, 0),
    (2024, '2024-10-05', 'Arsenal', 'Brighton', 1, 0),
    (2023, '2024-04-06', 'Brighton', 'Arsenal', 0, 3),
    (2023, '2023-12-17', 'Arsenal', 'Brighton', 2, 0)
ON CONFLICT (season, home_name, away_name) DO NOTHING;

-- 예측: 예정 경기에 elo-baseline-v1 (합 1). 990005에는 다른 모델 행도 하나 넣어 설정된 모델만 보이는지 확인한다
INSERT INTO predictions (match_id, model_version, p_home, p_draw, p_away, predicted_at)
VALUES
    (990005, 'elo-baseline-v1', 0.3100, 0.2600, 0.4300, now() - interval '1 hour'),
    (990006, 'elo-baseline-v1', 0.4200, 0.2700, 0.3100, now() - interval '1 hour'),
    (990007, 'elo-baseline-v1', 0.3800, 0.2800, 0.3400, now() - interval '1 hour'),
    (990008, 'elo-baseline-v1', 0.2900, 0.2700, 0.4400, now() - interval '1 hour'),
    (990009, 'elo-baseline-v1', 0.6100, 0.2200, 0.1700, now() - interval '1 hour'),
    (990010, 'elo-baseline-v1', 0.3000, 0.2800, 0.4200, now() - interval '1 hour'),
    (990005, 'logreg-v1', 0.3500, 0.2500, 0.4000, now() - interval '1 hour'),
    -- 2-2b 종료 경기 (킥오프 2시간 전 확정값). 적중 여부는 최대 확률 결과 기준
    --   990001 HOME: elo 적중, logreg 적중      990003 AWAY: elo 비적중, logreg 적중
    --   990004 HOME: elo 적중, logreg 적중      990011 HOME: elo 적중, logreg 비적중
    --   990012 DRAW: elo 비적중, logreg 비적중  990013 AWAY: elo 적중, logreg는 킥오프 뒤 계산(무효)
    --   990002는 elo·logreg 모두 킥오프 뒤 계산(무효) → 표시용 예측 없음, aiPick null, 모델 성적 대상 아님
    -- 예정 경기 990006~990010은 elo 행만 있다 (설정 모델이 logreg-v1이면 elo로 대신 표시)
    (990001, 'elo-baseline-v1', 0.5500, 0.2500, 0.2000, '2026-10-31T13:30:00Z'),
    (990001, 'logreg-v1', 0.6000, 0.2200, 0.1800, '2026-10-31T13:30:00Z'),
    (990003, 'elo-baseline-v1', 0.4500, 0.2800, 0.2700, '2026-11-01T12:00:00Z'),
    (990003, 'logreg-v1', 0.3000, 0.3000, 0.4000, '2026-11-01T12:00:00Z'),
    (990004, 'elo-baseline-v1', 0.5000, 0.2700, 0.2300, '2026-11-01T14:30:00Z'),
    (990004, 'logreg-v1', 0.3800, 0.2700, 0.3500, '2026-11-01T14:30:00Z'),
    (990011, 'elo-baseline-v1', 0.6200, 0.2200, 0.1600, '2026-11-02T17:30:00Z'),
    (990011, 'logreg-v1', 0.2000, 0.2500, 0.5500, '2026-11-02T17:30:00Z'),
    (990012, 'elo-baseline-v1', 0.3000, 0.2800, 0.4200, '2026-11-04T17:45:00Z'),
    (990012, 'logreg-v1', 0.3000, 0.3200, 0.3800, '2026-11-04T17:45:00Z'),
    (990013, 'elo-baseline-v1', 0.2500, 0.2700, 0.4800, '2026-11-03T17:45:00Z'),
    -- 2-2b 보완: 킥오프(990013 19:45, 990002 12:30) 뒤에 계산된 행. 결과를 본 뒤 값이라 인정하지 않는다
    (990013, 'logreg-v1', 0.2000, 0.2500, 0.5500, '2026-11-03T21:00:00Z'),
    (990002, 'elo-baseline-v1', 0.4000, 0.3000, 0.3000, '2026-10-31T13:00:00Z'),
    (990002, 'logreg-v1', 0.3300, 0.3600, 0.3100, '2026-10-31T13:00:00Z')
ON CONFLICT (match_id, model_version) DO NOTHING;

-- 9-a features (Elo 기준선 키 eloHome·eloAway·eloDiff). 990005·990001의 elo 행만 값이 있고 나머지는 NULL("features": null)
UPDATE predictions SET features = '{"eloHome": 1712.3, "eloAway": 1842.12, "eloDiff": -1.2982}'
WHERE match_id = 990005 AND model_version = 'elo-baseline-v1' AND features IS NULL;
UPDATE predictions SET features = '{"eloHome": 1842.12, "eloAway": 1650.0, "eloDiff": 2.5212}'
WHERE match_id = 990001 AND model_version = 'elo-baseline-v1' AND features IS NULL;

-- 9-a 팀원 모델 xg-poisson-v1: 990005만. 설정을 xg-poisson-v1로 바꾸면 990005는 이 행, 990006은 기준선으로 대신 표시
INSERT INTO predictions (match_id, model_version, p_home, p_draw, p_away, predicted_at, features)
VALUES
    (990005, 'xg-poisson-v1', 0.2800, 0.2400, 0.4800, now() - interval '30 minutes',
     '{"xgHome": 1.12, "xgAway": 1.71, "likelyScore": "1-1", "pOver25": 0.52, "eloHome": 1650.2, "eloAway": 1780.5, "attHome": 1.21, "dfnHome": 1.33, "attAway": 1.62, "dfnAway": 1.01}')
ON CONFLICT (match_id, model_version) DO NOTHING;

-- 9-a 예측 이력: predictions의 모든 행을 같은 값·시각으로 (V9 이관·적재와 같은 불변식: 표시 행마다 이력 행)
INSERT INTO prediction_history (match_id, model_version, predicted_at, p_home, p_draw, p_away, features, loaded_at)
SELECT match_id, model_version, predicted_at, p_home, p_draw, p_away, features, predicted_at FROM predictions
ON CONFLICT (match_id, model_version, predicted_at) DO NOTHING;
-- 그 전 계산 (확률 변화 기록). 값이 같은 이어진 행은 접힌다. 990001 킥오프(10-31 15:30) 뒤 16:00 행은 인정하지 않는다
INSERT INTO prediction_history (match_id, model_version, predicted_at, p_home, p_draw, p_away)
VALUES
    (990001, 'elo-baseline-v1', '2026-10-28T09:00:00Z', 0.5200, 0.2600, 0.2200),
    (990001, 'elo-baseline-v1', '2026-10-29T09:00:00Z', 0.5200, 0.2600, 0.2200),
    (990001, 'elo-baseline-v1', '2026-10-31T16:00:00Z', 0.9000, 0.0500, 0.0500),
    (990005, 'xg-poisson-v1', now() - interval '2 days', 0.3000, 0.2500, 0.4500),
    (990005, 'xg-poisson-v1', now() - interval '1 day', 0.3000, 0.2500, 0.4500)
ON CONFLICT (match_id, model_version, predicted_at) DO NOTHING;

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
    (99701, 62, 'Doyle', 'FWD', 'a', '', NULL, NULL, 700, 8, 4, 1),
    -- 2-2b: 아스널 계약 해지(u)·미등록(n). 스쿼드·주요 선발 후보에서 빠진다
    (99016, 57, 'Fontaine', 'DEF', 'u', 'Contract terminated by mutual consent', '2026-11-03T12:00:00Z', 0, 180, 2, 0, 0),
    (99017, 57, 'Kerr', 'MID', 'n', '', NULL, NULL, 0, 0, 0, 0),
    -- 2-2b: 990002 양 팀 선발 11명을 채우는 선수. Moss는 그 뒤 맨유(66)로 이적, Lund는 불투명(d)
    (99204, 64, 'Byrne', 'GKP', 'a', '', NULL, NULL, 900, 10, 0, 0),
    (99205, 64, 'Cole', 'DEF', 'a', '', NULL, NULL, 880, 10, 0, 1),
    (99206, 64, 'Foster', 'DEF', 'a', '', NULL, NULL, 850, 10, 1, 0),
    (99207, 64, 'Hart', 'DEF', 'a', '', NULL, NULL, 800, 9, 0, 0),
    (99208, 64, 'Gray', 'MID', 'a', '', NULL, NULL, 760, 9, 1, 2),
    (99209, 64, 'Lyons', 'MID', 'a', '', NULL, NULL, 700, 8, 0, 1),
    (99210, 64, 'Ward', 'FWD', 'a', '', NULL, NULL, 640, 7, 2, 1),
    (99211, 66, 'Moss', 'FWD', 'a', '', NULL, NULL, 450, 5, 1, 0),
    (99304, 65, 'Lund', 'DEF', 'd', 'Calf - 50% chance of playing', '2026-11-04T16:00:00Z', 50, 810, 9, 0, 1),
    (99305, 65, 'Price', 'DEF', 'a', '', NULL, NULL, 900, 10, 1, 0),
    (99306, 65, 'Shaw', 'DEF', 'a', '', NULL, NULL, 870, 10, 0, 2),
    (99307, 65, 'Webb', 'DEF', 'a', '', NULL, NULL, 620, 7, 0, 0),
    (99308, 65, 'Mills', 'MID', 'a', '', NULL, NULL, 830, 10, 2, 2),
    (99309, 65, 'Nash', 'MID', 'a', '', NULL, NULL, 700, 8, 1, 1),
    (99310, 65, 'Owen', 'MID', 'a', '', NULL, NULL, 540, 6, 0, 1),
    (99311, 65, 'Quist', 'FWD', 'a', '', NULL, NULL, 480, 5, 2, 0)
ON CONFLICT (player_id) DO NOTHING;

-- 2-2b: 선수 페이지 시즌 스탯용 누적값 (위 INSERT에 없는 컬럼). 다시 실행해도 같은 값
UPDATE players p SET clean_sheets = v.cs, yellow_cards = v.yc, red_cards = v.rc, saves = v.sv, xg = v.xg, xa = v.xa
FROM (VALUES
    (99001, 5, 0, 0, 24, 0.00, 0.10),
    (99013, 0, 1, 0, 0, 8.40, 1.90),
    (99008, 0, 2, 0, 0, 4.10, 5.20),
    (99108, 0, 3, 0, 0, 6.20, 3.30),
    (99201, 0, 1, 0, 0, 7.75, 1.60)
) AS v (player_id, cs, yc, rc, sv, xg, xa)
WHERE p.player_id = v.player_id;

-- 5단계: API-Football 선수 짝(V6). Adams·Carter만 있다 → photoUrl, 나머지는 null(프론트 이니셜)
UPDATE players SET apifootball_id = v.af
FROM (VALUES (99013, 910013), (99008, 910008)) AS v (player_id, af)
WHERE players.player_id = v.player_id AND players.apifootball_id IS DISTINCT FROM v.af;

-- 12-1 선수 정보(V14): 한글 이름·국적·등번호·출처별 생년월일. 이름·값은 가짜다. 보일 생년월일은 backend PlayerInfo(규칙 ③)
--   Adams  모두 있음, FPL = football-data
--   Carter FPL이 1월 1일, football-data가 같은 해 다른 날 → football-data 값
--   Holt   FPL과 football-data가 다르고 위키데이터가 football-data와 같다 → football-data 값(2 대 1)
--   Moreau 결장(i) 선수: 한글 이름만 / Baker FPL 생년월일만 / 나머지는 모두 null
UPDATE players p SET name_ko = v.name_ko, nationality = v.nationality, nationality_ko = v.nationality_ko,
    shirt_number = v.shirt, fpl_birth_date = v.fpl::date, fd_birth_date = v.fd::date,
    wikidata_birth_date = v.wd::date
FROM (VALUES
    (99013, '애덤스', 'England', '잉글랜드', 9, '2001-09-05', '2001-09-05', NULL),
    (99008, '카터', 'Wales', '웨일스', 8, '2002-01-01', '2002-06-10', NULL),
    (99001, '홀트', 'Norway', '노르웨이', 1, '1995-03-19', '1995-01-19', '1995-01-19'),
    (99005, '모로', NULL, NULL, NULL, NULL, NULL, NULL),
    (99108, NULL, NULL, NULL, NULL, '1999-12-31', NULL, NULL)
) AS v (player_id, name_ko, nationality, nationality_ko, shirt, fpl, fd, wd)
WHERE p.player_id = v.player_id;

-- 12-1 위키백과 이적(V15). 행·이적료·주소는 가짜다. 가장 최근 창은 2026-06
--   Adams: 2026-06 다른 리그 → 아스널(£20m), 2026-01 임대 복귀처럼 보이는 아스널 행 → 선수 페이지 두 줄(최신순)
--   Moss: 리버풀 → 맨유 임대(끝 날짜 있음). 짝 없는 아스널 유스 선수가 아스널에서 나감(이적료 Free)
--   지워진 행(removed_at)은 응답에 나오지 않는다
INSERT INTO transfers (window_code, row_key, kind, transfer_date, loan_end_date, player_name, player_id, player_match,
                       from_team_id, from_name, to_team_id, to_name, fee_text, fee_type, source_url, fetched_at,
                       removed_at)
VALUES
    ('2026-06', 'transfer|2026-07-01|adams|example town|57', 'transfer', '2026-07-01', NULL, 'Tom Adams', 99013,
     'exact', NULL, 'Example Town', 57, 'Arsenal', '£20m', 'amount',
     'https://en.wikipedia.org/w/index.php?title=Example&oldid=1', '2026-12-01T09:00:00Z', NULL),
    ('2026-06', 'loan|2026-08-20|moss|64|66', 'loan', '2026-08-20', '2027-06-30', 'Ben Moss', 99211, 'exact',
     64, 'Liverpool', 66, 'Manchester United', NULL, NULL,
     'https://en.wikipedia.org/w/index.php?title=Example&oldid=1', '2026-12-01T09:00:00Z', NULL),
    ('2026-06', 'transfer|2026-08-01|youth player|57|example rovers', 'transfer', '2026-08-01', NULL,
     'Youth Player', NULL, NULL, 57, 'Arsenal', NULL, 'Example Rovers', 'Free', 'free',
     'https://en.wikipedia.org/w/index.php?title=Example&oldid=1', '2026-12-01T09:00:00Z', NULL),
    ('2026-06', 'transfer|2026-08-02|gone player|57|example city', 'transfer', '2026-08-02', NULL, 'Gone Player',
     NULL, NULL, 57, 'Arsenal', NULL, 'Example City', 'Undisclosed', 'undisclosed',
     'https://en.wikipedia.org/w/index.php?title=Example&oldid=1', '2026-12-01T09:00:00Z', '2026-12-01T10:00:00Z'),
    ('2026-01', 'transfer|2026-01-15|adams|example rovers|57', 'transfer', '2026-01-15', NULL, 'Tom Adams', 99013,
     'exact', NULL, 'Example Rovers', 57, 'Arsenal', 'Undisclosed', 'undisclosed',
     'https://en.wikipedia.org/w/index.php?title=Example2&oldid=2', '2026-12-01T09:00:00Z', NULL)
ON CONFLICT (window_code, row_key) DO NOTHING;

-- 12-1 위키데이터 경력(V16). Q-id·구단·연도는 가짜다
--   Adams: 다른 리그 두 곳(유스 하나, 한국어 라벨 하나) → 아스널(끝 없음, current). 지워진 문장은 나오지 않는다
--   Carter: 위키데이터에 아스널 1군 문장이 아직 없다(끝 없는 유스 문장만) → FPL 합류일(2024-07-01)로 지금 소속 줄을 붙인다.
--           위키백과 이적(2026-01-20)도 있지만 합류일이 먼저다
--   Moss: 아스널·맨유 문장이 없고 합류일도 없다 → 맨유로 들어온 위키백과 임대(2026-08-20)로 지금 소속(임대)
--   Holt: 위키데이터와 짝이 없다 → career []
--   Fontaine(status u, 계약 해지): 위키데이터에 아스널 문장이 끝 없이 남아 있고(아직 반영 안 됨) 다른 리그 새 팀이 있다.
--           FPL 팀은 아직 아스널이지만 떠난 선수라 어느 줄도 current가 아니고(리뷰 L8 후속), 지금 소속 줄도 붙이지 않는다
--           (리뷰 L8). 합류일이 있어도 마찬가지
UPDATE players SET wikidata_id = v.qid, team_join_date = v.joined::date
FROM (VALUES (99013, 'Q90013', NULL), (99008, 'Q90008', '2024-07-01'), (99211, 'Q90211', NULL),
             (99016, 'Q90016', '2022-07-01')) AS v (player_id, qid, joined)
WHERE players.player_id = v.player_id AND players.wikidata_id IS DISTINCT FROM v.qid;

INSERT INTO player_careers (player_id, statement_id, team_qid, team_name, team_name_ko, team_id, starts_on,
                            starts_precision, ends_on, ends_precision, is_loan, is_youth, fetched_at, removed_at)
VALUES
    (99013, 'Q90013-a', 'Q8001', 'Example Rovers U21', NULL, NULL, '2016-01-01', 9, '2018-01-01', 9, false, true,
     '2026-12-01T09:00:00Z', NULL),
    (99013, 'Q90013-b', 'Q8002', 'Example Town F.C.', '예시 타운', NULL, '2018-07-01', 11, '2026-06-30', 11, false, false,
     '2026-12-01T09:00:00Z', NULL),
    (99013, 'Q90013-c', 'Q8003', 'Example City F.C.', NULL, NULL, '2020-01-01', 10, '2020-06-01', 10, true, false,
     '2026-12-01T09:00:00Z', NULL),
    (99013, 'Q90013-d', 'Q9617', 'Arsenal F.C.', '아스널 FC', 57, '2026-07-01', 11, NULL, NULL, false, false,
     '2026-12-01T09:00:00Z', NULL),
    (99013, 'Q90013-x', 'Q8004', 'Removed Club', NULL, NULL, '2015-01-01', 9, NULL, NULL, false, false,
     '2026-12-01T09:00:00Z', '2026-12-01T10:00:00Z'),
    (99008, 'Q90008-a', 'Q8005', 'Example United', NULL, NULL, '2019-01-01', 9, '2024-01-01', 9, false, false,
     '2026-12-01T09:00:00Z', NULL),
    (99008, 'Q90008-y', 'Q8009', 'Arsenal F.C. Under-21s', NULL, 57, '2018-01-01', 9, NULL, NULL, false, true,
     '2026-12-01T09:00:00Z', NULL),
    (99016, 'Q90016-a', 'Q9617', 'Arsenal F.C.', '아스널 FC', 57, '2022-07-01', 11, NULL, NULL, false, false,
     '2026-12-01T09:00:00Z', NULL),
    (99016, 'Q90016-b', 'Q8010', 'Example Abroad FC', NULL, NULL, '2026-11-10', 11, NULL, NULL, false, false,
     '2026-12-01T09:00:00Z', NULL)
ON CONFLICT (player_id, statement_id) DO NOTHING;

INSERT INTO transfers (window_code, row_key, kind, transfer_date, loan_end_date, player_name, player_id, player_match,
                       from_team_id, from_name, to_team_id, to_name, fee_text, fee_type, source_url, fetched_at)
VALUES ('2026-01', 'transfer|2026-01-20|carter|example united|57', 'transfer', '2026-01-20', NULL, 'Sam Carter', 99008,
        'exact', NULL, 'Example United', 57, 'Arsenal', 'Undisclosed', 'undisclosed',
        'https://en.wikipedia.org/w/index.php?title=Example2&oldid=2', '2026-12-01T09:00:00Z')
ON CONFLICT (window_code, row_key) DO NOTHING;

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
-- V10 썸네일: 한 건만 사진 주소가 있다 (Sky 이미지 호스트 모양, 지어낸 경로)
UPDATE news_articles SET thumbnail_url = 'https://e0.365dm.com/dev/moreau-injury.jpg?20261102'
WHERE url = 'https://example.com/dev/moreau-injury' AND thumbnail_url IS NULL;

-- 수집 실행 기록: success·partial·failed 섞기. collect-clubelo는 성공 기록이 없어 lastSuccessAt이 null이 된다.
-- collect-match-stats는 partial(V7: 수집 실행에 실패한 호출이 있었지만 받은 경기는 넣음)만 있어 lastSuccessAt = 그 시각, lastStatus = partial.
-- error는 load-to-rds가 남기는 모양 그대로
INSERT INTO collection_runs (source, started_at, finished_at, status, item_count, error)
SELECT v.source, v.started_at::timestamptz, v.finished_at::timestamptz, v.status, v.item_count, v.error
FROM (VALUES
    ('collect-football-data', '2026-11-04T00:00:00Z', '2026-11-04T00:00:12Z', 'success', 380, NULL),
    ('collect-football-data', '2026-11-05T00:00:00Z', '2026-11-05T00:00:11Z', 'success', 380, NULL),
    ('collect-fpl', '2026-11-04T23:00:00Z', '2026-11-04T23:00:30Z', 'success', 670, NULL),
    ('collect-fpl', '2026-11-05T05:00:00Z', '2026-11-05T05:00:05Z', 'failed', 0, 'HTTP 503 from upstream'),
    ('collect-news', '2026-11-05T04:00:00Z', '2026-11-05T04:01:10Z', 'success', 42, NULL),
    ('collect-news', '2026-11-05T06:00:00Z', '2026-11-05T06:00:20Z', 'failed', 0, 'RSS timeout'),
    ('collect-clubelo', '2026-11-05T01:00:00Z', '2026-11-05T01:00:03Z', 'failed', 0, 'HTTP 502'),
    ('collect-match-stats', '2026-11-05T07:00:00Z', '2026-11-05T07:00:40Z', 'partial', 10, 'collector run failed (failed calls 1, failed dates 0, stoppedBy None, skipped {})')
) AS v (source, started_at, finished_at, status, item_count, error)
WHERE NOT EXISTS (
    SELECT 1 FROM collection_runs r WHERE r.source = v.source AND r.started_at = v.started_at::timestamptz
);

-- V17 선수 평점 (API-Football 형식, 값은 가짜다). 선수 짝은 players.apifootball_id (Adams 910013, Carter 910008)
--   Adams  990001 8.10, 990011 8.90, 990012 6.55 → 시즌 평균 7.85 (3경기)
--   Carter 990001 7.65, 990011 평점 없음(NULL, 뛰었지만 평점이 오지 않음), 990012 7.20 → 평균 7.43 (7.425 반올림, 2경기)
--   짝 없는 선수(920001 아스널, 920101 브라이턴)는 API 이름만 있는 행
--   990012 아스널의 920002는 더 옛 원본(fetched_at이 앞섬)에만 있던 행이라 뷰 current_match_player_ratings에서 빠진다
INSERT INTO match_player_ratings (match_id, apifootball_player_id, team_id, apifootball_name, minutes, rating,
                                  fetched_at)
VALUES
    (990001, 910013, 57, 'Adams', 90, 8.10, '2026-11-01T01:00:00Z'),
    (990001, 910008, 57, 'Carter', 90, 7.65, '2026-11-01T01:00:00Z'),
    (990001, 920001, 57, 'R. Unlinked', 15, 6.40, '2026-11-01T01:00:00Z'),
    (990001, 920101, 397, 'B. Visitor', 90, 7.00, '2026-11-01T01:00:00Z'),
    (990011, 910013, 57, 'Adams', 90, 8.90, '2026-11-03T00:00:00Z'),
    (990011, 910008, 57, 'Carter', 90, NULL, '2026-11-03T00:00:00Z'),
    (990012, 910013, 57, 'Adams', 90, 6.55, '2026-11-05T02:00:00Z'),
    (990012, 910008, 57, 'Carter', 90, 7.20, '2026-11-05T02:00:00Z'),
    (990012, 920002, 57, 'Old Raw', 10, 5.90, '2026-11-05T00:00:00Z')
ON CONFLICT (match_id, apifootball_player_id) DO NOTHING;

-- V17 베스트 11 (FPL 라운드 베스트 11 형식, 값은 가짜다). fpl_code는 지어낸 값(선수 id + 400000)
--   2026 시즌 9라운드 4-4-2(합 97, 최고 Adams 12), 10라운드 3-5-2(합 110, 최고 Adams 15)
--   Moss는 9라운드 때 리버풀(64) 소속으로 뽑혔다(선정 당시 팀). 지금은 맨유(66)
--   2025 시즌 38라운드(10라운드와 같은 11명)는 이번 시즌 응답·횟수에 들어가지 않아야 한다
--   선정 횟수: Adams·Baker·Carter·Palmer·Okafor·Haddad 2번, 나머지 1번. DEF만 보면 Okafor·Haddad 1위, 나머지 3위(1, 1, 3)
INSERT INTO best_xi_rounds (season, round, top_player_id, top_player_fpl_code, top_points, deadline_at, fetched_at,
                            source_key)
VALUES
    (2026, 9, 99013, 499013, 12, '2026-10-24T10:00:00Z', '2026-10-28T04:10:00Z', 'raw/fpl-best-xi/2026-10-28/0410.json'),
    (2026, 10, 99013, 499013, 15, '2026-10-31T10:00:00Z', '2026-11-04T04:10:00Z', 'raw/fpl-best-xi/2026-11-04/0410.json'),
    (2025, 38, 99013, 499013, 15, '2026-05-24T13:30:00Z', '2026-05-27T04:10:00Z', 'raw/fpl-best-xi/2026-05-27/0410.json')
ON CONFLICT (season, round) DO NOTHING;
INSERT INTO best_xi_players (season, round, slot, player_id, fpl_code, position, team_id, points)
SELECT v.season, v.round, v.slot, v.player_id, v.player_id + 400000, v.position, v.team_id, v.points
FROM (VALUES
    (2026, 9, 1, 99101, 'GKP', 397, 9),
    (2026, 9, 2, 99003, 'DEF', 57, 8),
    (2026, 9, 3, 99103, 'DEF', 397, 8),
    (2026, 9, 4, 99502, 'DEF', 73, 7),
    (2026, 9, 5, 99305, 'DEF', 65, 7),
    (2026, 9, 6, 99008, 'MID', 57, 11),
    (2026, 9, 7, 99108, 'MID', 397, 9),
    (2026, 9, 8, 99401, 'MID', 61, 8),
    (2026, 9, 9, 99601, 'MID', 66, 8),
    (2026, 9, 10, 99013, 'FWD', 57, 12),
    (2026, 9, 11, 99211, 'FWD', 64, 10),
    (2026, 10, 1, 99001, 'GKP', 57, 8),
    (2026, 10, 2, 99003, 'DEF', 57, 9),
    (2026, 10, 3, 99103, 'DEF', 397, 7),
    (2026, 10, 4, 99205, 'DEF', 64, 8),
    (2026, 10, 5, 99108, 'MID', 397, 12),
    (2026, 10, 6, 99008, 'MID', 57, 10),
    (2026, 10, 7, 99202, 'MID', 64, 9),
    (2026, 10, 8, 99401, 'MID', 61, 11),
    (2026, 10, 9, 99302, 'MID', 65, 8),
    (2026, 10, 10, 99013, 'FWD', 57, 15),
    (2026, 10, 11, 99201, 'FWD', 64, 13),
    (2025, 38, 1, 99001, 'GKP', 57, 8),
    (2025, 38, 2, 99003, 'DEF', 57, 9),
    (2025, 38, 3, 99103, 'DEF', 397, 7),
    (2025, 38, 4, 99205, 'DEF', 64, 8),
    (2025, 38, 5, 99108, 'MID', 397, 12),
    (2025, 38, 6, 99008, 'MID', 57, 10),
    (2025, 38, 7, 99202, 'MID', 64, 9),
    (2025, 38, 8, 99401, 'MID', 61, 11),
    (2025, 38, 9, 99302, 'MID', 65, 8),
    (2025, 38, 10, 99013, 'FWD', 57, 15),
    (2025, 38, 11, 99201, 'FWD', 64, 13)
) AS v (season, round, slot, player_id, position, team_id, points)
ON CONFLICT DO NOTHING;

-- 2-2b 경기별 선수 기록 (FPL 형식). 선발 명단은 경기·팀별 배열, 교체 출전과 기본값(90분·0)이 아닌 기록만 따로 적는다
-- 줄 구성: 아스널 990001·990011 4-3-3, 990012 4-4-2 (가장 최근이지만 소수) → 대표 4-3-3
--          브라이턴 990001 4-4-2, 990013 4-5-1 (1:1 동률 → 가장 최근 990013) → 대표 4-5-1
--          리버풀 990002 4-3-3 (Moss가 이적해 FWD 후보가 2명뿐), 맨시티 990002 4-4-2
-- 990011·990012·990013의 상대 팀은 선수 데이터가 없어 기록도 없다. players의 시즌 누적은 이 기록의 합과 맞추지 않았다
WITH lineup (match_id, team_id, starters) AS (VALUES
    (990001, 57, ARRAY[99001, 99003, 99004, 99005, 99016, 99008, 99009, 99010, 99013, 99014, 99015]),
    (990011, 57, ARRAY[99001, 99003, 99004, 99005, 99016, 99008, 99009, 99011, 99013, 99014, 99015]),
    (990012, 57, ARRAY[99001, 99003, 99004, 99006, 99007, 99008, 99009, 99010, 99011, 99013, 99014]),
    (990001, 397, ARRAY[99101, 99103, 99104, 99105, 99107, 99108, 99109, 99110, 99111, 99114, 99115]),
    (990013, 397, ARRAY[99101, 99103, 99104, 99106, 99107, 99108, 99109, 99110, 99111, 99112, 99114]),
    (990002, 64, ARRAY[99204, 99203, 99205, 99206, 99207, 99202, 99208, 99209, 99201, 99210, 99211]),
    (990002, 65, ARRAY[99303, 99304, 99305, 99306, 99307, 99302, 99308, 99309, 99310, 99301, 99311])
), subs (match_id, team_id, player_id, minutes) AS (VALUES
    (990001, 57, 99011, 15),
    (990001, 397, 99112, 20),
    (990011, 57, 99012, 30),
    (990012, 57, 99015, 15)
), events (match_id, player_id, minutes, goals, assists, yellow_cards, red_cards) AS (VALUES
    -- 990001 아스널 2-1 브라이턴: Adams·Carter 득점, Baker 득점, Ndiaye 65분 퇴장
    (990001, 99013, NULL, 1, 0, 0, 0),
    (990001, 99008, NULL, 1, 1, 0, 0),
    (990001, 99004, NULL, 0, 1, 0, 0),
    (990001, 99009, NULL, 0, 0, 1, 0),
    (990001, 99108, NULL, 1, 0, 0, 0),
    (990001, 99109, NULL, 0, 1, 0, 0),
    (990001, 99105, 65, 0, 0, 0, 1),
    -- 990011 아스널 2-0 애스턴 빌라: Adams 2골, Sato 60분
    (990011, 99013, NULL, 2, 0, 0, 0),
    (990011, 99003, NULL, 0, 1, 0, 0),
    (990011, 99008, NULL, 0, 1, 0, 0),
    (990011, 99011, 60, 0, 0, 0, 0),
    -- 990012 뉴캐슬 1-1 아스널: Ilic 득점(75분), Reyes 70분
    (990012, 99014, 75, 1, 0, 0, 0),
    (990012, 99008, NULL, 0, 1, 0, 0),
    (990012, 99007, 70, 0, 0, 0, 0),
    -- 990013 브라이턴 0-1 풀럼
    (990013, 99110, NULL, 0, 0, 1, 0),
    -- 990002 리버풀 1-1 맨시티
    (990002, 99201, NULL, 1, 0, 0, 0),
    (990002, 99202, NULL, 0, 1, 0, 0),
    (990002, 99301, NULL, 1, 0, 0, 0),
    (990002, 99302, NULL, 0, 1, 0, 0)
), appearances AS (
    SELECT l.match_id, l.team_id, pid AS player_id, true AS started, 90 AS minutes
    FROM lineup l CROSS JOIN LATERAL unnest(l.starters) AS pid
    UNION ALL
    SELECT match_id, team_id, player_id, false, minutes FROM subs
)
INSERT INTO player_match_stats (player_id, match_id, team_id, started, minutes, goals, assists, yellow_cards,
                                red_cards, saves, bps, xg, xa)
SELECT a.player_id, a.match_id, a.team_id, a.started, coalesce(e.minutes, a.minutes),
       coalesce(e.goals, 0), coalesce(e.assists, 0), coalesce(e.yellow_cards, 0), coalesce(e.red_cards, 0),
       CASE WHEN p.position = 'GKP' THEN 3 ELSE 0 END,
       10 + 12 * coalesce(e.goals, 0) + 9 * coalesce(e.assists, 0),
       round(0.05 + 0.35 * coalesce(e.goals, 0), 2), round(0.04 + 0.30 * coalesce(e.assists, 0), 2)
FROM appearances a
JOIN players p ON p.player_id = a.player_id
LEFT JOIN events e ON e.match_id = a.match_id AND e.player_id = a.player_id
ON CONFLICT (player_id, match_id) DO NOTHING;

-- 2-2b 라인업 (6-1절 3단계)
--   990001 아스널: predicted + actual(4-3-3). actual의 Fontaine·Mensah는 predicted에 없었다 → hit_count 9
--   990001 브라이턴: actual만 (predicted가 없어 inPredicted는 null)
--   990006 아스널(원정): predicted만 (경기 전)
INSERT INTO lineups (match_id, team_id, kind, formation, players, method, hit_count, created_at)
VALUES
    (990001, 57, 'predicted', NULL, '[
        {"player_id": 99001, "line": "GKP", "order": 1, "badge": null},
        {"player_id": 99003, "line": "DEF", "order": 1, "badge": null},
        {"player_id": 99004, "line": "DEF", "order": 2, "badge": null},
        {"player_id": 99005, "line": "DEF", "order": 3, "badge": null},
        {"player_id": 99006, "line": "DEF", "order": 4, "badge": null},
        {"player_id": 99008, "line": "MID", "order": 1, "badge": null},
        {"player_id": 99009, "line": "MID", "order": 2, "badge": "doubtful"},
        {"player_id": 99010, "line": "MID", "order": 3, "badge": null},
        {"player_id": 99011, "line": "MID", "order": 4, "badge": null},
        {"player_id": 99013, "line": "FWD", "order": 1, "badge": null},
        {"player_id": 99014, "line": "FWD", "order": 2, "badge": null}
     ]'::jsonb, 'rule-v1', NULL, '2026-10-31T13:30:00Z'),
    (990001, 57, 'actual', '4-3-3', '[
        {"player_id": 99001, "line": "GKP", "order": 1, "badge": null},
        {"player_id": 99003, "line": "DEF", "order": 1, "badge": null},
        {"player_id": 99004, "line": "DEF", "order": 2, "badge": null},
        {"player_id": 99005, "line": "DEF", "order": 3, "badge": null},
        {"player_id": 99016, "line": "DEF", "order": 4, "badge": null},
        {"player_id": 99008, "line": "MID", "order": 1, "badge": null},
        {"player_id": 99009, "line": "MID", "order": 2, "badge": null},
        {"player_id": 99010, "line": "MID", "order": 3, "badge": null},
        {"player_id": 99013, "line": "FWD", "order": 1, "badge": null},
        {"player_id": 99014, "line": "FWD", "order": 2, "badge": null},
        {"player_id": 99015, "line": "FWD", "order": 3, "badge": null}
     ]'::jsonb, 'fpl-actual', 9, '2026-11-01T00:00:00Z'),
    (990001, 397, 'actual', '4-4-2', '[
        {"player_id": 99101, "line": "GKP", "order": 1, "badge": null},
        {"player_id": 99103, "line": "DEF", "order": 1, "badge": null},
        {"player_id": 99104, "line": "DEF", "order": 2, "badge": null},
        {"player_id": 99105, "line": "DEF", "order": 3, "badge": null},
        {"player_id": 99107, "line": "DEF", "order": 4, "badge": null},
        {"player_id": 99108, "line": "MID", "order": 1, "badge": null},
        {"player_id": 99109, "line": "MID", "order": 2, "badge": null},
        {"player_id": 99110, "line": "MID", "order": 3, "badge": null},
        {"player_id": 99111, "line": "MID", "order": 4, "badge": null},
        {"player_id": 99114, "line": "FWD", "order": 1, "badge": null},
        {"player_id": 99115, "line": "FWD", "order": 2, "badge": null}
     ]'::jsonb, 'fpl-actual', NULL, '2026-11-01T00:00:00Z'),
    (990006, 57, 'predicted', NULL, '[
        {"player_id": 99001, "line": "GKP", "order": 1, "badge": null},
        {"player_id": 99003, "line": "DEF", "order": 1, "badge": null},
        {"player_id": 99004, "line": "DEF", "order": 2, "badge": null},
        {"player_id": 99006, "line": "DEF", "order": 3, "badge": null},
        {"player_id": 99007, "line": "DEF", "order": 4, "badge": null},
        {"player_id": 99008, "line": "MID", "order": 1, "badge": null},
        {"player_id": 99009, "line": "MID", "order": 2, "badge": "doubtful"},
        {"player_id": 99010, "line": "MID", "order": 3, "badge": null},
        {"player_id": 99013, "line": "FWD", "order": 1, "badge": null},
        {"player_id": 99014, "line": "FWD", "order": 2, "badge": null},
        {"player_id": 99015, "line": "FWD", "order": 3, "badge": null}
     ]'::jsonb, 'rule-v1', NULL, now())
ON CONFLICT (match_id, team_id, kind) DO NOTHING;

-- 2-2b 경기 통계 (API-Football 원본 항목 형식) 990001
INSERT INTO match_stats (match_id, home_stats, away_stats, fetched_at)
VALUES (990001,
    '[{"type": "Shots on Goal", "value": 6}, {"type": "Total Shots", "value": 14},
      {"type": "Ball Possession", "value": "58%"}, {"type": "Corner Kicks", "value": 7},
      {"type": "Yellow Cards", "value": 1}, {"type": "Red Cards", "value": null},
      {"type": "expected_goals", "value": "1.82"}]'::jsonb,
    '[{"type": "Shots on Goal", "value": 3}, {"type": "Total Shots", "value": 9},
      {"type": "Ball Possession", "value": "42%"}, {"type": "Corner Kicks", "value": 3},
      {"type": "Yellow Cards", "value": null}, {"type": "Red Cards", "value": 1},
      {"type": "expected_goals", "value": "0.94"}]'::jsonb,
    '2026-11-01T01:00:00Z')
ON CONFLICT (match_id) DO NOTHING;

-- 2-2b 팬 투표 (종료 경기)
--   990001 HOME 경기, 팬 최다 HOME → 적중      990003 AWAY 경기, 팬 최다 HOME → 비적중
--   990004 HOME·AWAY 6표 동률 → SPLIT           990011 0표 (행은 있음)
--   990002 DRAW 적중이지만 AI 예측이 없어 AI vs 팬 대상에서 빠진다
INSERT INTO vote_counts (match_id, home, draw, away, updated_at)
VALUES
    (990001, 12, 3, 5, '2026-10-31T15:29:00Z'),
    (990002, 3, 5, 2, '2026-10-31T12:29:00Z'),
    (990003, 9, 2, 4, '2026-11-01T13:59:00Z'),
    (990004, 6, 1, 6, '2026-11-01T16:29:00Z'),
    (990011, 0, 0, 0, '2026-11-02T19:00:00Z')
ON CONFLICT (match_id) DO NOTHING;

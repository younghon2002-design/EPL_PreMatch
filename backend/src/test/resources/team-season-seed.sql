-- 팀 시즌 기록(GET /api/teams/{id}/season-stats) 테스트 전용 가짜 데이터. 실제 경기·기록 아님.
-- TeamSeasonStatsApiTests만 쓴다. 시즌 2030(app.season=2030 컨텍스트, dev-seed의 2026과 섞이지 않는다).
-- 여러 번 실행해도 되도록 이미 있는 행은 건너뛴다. 팀은 V2 시드의 실제 팀: A=57 아스널, B=64 리버풀, C=65 맨시티, D=66 맨유.
-- 나머지 16팀은 경기가 없다(값·순위 null, 순위·평균에서 빠짐).
--
-- 경기 (대상 = 2030 시즌 FINISHED·AWARDED, 점수 있음)
--   995001 A-B 2-1  통계 형식 A(Passes %·goals_prevented 있음)   995002 C-D 0-0  형식 B(Free Kicks 있음)
--   995003 B-C 1-3  형식 B                                         995004 D-A 1-1  통계 없음
--   995005 A-C 3-0  AWARDED, 통계 없음                              995006 B-D 2-0  형식 A, 평점 없음
--   995007 C-A 2-2  형식 A (C 파울 null → 그 경기 C 파울에서 빠짐)   995009 A-D 1-0  형식 B
--   995010 B-A 0-1  형식 A
--   빠지는 경기: 995008 D-B FINISHED 점수 없음, 995011 A-B TIMED, 995012 A-B 2029 시즌 (셋 다 통계·평점이 있어도 안 센다)
--
-- 성적 (= 아래 순위표 2030)
--   A 6경기 4승 2무 0패 14점 득 10 실 4 (홈 3승 9점 득6 실1, 원정 1승 2무 5점 득4 실3), 클린시트 3
--   B 4경기 1승 0무 3패 3점 득 4 실 6     C 4경기 1승 2무 1패 5점 득 5 실 6     D 4경기 0승 2무 2패 2점 득 1 실 4
--
-- 통계 항목 경기당 (보이는 값, 괄호는 순위). leagueAvg = 네 팀 보이는 값의 평균을 다시 반올림
--   goalsFor      A 1.67(1) B 1.00(3) C 1.25(2) D 0.25(4)  avg 1.04
--   goalsAgainst  A 0.67(1) B 1.50(3) C 1.50(3) D 1.00(2)  avg 1.17  (작을수록 위, 공동 3위)
--   cleanSheets   A 0.50(1) B 0.25(2) C 0.25(2) D 0.25(2)  avg 0.31
--   xg            A 1.64(2) B 1.21(3) C 1.72(1) D 0.50(4)  avg 1.27   A 합 6.55 (1.80+1.40+2.10+1.25)
--   xga           A 0.93(1) B 1.45(3) C 1.07(2) D 1.78(4)  avg 1.31   A 합 3.70 (0.925 → 0.93)
--   shots         A 14.00(1) B 11.00(3) C 13.00(2) D 6.33(4)  avg 11.08
--   shotsOnTarget A 5.50(1) B 4.00(3) C 5.33(2) D 1.33(4)  avg 4.04
--   shotsAgainst  A 9.00(1) B 11.75(3) C 9.67(2) D 15.33(4)  avg 11.44
--   possession    A 58.0(1) B 47.8(3) C 51.3(2) D 41.0(4)  avg 49.5 (49.525)
--   passAccuracy  A 90.0(1) B 84.4(3) C 88.5(2) D 78.6(4)  avg 85.4 (Σ성공 ÷ Σ전체. A 1810/2010. 원본 Passes % "99%"는 쓰지 않는다.
--                 B는 경기 % 평균이면 83.8이라 비율 방식과 갈린다)
--   corners       A 5.75(1) B 4.25(3) C 5.33(2) D 3.00(4)  avg 4.58
--   fouls         A 8.25(1) B 10.00(3) C 8.50(2, 2경기) D 13.00(4)  avg 9.94
--   yellowCards   A 1.00(2) B 2.00(3) C 0.33(1) D 3.00(4)  avg 1.58   (null은 0. C 0+0+1)
--   redCards      A 0.25(3) B 0.00(1) C 0.00(1) D 0.33(4)  avg 0.15   (1, 1, 3. 0.145 → 0.15)
--
-- 팀 평점 ((경기, 팀) 평균 → 그 평균들의 평균). 995005·995006은 평점 없음
--   A 995001 7.65, 995004 7.78, 995007 7.65, 995009 7.90, 995010 7.7333… → 7.74 (5경기, 1위)
--     995009의 939002 'Old Raw' 1.00은 더 옛 원본이라 뷰에서 빠진다. 939001 'R. Unlinked'는 짝이 없지만 팀 평균에는 들어간다
--   B 7.00·7.50·6.50 → 7.00 (3)   C 7.20·7.80·7.00 → 7.33 (3)   D 6.50·7.00·6.20 → 6.57 (3)   avg 7.16
-- A top 3 (선수 페이지 averageRating과 같은 계산, 5경기 이상)
--   Delta 7.80 (B 소속 995003 9.00 + A 4경기 7.50: 이적 전 팀 경기도 들어간다) → Echo 7.40 → Alpha 7.25
--   Bravo 7.25는 Alpha와 같은 평점·경기 수라 이름순으로 4위. Charlie 8.50은 4경기(995004 평점 null)라 빠진다
--   Foxtrot 9.00은 status u(스쿼드 밖)라 빠진다. Alpha의 2029 시즌 995012 1.00은 시즌이 달라 안 센다

INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, home_score, away_score)
VALUES
    (995001, 2030, 1, '2030-08-17T14:00:00Z', 57, 64, 'FINISHED', 2, 1),
    (995002, 2030, 1, '2030-08-17T16:30:00Z', 65, 66, 'FINISHED', 0, 0),
    (995003, 2030, 2, '2030-08-24T14:00:00Z', 64, 65, 'FINISHED', 1, 3),
    (995004, 2030, 2, '2030-08-24T16:30:00Z', 66, 57, 'FINISHED', 1, 1),
    (995005, 2030, 3, '2030-08-31T14:00:00Z', 57, 65, 'AWARDED', 3, 0),
    (995006, 2030, 3, '2030-08-31T16:30:00Z', 64, 66, 'FINISHED', 2, 0),
    (995007, 2030, 4, '2030-09-14T14:00:00Z', 65, 57, 'FINISHED', 2, 2),
    (995008, 2030, 4, '2030-09-14T16:30:00Z', 66, 64, 'FINISHED', NULL, NULL),
    (995009, 2030, 5, '2030-09-21T14:00:00Z', 57, 66, 'FINISHED', 1, 0),
    (995010, 2030, 6, '2030-09-28T14:00:00Z', 64, 57, 'FINISHED', 0, 1),
    (995011, 2030, 7, date_trunc('hour', now()) + interval '7 days', 57, 64, 'TIMED', NULL, NULL),
    (995012, 2029, 30, '2029-09-01T14:00:00Z', 57, 64, 'FINISHED', 5, 0)
ON CONFLICT (match_id) DO NOTHING;

INSERT INTO standings (season, team_id, position, played, won, draw, lost, goals_for, goals_against, goal_diff, points, form)
VALUES
    (2030, 57, 1, 6, 4, 2, 0, 10, 4, 6, 14, 'W,W,D,W,D'),
    (2030, 65, 2, 4, 1, 2, 1, 5, 6, -1, 5, 'D,L,W,D'),
    (2030, 64, 3, 4, 1, 0, 3, 4, 6, -2, 3, 'L,W,L,L'),
    (2030, 66, 4, 4, 0, 2, 2, 1, 4, -3, 2, 'L,L,D,D')
ON CONFLICT (season, team_id) DO NOTHING;

-- 형식 A: Passes %·goals_prevented 있음, Free Kicks 없음. 형식 B: Free Kicks 있음, Passes %·goals_prevented 없음
-- 쓰지 않는 항목(Offsides 등)도 섞어 둔다
INSERT INTO match_stats (match_id, home_stats, away_stats, fetched_at)
VALUES
    (995001,
     '[{"type": "Shots on Goal", "value": 6}, {"type": "Total Shots", "value": 15}, {"type": "Fouls", "value": 10},
       {"type": "Corner Kicks", "value": 6}, {"type": "Offsides", "value": 1}, {"type": "Ball Possession", "value": "60%"},
       {"type": "Yellow Cards", "value": 1}, {"type": "Red Cards", "value": null}, {"type": "Total passes", "value": 500},
       {"type": "Passes accurate", "value": 450}, {"type": "Passes %", "value": "99%"},
       {"type": "expected_goals", "value": "1.80"}, {"type": "goals_prevented", "value": "0.10"}]'::jsonb,
     '[{"type": "Shots on Goal", "value": 3}, {"type": "Total Shots", "value": 9}, {"type": "Fouls", "value": 12},
       {"type": "Corner Kicks", "value": 3}, {"type": "Offsides", "value": 2}, {"type": "Ball Possession", "value": "40%"},
       {"type": "Yellow Cards", "value": 2}, {"type": "Red Cards", "value": null}, {"type": "Total passes", "value": 300},
       {"type": "Passes accurate", "value": 240}, {"type": "Passes %", "value": "80%"},
       {"type": "expected_goals", "value": "0.90"}, {"type": "goals_prevented", "value": "-0.20"}]'::jsonb,
     '2030-08-18T00:00:00Z'),
    (995002,
     '[{"type": "Shots on Goal", "value": 4}, {"type": "Total Shots", "value": 12}, {"type": "Fouls", "value": 8},
       {"type": "Corner Kicks", "value": 5}, {"type": "Ball Possession", "value": "55%"}, {"type": "Yellow Cards", "value": null},
       {"type": "Red Cards", "value": null}, {"type": "Total passes", "value": 450}, {"type": "Passes accurate", "value": 400},
       {"type": "expected_goals", "value": "1.20"}, {"type": "Free Kicks", "value": 14}]'::jsonb,
     '[{"type": "Shots on Goal", "value": 2}, {"type": "Total Shots", "value": 8}, {"type": "Fouls", "value": 14},
       {"type": "Corner Kicks", "value": 5}, {"type": "Ball Possession", "value": "45%"}, {"type": "Yellow Cards", "value": 3},
       {"type": "Red Cards", "value": 1}, {"type": "Total passes", "value": 350}, {"type": "Passes accurate", "value": 280},
       {"type": "expected_goals", "value": "0.70"}, {"type": "Free Kicks", "value": 10}]'::jsonb,
     '2030-08-18T00:00:00Z'),
    (995003,
     '[{"type": "Shots on Goal", "value": 3}, {"type": "Total Shots", "value": 10}, {"type": "Fouls", "value": 11},
       {"type": "Corner Kicks", "value": 4}, {"type": "Ball Possession", "value": "48%"}, {"type": "Yellow Cards", "value": 2},
       {"type": "Red Cards", "value": null}, {"type": "Total passes", "value": 400}, {"type": "Passes accurate", "value": 340},
       {"type": "expected_goals", "value": "1.10"}, {"type": "Free Kicks", "value": 9}]'::jsonb,
     '[{"type": "Shots on Goal", "value": 7}, {"type": "Total Shots", "value": 14}, {"type": "Fouls", "value": 9},
       {"type": "Corner Kicks", "value": 6}, {"type": "Ball Possession", "value": "52%"}, {"type": "Yellow Cards", "value": null},
       {"type": "Red Cards", "value": null}, {"type": "Total passes", "value": 420}, {"type": "Passes accurate", "value": 370},
       {"type": "expected_goals", "value": "2.30"}, {"type": "Free Kicks", "value": 12}]'::jsonb,
     '2030-08-25T00:00:00Z'),
    (995006,
     '[{"type": "Shots on Goal", "value": 8}, {"type": "Total Shots", "value": 16}, {"type": "Fouls", "value": 7},
       {"type": "Corner Kicks", "value": 7}, {"type": "Ball Possession", "value": "58%"}, {"type": "Yellow Cards", "value": 1},
       {"type": "Red Cards", "value": null}, {"type": "Total passes", "value": 520}, {"type": "Passes accurate", "value": 460},
       {"type": "Passes %", "value": "88%"}, {"type": "expected_goals", "value": "2.05"},
       {"type": "goals_prevented", "value": "0.30"}]'::jsonb,
     '[{"type": "Shots on Goal", "value": 1}, {"type": "Total Shots", "value": 6}, {"type": "Fouls", "value": 13},
       {"type": "Corner Kicks", "value": 2}, {"type": "Ball Possession", "value": "42%"}, {"type": "Yellow Cards", "value": 4},
       {"type": "Red Cards", "value": null}, {"type": "Total passes", "value": 330}, {"type": "Passes accurate", "value": 260},
       {"type": "Passes %", "value": "79%"}, {"type": "expected_goals", "value": "0.45"},
       {"type": "goals_prevented", "value": "-0.60"}]'::jsonb,
     '2030-09-01T00:00:00Z'),
    (995007,
     '[{"type": "Shots on Goal", "value": 5}, {"type": "Total Shots", "value": 13}, {"type": "Fouls", "value": null},
       {"type": "Corner Kicks", "value": 5}, {"type": "Ball Possession", "value": "47%"}, {"type": "Yellow Cards", "value": 1},
       {"type": "Red Cards", "value": null}, {"type": "Total passes", "value": 430}, {"type": "Passes accurate", "value": 380},
       {"type": "Passes %", "value": "88%"}, {"type": "expected_goals", "value": "1.65"},
       {"type": "goals_prevented", "value": "0.00"}]'::jsonb,
     '[{"type": "Shots on Goal", "value": 5}, {"type": "Total Shots", "value": 11}, {"type": "Fouls", "value": 9},
       {"type": "Corner Kicks", "value": 4}, {"type": "Ball Possession", "value": "53%"}, {"type": "Yellow Cards", "value": 2},
       {"type": "Red Cards", "value": 1}, {"type": "Total passes", "value": 480}, {"type": "Passes accurate", "value": 430},
       {"type": "Passes %", "value": "90%"}, {"type": "expected_goals", "value": "1.40"},
       {"type": "goals_prevented", "value": "-0.40"}]'::jsonb,
     '2030-09-15T00:00:00Z'),
    (995009,
     '[{"type": "Shots on Goal", "value": 7}, {"type": "Total Shots", "value": 18}, {"type": "Fouls", "value": 6},
       {"type": "Corner Kicks", "value": 8}, {"type": "Ball Possession", "value": "64%"}, {"type": "Yellow Cards", "value": null},
       {"type": "Red Cards", "value": null}, {"type": "Total passes", "value": 560}, {"type": "Passes accurate", "value": 510},
       {"type": "expected_goals", "value": "2.10"}, {"type": "Free Kicks", "value": 13}]'::jsonb,
     '[{"type": "Shots on Goal", "value": 1}, {"type": "Total Shots", "value": 5}, {"type": "Fouls", "value": 12},
       {"type": "Corner Kicks", "value": 2}, {"type": "Ball Possession", "value": "36%"}, {"type": "Yellow Cards", "value": 2},
       {"type": "Red Cards", "value": null}, {"type": "Total passes", "value": 300}, {"type": "Passes accurate", "value": 230},
       {"type": "expected_goals", "value": "0.35"}, {"type": "Free Kicks", "value": 7}]'::jsonb,
     '2030-09-22T00:00:00Z'),
    (995010,
     '[{"type": "Shots on Goal", "value": 2}, {"type": "Total Shots", "value": 9}, {"type": "Fouls", "value": 10},
       {"type": "Corner Kicks", "value": 3}, {"type": "Ball Possession", "value": "45%"}, {"type": "Yellow Cards", "value": 3},
       {"type": "Red Cards", "value": null}, {"type": "Total passes", "value": 380}, {"type": "Passes accurate", "value": 310},
       {"type": "Passes %", "value": "82%"}, {"type": "expected_goals", "value": "0.80"},
       {"type": "goals_prevented", "value": "0.20"}]'::jsonb,
     '[{"type": "Shots on Goal", "value": 4}, {"type": "Total Shots", "value": 12}, {"type": "Fouls", "value": 8},
       {"type": "Corner Kicks", "value": 5}, {"type": "Ball Possession", "value": "55%"}, {"type": "Yellow Cards", "value": 1},
       {"type": "Red Cards", "value": null}, {"type": "Total passes", "value": 470}, {"type": "Passes accurate", "value": 420},
       {"type": "Passes %", "value": "89%"}, {"type": "expected_goals", "value": "1.25"},
       {"type": "goals_prevented", "value": "0.40"}]'::jsonb,
     '2030-09-29T00:00:00Z'),
    -- 빠지는 경기의 통계: 값이 커서 잘못 세면 바로 드러난다
    (995008,
     '[{"type": "Total Shots", "value": 99}, {"type": "Fouls", "value": 99}, {"type": "expected_goals", "value": "9.99"}]'::jsonb,
     '[{"type": "Total Shots", "value": 99}, {"type": "Fouls", "value": 99}, {"type": "expected_goals", "value": "9.99"}]'::jsonb,
     '2030-09-15T00:00:00Z'),
    (995012,
     '[{"type": "Total Shots", "value": 99}, {"type": "Fouls", "value": 99}, {"type": "expected_goals", "value": "9.99"}]'::jsonb,
     '[{"type": "Total Shots", "value": 99}, {"type": "Fouls", "value": 99}, {"type": "expected_goals", "value": "9.99"}]'::jsonb,
     '2029-09-02T00:00:00Z')
ON CONFLICT (match_id) DO NOTHING;

-- 선수 (A 소속 6명 + 짝 있는 다른 팀 선수는 없음). 이름은 가짜
INSERT INTO players (player_id, team_id, web_name, name_ko, position, status, minutes, apifootball_id)
VALUES
    (99901, 57, 'Alpha', '알파', 'MID', 'a', 450, 930001),
    (99902, 57, 'Bravo', NULL, 'FWD', 'a', 450, 930002),
    (99903, 57, 'Charlie', '찰리', 'DEF', 'd', 450, 930003),
    (99904, 57, 'Delta', '델타', 'MID', 'a', 450, 930004),
    (99905, 57, 'Echo', '에코', 'GKP', 'a', 450, 930005),
    (99906, 57, 'Foxtrot', '폭스트롯', 'MID', 'u', 450, 930006)
ON CONFLICT (player_id) DO NOTHING;

-- 선수 경기 기록 (선수 페이지 matchLog). Delta는 995003을 B(64) 소속으로 뛰었다
INSERT INTO player_match_stats (player_id, match_id, team_id, started, minutes)
SELECT v.player_id, v.match_id, v.team_id, true, 90
FROM (VALUES
    (99901, 995001, 57), (99901, 995004, 57), (99901, 995007, 57), (99901, 995009, 57), (99901, 995010, 57),
    (99901, 995012, 57),
    (99902, 995001, 57), (99902, 995004, 57), (99902, 995007, 57), (99902, 995009, 57), (99902, 995010, 57),
    (99903, 995001, 57), (99903, 995004, 57), (99903, 995007, 57), (99903, 995009, 57), (99903, 995010, 57),
    (99904, 995003, 64), (99904, 995004, 57), (99904, 995007, 57), (99904, 995009, 57), (99904, 995010, 57),
    (99905, 995001, 57), (99905, 995004, 57), (99905, 995007, 57), (99905, 995009, 57), (99905, 995010, 57),
    (99906, 995001, 57), (99906, 995004, 57), (99906, 995007, 57), (99906, 995009, 57), (99906, 995010, 57)
) AS v (player_id, match_id, team_id)
ON CONFLICT (player_id, match_id) DO NOTHING;

-- 평점. 같은 (경기, 팀)은 같은 fetched_at(가장 새 원본). 94xxxx는 짝 없는 다른 팀 선수
INSERT INTO match_player_ratings (match_id, apifootball_player_id, team_id, apifootball_name, minutes, rating, fetched_at)
VALUES
    -- A 995001: (7.00 + 8.00 + 8.50 + 7.40 + 9.00 + 6.00) / 6 = 7.65
    (995001, 930001, 57, 'Alpha', 90, 7.00, '2030-08-18T00:00:00Z'),
    (995001, 930002, 57, 'Bravo', 90, 8.00, '2030-08-18T00:00:00Z'),
    (995001, 930003, 57, 'Charlie', 90, 8.50, '2030-08-18T00:00:00Z'),
    (995001, 930005, 57, 'Echo', 90, 7.40, '2030-08-18T00:00:00Z'),
    (995001, 930006, 57, 'Foxtrot', 90, 9.00, '2030-08-18T00:00:00Z'),
    (995001, 939001, 57, 'R. Unlinked', 20, 6.00, '2030-08-18T00:00:00Z'),
    -- B 995001: 7.00
    (995001, 940001, 64, 'B. One', 90, 6.80, '2030-08-18T00:00:00Z'),
    (995001, 940002, 64, 'B. Two', 90, 7.20, '2030-08-18T00:00:00Z'),
    -- C·D 995002: 7.20, 6.50
    (995002, 950001, 65, 'C. One', 90, 7.10, '2030-08-18T00:00:00Z'),
    (995002, 950002, 65, 'C. Two', 90, 7.30, '2030-08-18T00:00:00Z'),
    (995002, 960001, 66, 'D. One', 90, 6.50, '2030-08-18T00:00:00Z'),
    -- B·C 995003: B (Delta 9.00 + 6.00) / 2 = 7.50, C 7.80
    (995003, 930004, 64, 'Delta', 90, 9.00, '2030-08-25T00:00:00Z'),
    (995003, 940001, 64, 'B. One', 90, 6.00, '2030-08-25T00:00:00Z'),
    (995003, 950001, 65, 'C. One', 90, 7.60, '2030-08-25T00:00:00Z'),
    (995003, 950002, 65, 'C. Two', 90, 8.00, '2030-08-25T00:00:00Z'),
    -- D·A 995004: D 7.00, A (8.00 + 7.00 + 7.50 + 7.40 + 9.00) / 5 = 7.78 (Charlie는 뛰었지만 평점 null)
    (995004, 960001, 66, 'D. One', 90, 6.90, '2030-08-25T00:00:00Z'),
    (995004, 960002, 66, 'D. Two', 90, 7.10, '2030-08-25T00:00:00Z'),
    (995004, 930001, 57, 'Alpha', 90, 8.00, '2030-08-25T00:00:00Z'),
    (995004, 930002, 57, 'Bravo', 90, 7.00, '2030-08-25T00:00:00Z'),
    (995004, 930003, 57, 'Charlie', 90, NULL, '2030-08-25T00:00:00Z'),
    (995004, 930004, 57, 'Delta', 90, 7.50, '2030-08-25T00:00:00Z'),
    (995004, 930005, 57, 'Echo', 90, 7.40, '2030-08-25T00:00:00Z'),
    (995004, 930006, 57, 'Foxtrot', 90, 9.00, '2030-08-25T00:00:00Z'),
    -- C·A 995007: C 7.00, A (6.50 + 7.00 + 8.50 + 7.50 + 7.40 + 9.00) / 6 = 7.65
    (995007, 950001, 65, 'C. One', 90, 7.00, '2030-09-15T00:00:00Z'),
    (995007, 930001, 57, 'Alpha', 90, 6.50, '2030-09-15T00:00:00Z'),
    (995007, 930002, 57, 'Bravo', 90, 7.00, '2030-09-15T00:00:00Z'),
    (995007, 930003, 57, 'Charlie', 90, 8.50, '2030-09-15T00:00:00Z'),
    (995007, 930004, 57, 'Delta', 90, 7.50, '2030-09-15T00:00:00Z'),
    (995007, 930005, 57, 'Echo', 90, 7.40, '2030-09-15T00:00:00Z'),
    (995007, 930006, 57, 'Foxtrot', 90, 9.00, '2030-09-15T00:00:00Z'),
    -- A·D 995009: A (7.50 + 7.50 + 8.50 + 7.50 + 7.40 + 9.00) / 6 = 7.90, D 6.20 (D. Two는 평점 null).
    -- 939002 'Old Raw'는 더 옛 원본(fetched_at이 앞섬)에만 있던 행이라 뷰에서 빠진다
    (995009, 930001, 57, 'Alpha', 90, 7.50, '2030-09-22T00:00:00Z'),
    (995009, 930002, 57, 'Bravo', 90, 7.50, '2030-09-22T00:00:00Z'),
    (995009, 930003, 57, 'Charlie', 90, 8.50, '2030-09-22T00:00:00Z'),
    (995009, 930004, 57, 'Delta', 90, 7.50, '2030-09-22T00:00:00Z'),
    (995009, 930005, 57, 'Echo', 90, 7.40, '2030-09-22T00:00:00Z'),
    (995009, 930006, 57, 'Foxtrot', 90, 9.00, '2030-09-22T00:00:00Z'),
    (995009, 939002, 57, 'Old Raw', 10, 1.00, '2030-09-21T20:00:00Z'),
    (995009, 960001, 66, 'D. One', 90, 6.20, '2030-09-22T00:00:00Z'),
    (995009, 960002, 66, 'D. Two', 15, NULL, '2030-09-22T00:00:00Z'),
    -- B·A 995010: B 6.50, A (7.25 + 6.75 + 8.50 + 7.50 + 7.40 + 9.00) / 6 = 7.7333…
    (995010, 940001, 64, 'B. One', 90, 6.40, '2030-09-29T00:00:00Z'),
    (995010, 940002, 64, 'B. Two', 90, 6.60, '2030-09-29T00:00:00Z'),
    (995010, 930001, 57, 'Alpha', 90, 7.25, '2030-09-29T00:00:00Z'),
    (995010, 930002, 57, 'Bravo', 90, 6.75, '2030-09-29T00:00:00Z'),
    (995010, 930003, 57, 'Charlie', 90, 8.50, '2030-09-29T00:00:00Z'),
    (995010, 930004, 57, 'Delta', 90, 7.50, '2030-09-29T00:00:00Z'),
    (995010, 930005, 57, 'Echo', 90, 7.40, '2030-09-29T00:00:00Z'),
    (995010, 930006, 57, 'Foxtrot', 90, 9.00, '2030-09-29T00:00:00Z'),
    -- 빠지는 경기의 평점: 점수 없는 995008, 2029 시즌 995012
    (995008, 940001, 64, 'B. One', 90, 1.00, '2030-09-15T00:00:00Z'),
    (995012, 930001, 57, 'Alpha', 90, 1.00, '2029-09-02T00:00:00Z')
ON CONFLICT (match_id, apifootball_player_id) DO NOTHING;

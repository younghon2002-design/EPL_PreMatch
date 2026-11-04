-- 적용된 마이그레이션은 수정하지 않는다. 변경은 V3부터 새 파일로
-- 원본: backend/src/main/resources/seed/teams.csv (20행). 빈 칸은 NULL, aliases는 기본값, active는 true

INSERT INTO teams (team_id, name, short_name, tla, name_ko, crest_url, fpl_code, fpl_id, clubelo_name, apifootball_id, active) VALUES
    (1044, 'AFC Bournemouth', 'Bournemouth', 'BOU', 'AFC 본머스', 'https://crests.football-data.org/bournemouth.png', 91, 3, NULL, 35, true),
    (57, 'Arsenal FC', 'Arsenal', 'ARS', '아스널', 'https://crests.football-data.org/57.png', 3, 1, NULL, 42, true),
    (58, 'Aston Villa FC', 'Aston Villa', 'AVL', '애스턴 빌라', 'https://crests.football-data.org/58.png', 7, 2, NULL, 66, true),
    (402, 'Brentford FC', 'Brentford', 'BRE', '브렌트퍼드', 'https://crests.football-data.org/402.png', 94, 4, NULL, 55, true),
    (397, 'Brighton & Hove Albion FC', 'Brighton Hove', 'BHA', '브라이턴', 'https://crests.football-data.org/397.png', 36, 5, NULL, 51, true),
    (61, 'Chelsea FC', 'Chelsea', 'CHE', '첼시', 'https://crests.football-data.org/61.png', 8, 6, NULL, 49, true),
    (1076, 'Coventry City FC', 'Coventry City', 'COV', '코번트리 시티', 'https://crests.football-data.org/1076.png', 9, 7, NULL, 1346, true),
    (354, 'Crystal Palace FC', 'Crystal Palace', 'CRY', '크리스털 팰리스', 'https://crests.football-data.org/354.png', 31, 8, NULL, 52, true),
    (62, 'Everton FC', 'Everton', 'EVE', '에버턴', 'https://crests.football-data.org/62.png', 11, 9, NULL, 45, true),
    (63, 'Fulham FC', 'Fulham', 'FUL', '풀럼', 'https://crests.football-data.org/63.png', 54, 10, NULL, 36, true),
    (322, 'Hull City AFC', 'Hull City', 'HUL', '헐 시티', 'https://crests.football-data.org/322.png', 88, 11, NULL, 64, true),
    (349, 'Ipswich Town FC', 'Ipswich Town', 'IPS', '입스위치 타운', 'https://crests.football-data.org/349.png', 40, 12, NULL, 57, true),
    (341, 'Leeds United FC', 'Leeds United', 'LEE', '리즈 유나이티드', 'https://crests.football-data.org/341.png', 2, 13, NULL, 63, true),
    (64, 'Liverpool FC', 'Liverpool', 'LIV', '리버풀', 'https://crests.football-data.org/64.png', 14, 14, NULL, 40, true),
    (65, 'Manchester City FC', 'Man City', 'MCI', '맨체스터 시티', 'https://crests.football-data.org/65.png', 43, 15, NULL, 50, true),
    (66, 'Manchester United FC', 'Man United', 'MUN', '맨체스터 유나이티드', 'https://crests.football-data.org/66.png', 1, 16, NULL, 33, true),
    (67, 'Newcastle United FC', 'Newcastle', 'NEW', '뉴캐슬 유나이티드', 'https://crests.football-data.org/67.png', 4, 17, NULL, 34, true),
    (351, 'Nottingham Forest FC', 'Nottingham', 'NOT', '노팅엄 포리스트', 'https://crests.football-data.org/351.png', 17, 18, NULL, 65, true),
    (71, 'Sunderland AFC', 'Sunderland', 'SUN', '선덜랜드', 'https://crests.football-data.org/71.png', 56, 20, NULL, 746, true),
    (73, 'Tottenham Hotspur FC', 'Tottenham', 'TOT', '토트넘 홋스퍼', 'https://crests.football-data.org/73.png', 6, 19, NULL, 47, true);

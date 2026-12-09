-- 선수 검색(12-09) 테스트 전용 가짜 선수. PlayerSearchApiTests만 쓰고, 끝나면 player-search-cleanup.sql로 지운다
-- (같은 DB를 쓰는 다른 테스트의 스쿼드·순위에 섞이지 않게). 이름은 실제 선수 표기를 흉내 냈지만 기록은 가짜다.
-- 여러 번 실행해도 되도록 이미 있는 행은 건너뛴다. 팀은 V2 시드의 실제 팀(57 아스널, 64 리버풀, 66 맨유, 397 브라이턴)
INSERT INTO players (player_id, team_id, web_name, first_name, second_name, known_name, name_ko, position, status,
                     minutes, apifootball_id)
VALUES
    -- '사카': 정확(부카요 사카) → 앞부분(사카모토, 출전 더 많음) → 중간(이사카, 출전 가장 많음). 사카이(u)·사카타(n)는 빠진다
    (99801, 57, 'Saka', 'Bukayo', 'Saka', NULL, '부카요 사카', 'MID', 'a', 1500, 1460),
    (99802, 397, 'Sakamoto', 'Tatsuhiro', 'Sakamoto', NULL, '사카모토 다쓰히로', 'MID', 'a', 2000, NULL),
    (99803, 64, 'Isaka', 'Momo', 'Isaka', NULL, '이사카 모모', 'FWD', 'a', 5000, NULL),
    (99804, 66, 'Sakai', 'Hiroki', 'Sakai', NULL, '사카이 히로키', 'DEF', 'u', 3000, NULL),
    (99805, 66, 'Sakata', 'Ren', 'Sakata', NULL, '사카타 렌', 'DEF', 'n', 3000, NULL),
    -- 악센트: Ø·ö(NFKD로 나뉨)·Đ·ß(나뉘지 않음). Đorđević은 한글 이름이 없다(null)
    (99806, 57, 'Ødegaard', 'Martin', 'Ødegaard', NULL, '마르틴 외데고르', 'MID', 'a', 1200, NULL),
    (99807, 57, 'Gyökeres', 'Viktor', 'Gyökeres', NULL, '빅토르 요케레스', 'FWD', 'd', 1100, NULL),
    (99808, 397, 'Đorđević', 'Nikola', 'Đorđević', NULL, NULL, 'DEF', 'i', 300, NULL),
    (99809, 397, 'Weißmann', 'Jonas', 'Weißmann', NULL, '요나스 바이스만', 'FWD', 's', 200, NULL),
    -- 띄어쓰기: web_name이 이름(Virgil)이라 성(van Dijk)·한글 이름(버질 반 다이크)으로 찾아야 한다
    (99810, 64, 'Virgil', 'Virgil', 'van Dijk', NULL, '버질 반 다이크', 'DEF', 'a', 1800, NULL),
    -- 점이 든 web_name과 FPL 표시 이름(known_name)
    (99811, 66, 'B.Fernandes', 'Bruno', 'Borges Fernandes', 'Bruno Fernandes', '브루노 페르난데스', 'MID', 'a', 1700, NULL),
    -- status가 NULL이면 스쿼드 기준(inSquad)처럼 남긴다
    (99812, 64, 'Nullstat', NULL, 'Nullstat', NULL, '널스탯', 'GKP', NULL, 0, NULL),
    -- 정렬·최대 개수: 'qx'로 시작하는 10명(모두 앞부분 일치). 출전 시간 → web_name → id 순
    (99821, 57, 'Qxbeta', NULL, NULL, NULL, NULL, 'MID', 'a', 900, NULL),
    (99822, 57, 'Qxalpha', NULL, NULL, NULL, NULL, 'MID', 'a', 900, NULL),
    (99824, 57, 'Qxsame', NULL, NULL, NULL, NULL, 'MID', 'a', 800, NULL),
    (99823, 57, 'Qxsame', NULL, NULL, NULL, NULL, 'MID', 'a', 800, NULL),
    (99825, 57, 'Qxgamma', NULL, NULL, NULL, NULL, 'MID', 'a', 1000, NULL),
    (99826, 57, 'Qxdelta', NULL, NULL, NULL, NULL, 'MID', 'a', 700, NULL),
    (99827, 57, 'Qxeps', NULL, NULL, NULL, NULL, 'MID', 'a', 600, NULL),
    (99828, 57, 'Qxzeta', NULL, NULL, NULL, NULL, 'MID', 'a', 500, NULL),
    (99829, 57, 'Qxeta', NULL, NULL, NULL, NULL, 'MID', 'a', 400, NULL),
    (99830, 57, 'Qxtheta', NULL, NULL, NULL, NULL, 'MID', 'a', 300, NULL)
ON CONFLICT (player_id) DO NOTHING;

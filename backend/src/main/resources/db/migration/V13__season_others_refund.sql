-- 적용된 마이그레이션은 수정하지 않는다. 변경은 새 번호 파일로
-- C2 규칙 변경(11-30, 새 게임 화면): 시즌 특별 예측 선택지에서 '그 외 팀'(team_id 0)이 빠졌다(SeasonOptions 상위 7팀).
-- 대기 중인 그 외 팀 예측은 '규칙 변경으로 환불'한다: 참여 포인트를 돌려주고(refund) 예측을 지운다(경기 연기·취소 반환과 같은 모양).
-- 한 번만: Flyway가 이 파일을 한 번만 적용한다(서버 여러 대여도 advisory 잠금, FlywayConcurrentMigrateTests) → 아래 1의 프로필 잠금 →
-- 2의 조건부 DELETE(대기 중인 그 외 팀만) → 거래 내역 유일 키 (profile_id, ref_key) = (프로필, 'rule:season-others').
-- 키가 이미 있으면 이 파일 전체가 실패한다(조용히 두 번 주지 않는다). 그다음 3의 CHECK team_id > 0이 새 그 외 팀 예측을 막는다
-- (교체 중 옛 서버의 그 외 팀 저장은 500). 대기가 아닌 그 외 팀 예측이 있으면 3이 실패해 전체가 되돌아간다(시즌 정산이 없어
-- 생길 수 없지만, 있으면 넘어가지 않고 멈춘다). 순이익(profit)·first_pick_at은 그대로(시즌 예측은 정산된 적이 없다).
-- 잠금을 3초 넘게 기다리면 실패한다(V12와 같은 이유: 시작이 멈추느니 새 서버가 뜨지 않고 옛 서버가 남는다. 다음 시작 때 다시).
-- 기다리는 동안 1에서 이미 잡은 프로필의 쓰기가 멈추고, 실패하면 다시 시작할 때마다 되풀이되므로 짧게 둔다(11-30 리뷰 M2).
-- 일반 SQL과 -- 주석만 쓴다(lambdas/tests/conftest.py의 분할기). 분할기는 문장마다 자동 커밋이라 거기서는 SET LOCAL·행 잠금이
-- 효과가 없고 표가 비어 있어 문제없다. LOCK TABLE은 트랜잭션 밖에서 오류라 쓰지 않고 1의 행 잠금으로 같은 일을 한다.

SET LOCAL lock_timeout = '3s';

-- 1. 지금 있는 프로필의 게임 쓰기를 이 트랜잭션이 끝날 때까지 멈춘다: 그 프로필을 모두 profile_id 순으로 잠근다(앱과 같은 순서
--    '프로필 먼저'). 포인트를 바꾸는 쓰기는 모두 프로필 행을 먼저 잠그므로 진행 중인 것은 끝나길 기다리고, 새것은 이 트랜잭션을
--    기다린다. 읽기는 그대로. 이 문장 뒤에 가입한 프로필은 잠기지 않는다(11-30 리뷰 L1): 그 프로필이 옛 서버에서 그 외 팀을 저장해
--    2보다 먼저 커밋되면 2가 함께 환불하고, 2 뒤에 커밋되면 3의 CHECK 검증이 잡아 이 파일 전체가 되돌아간다(다음 시작 때 다시).
--    2와 엇갈리면 데드락이 날 수 있고 그때는 한쪽이 되돌려진다. 어느 경우도 두 번 환불되거나 환불 없이 남지 않는다
SELECT count(*) AS locked_profiles FROM (SELECT profile_id FROM game_profiles ORDER BY profile_id FOR NO KEY UPDATE) AS locked;

-- 2. 대기 중인 그 외 팀 예측: 지우고 → 프로필마다 합쳐 잔액에 더하고 → 거래 내역 한 줄(balance_after = 더한 뒤 잔액).
--    시각은 clock_timestamp(): now()(트랜잭션 시작 시각)면 1에서 기다린 사이 커밋된 앱 거래보다 이른 시각이 된다(11-30 리뷰 L5)
WITH refunded AS (
    DELETE FROM game_season_picks WHERE team_id = 0 AND status = 'pending'
    RETURNING profile_id, stake
), per_profile AS (
    SELECT profile_id, sum(stake)::int AS stake FROM refunded GROUP BY profile_id
), credited AS (
    UPDATE game_profiles p SET balance = p.balance + r.stake
    FROM per_profile r WHERE p.profile_id = r.profile_id
    RETURNING p.profile_id, p.balance, r.stake
)
INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
SELECT profile_id, clock_timestamp(), 'refund', '규칙 변경으로 환불 · 시즌 특별 예측(그 외 팀) 참여 포인트 반환', stake, balance,
       'rule:season-others'
FROM credited;

-- 3. 이제 그 외 팀은 없다
ALTER TABLE game_season_picks DROP CONSTRAINT game_season_picks_team_check;
ALTER TABLE game_season_picks ADD CONSTRAINT game_season_picks_team_check CHECK (team_id > 0);

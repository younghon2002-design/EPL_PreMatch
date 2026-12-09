-- 적용된 마이그레이션은 수정하지 않는다. 변경은 새 번호 파일로
-- C2 규칙 변경(12-09, 팀원 화면 PR #7 frontend/src/lib/points.js): 참여 포인트를 경기·시즌 예측 모두 10~50,000P, 10P 단위로
-- (PickService.STAKE와 같다). 전에는 경기 10~500P(V12), 시즌 100·300·500·1000(V11).
-- CHECK를 넓히기만 한다: 이미 저장된 옛 값(경기 50·100·300·500과 10~500의 10 단위, 시즌 100·300·500·1000)이 모두 새 범위 안이라
-- 새 CHECK 검증을 통과하고, 교체하는 동안 옛 서버의 저장(경기 ≤ 500, 시즌 목록)도 그대로 된다.
-- 잠금 순서는 game_picks → game_season_picks: 앱의 시즌 저장도 같은 트랜잭션에서 game_picks(정산)를 먼저 읽고 시즌 표를 쓴다.
-- 잠금을 3초 넘게 기다리면 실패한다(V12와 같은 이유: 시작이 멈추느니 새 서버가 뜨지 않고 옛 서버가 남는다. 다음 시작 때 다시).
-- SET LOCAL은 Flyway가 이 파일을 감싼 트랜잭션 안에서만 산다.
-- 일반 SQL과 -- 주석만 쓴다(lambdas/tests/conftest.py의 분할기). 분할기는 문장마다 자동 커밋이라 거기서는 SET LOCAL이 경고만 낸다.

SET LOCAL lock_timeout = '3s';

ALTER TABLE game_picks DROP CONSTRAINT game_picks_stake_check;
ALTER TABLE game_picks ADD CONSTRAINT game_picks_stake_check CHECK (stake BETWEEN 10 AND 50000 AND stake % 10 = 0);

ALTER TABLE game_season_picks DROP CONSTRAINT game_season_picks_stake_check;
ALTER TABLE game_season_picks ADD CONSTRAINT game_season_picks_stake_check
    CHECK (stake BETWEEN 10 AND 50000 AND stake % 10 = 0);

-- 적용된 마이그레이션은 수정하지 않는다. 변경은 새 번호 파일로
-- C2 규칙 변경(11-30, 새 게임 화면): 경기 예측 참여 포인트 50·100·300·500 → 10~500P, 10P 단위(PickService.isMatchStake와 같다).
-- V11의 CHECK를 넓히기만 한다: 옛 값도 새 범위 안이라 교체하는 동안 옛 서버의 저장도 그대로 된다. 시즌 예측(100·300·500·1000)은 그대로.
-- 배포 때 옛 서버가 도는 동안 새 서버가 실행한다. 잠금(game_picks ACCESS EXCLUSIVE)을 오래 기다려 시작이 멈추느니 3초 뒤 실패한다
-- (새 서버가 뜨지 않고 옛 서버가 남는다. 다음 시작 때 다시 시도). 기다리는 동안 뒤에 오는 game_picks 읽기·쓰기도 그 뒤에 줄을 서고
-- 실패하면 systemd가 다시 시작할 때마다 되풀이되므로 짧게 둔다(11-30 리뷰 M2). SET LOCAL은 Flyway가 이 파일을 감싼 트랜잭션 안에서만 산다.
-- 이 파일은 lambdas/tests/conftest.py의 SQL 분할기도 읽으므로 일반 SQL과 -- 주석만 쓴다(DO 블록·세미콜론 든 문자열 금지).
-- 분할기는 문장마다 자동 커밋으로 돌려 SET LOCAL은 거기서 경고만 내고 아무 일도 하지 않는다.

SET LOCAL lock_timeout = '3s';

ALTER TABLE game_picks DROP CONSTRAINT game_picks_stake_check;
ALTER TABLE game_picks ADD CONSTRAINT game_picks_stake_check CHECK (stake BETWEEN 10 AND 500 AND stake % 10 = 0);

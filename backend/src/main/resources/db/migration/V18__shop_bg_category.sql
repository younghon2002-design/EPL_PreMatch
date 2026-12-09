-- 적용된 마이그레이션은 수정하지 않는다. 변경은 새 번호 파일로
-- 치장(12-09 시안, 팀원 PR #7 shopItems.js): 새 분류 bg(프로필 배경). V11의 분류 CHECK를 넓히기만 한다(ShopCatalog.CATEGORIES와 같다).
-- 옛 값도 새 목록 안이라 교체하는 동안 옛 서버의 구매·장착도 그대로 된다. category varchar(8)은 'bg'가 들어가 그대로 둔다.
-- 잠금(game_owned_items ACCESS EXCLUSIVE)을 오래 기다려 시작이 멈추느니 3초 뒤 실패한다(V12와 같은 이유: 새 서버가 뜨지 않고 옛
-- 서버가 남는다. 다음 시작 때 다시). SET LOCAL은 Flyway가 이 파일을 감싼 트랜잭션 안에서만 산다.
-- 이 파일은 lambdas/tests/conftest.py의 SQL 분할기도 읽으므로 일반 SQL과 -- 주석만 쓴다(DO 블록·세미콜론 든 문자열 금지).
-- 분할기는 문장마다 자동 커밋으로 돌려 SET LOCAL은 거기서 경고만 내고 아무 일도 하지 않는다.

SET LOCAL lock_timeout = '3s';

ALTER TABLE game_owned_items DROP CONSTRAINT game_owned_items_category_check;
ALTER TABLE game_owned_items ADD CONSTRAINT game_owned_items_category_check
    CHECK (category IN ('frame', 'emblem', 'title', 'name', 'bg'));

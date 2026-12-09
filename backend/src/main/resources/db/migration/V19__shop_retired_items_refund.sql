-- 적용된 마이그레이션은 수정하지 않는다. 변경은 새 번호 파일로
-- 치장 12-09(팀원 PR #7 shopItems.js): 육각 휘장(e-hex)·오버 2.5 장인(t-over)이 목록에서 빠졌다. 가진 사람에게는 산 값을 돌려주고
-- (refund) 보유 행을 지운다. 장착 중이던 행도 같이 지워져 그 분류는 장착 없음이 된다. V13('그 외 팀' 환불)과 같은 틀이다.
-- 돌려주는 값은 카탈로그 가격이 아니라 거래 내역의 실제 구매가다. 구매 내역에는 아이템 id가 없다(ref_key NULL, 아이템 열 없음:
-- ShopService.purchase). 그래서 구매 문구 '꾸미기 상점 · <이름> 구매'(11-27부터 바뀐 적 없음, type 'shop')로 찾는다.
-- 한 번만: Flyway가 이 파일을 한 번만 적용한다(서버 여러 대여도 advisory 잠금) → 아래 1의 프로필 잠금 → 2의 DELETE(그 행이 있을
-- 때만 환불) → 거래 내역 유일 키 (profile_id, ref_key) = (프로필, 'retire:<아이템 id>'). 키가 이미 있으면 이 파일 전체가 실패한다.
-- 멈추는 경우(조용히 넘어가지 않고 전체가 되돌아간다): 같은 아이템 구매 내역이 두 줄 이상(2의 스칼라 서브쿼리 오류), 구매 내역이
-- 없는 보유 행(2가 지우지 않고 남겨 3의 CHECK 검증에서 실패). 둘 다 앱으로는 생길 수 없다(이미 가진 것은 못 사고, 구매와 보유 행은
-- 한 트랜잭션). 3의 CHECK는 교체 중 옛 서버가 두 아이템을 다시 파는 것도 막는다(옛 서버 구매는 500).
-- 잠금을 3초 넘게 기다리면 실패한다(V12·V13과 같은 이유: 시작이 멈추느니 새 서버가 뜨지 않고 옛 서버가 남는다. 다음 시작 때 다시).
-- 일반 SQL과 -- 주석만 쓴다(lambdas/tests/conftest.py의 분할기). 분할기는 문장마다 자동 커밋이라 거기서는 SET LOCAL·행 잠금이
-- 효과가 없고 표가 비어 있어 문제없다.

SET LOCAL lock_timeout = '3s';

-- 1. 지금 있는 프로필의 게임 쓰기를 이 트랜잭션이 끝날 때까지 멈춘다(V13 1과 같다: 앱과 같은 순서 '프로필 먼저', profile_id 순).
--    이 문장 뒤에 가입한 프로필이 옛 서버에서 두 아이템을 사면: 2보다 먼저 커밋되면 2가 함께 환불하고, 2 뒤에 커밋되면 3의 CHECK
--    검증이 잡아 이 파일 전체가 되돌아간다(다음 시작 때 다시)
SELECT count(*) AS locked_profiles FROM (SELECT profile_id FROM game_profiles ORDER BY profile_id FOR NO KEY UPDATE) AS locked;

-- 2. 아이템마다 한 문장(한 프로필이 둘 다 가졌으면 e-hex, t-over 순서로 두 줄이 차례로 쌓인다):
--    구매 내역이 있는 보유 행을 장착 여부와 상관없이 지우고 → 그 구매가(-delta)를 잔액에 더하고 → 거래 내역 한 줄
--    (balance_after = 더한 뒤 잔액, profile_id 순). 시각은 clock_timestamp()(V13 2와 같은 이유: 1에서 기다린 사이 커밋된 앱 거래보다
--    늦게)
WITH removed AS (
    DELETE FROM game_owned_items i
    WHERE i.item_id = 'e-hex'
      AND EXISTS (SELECT 1 FROM game_ledger l WHERE l.profile_id = i.profile_id AND l.type = 'shop'
                    AND l.text = '꾸미기 상점 · 육각 휘장 구매')
    RETURNING i.profile_id
), paid AS (
    SELECT r.profile_id,
           (SELECT -l.delta FROM game_ledger l WHERE l.profile_id = r.profile_id AND l.type = 'shop'
              AND l.text = '꾸미기 상점 · 육각 휘장 구매') AS amount
    FROM removed r
), credited AS (
    UPDATE game_profiles p SET balance = p.balance + a.amount
    FROM paid a WHERE p.profile_id = a.profile_id
    RETURNING p.profile_id, p.balance, a.amount
)
INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
SELECT profile_id, clock_timestamp(), 'refund', '치장 판매 종료로 환불 · 육각 휘장', amount, balance, 'retire:e-hex'
FROM credited ORDER BY profile_id;

WITH removed AS (
    DELETE FROM game_owned_items i
    WHERE i.item_id = 't-over'
      AND EXISTS (SELECT 1 FROM game_ledger l WHERE l.profile_id = i.profile_id AND l.type = 'shop'
                    AND l.text = '꾸미기 상점 · 오버 2.5 장인 구매')
    RETURNING i.profile_id
), paid AS (
    SELECT r.profile_id,
           (SELECT -l.delta FROM game_ledger l WHERE l.profile_id = r.profile_id AND l.type = 'shop'
              AND l.text = '꾸미기 상점 · 오버 2.5 장인 구매') AS amount
    FROM removed r
), credited AS (
    UPDATE game_profiles p SET balance = p.balance + a.amount
    FROM paid a WHERE p.profile_id = a.profile_id
    RETURNING p.profile_id, p.balance, a.amount
)
INSERT INTO game_ledger (profile_id, created_at, type, text, delta, balance_after, ref_key)
SELECT profile_id, clock_timestamp(), 'refund', '치장 판매 종료로 환불 · 오버 2.5 장인', amount, balance, 'retire:t-over'
FROM credited ORDER BY profile_id;

-- 3. 이제 두 아이템은 아무도 가질 수 없다(남은 행이 있으면 여기서 실패해 전체가 되돌아간다)
ALTER TABLE game_owned_items ADD CONSTRAINT game_owned_items_retired_check CHECK (item_id NOT IN ('e-hex', 't-over'));

-- player-search-seed.sql이 넣은 선수를 지운다 (PlayerSearchApiTests가 끝난 뒤)
DELETE FROM players WHERE player_id BETWEEN 99801 AND 99899;

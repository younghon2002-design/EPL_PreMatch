package com.eplprematch.backend.game;

/** 쿠키로 확인한 지금의 프로필. tokenHash는 그 세션의 키(로그아웃·다른 세션 끊기에 쓴다) */
record GameUser(long profileId, String nickname, byte[] tokenHash) {
}

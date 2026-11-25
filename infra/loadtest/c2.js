// C2(예측 게임) 쓰기 자리. 8-b k6는 읽기만이라 아직 비어 있다 (11-25 결정: C2가 생기면 예측 제출을 붙인다).
//
// C2는 토큰 방식이라 어느 서버로 가도 이어진다(무상태): joinGame이 받은 토큰을 submitPrediction 요청에 싣는다.
// ALB가 요청을 아무 인스턴스로 보내도 되므로 고정 세션(sticky)이 필요 없다.
//
// 채우는 법: 두 함수에 실제 요청을 넣고(경로·본문은 그때의 docs/api 예시대로) c2Ready를 true로 바꾼 뒤
// k6 run ... -e C2_RATE=0.2 처럼 켠다. 시연 데이터와 섞이지 않게 닉네임은 'k6-' 접두어로 만든다.
// 쓰기는 DB에 남으므로 부하 뒤 지우는 방법도 그때 정한다.

export const c2Ready = false;

export function joinGame(base) {
  throw new Error(`C2 is not implemented yet (${base}): fill infra/loadtest/c2.js first`);
}

export function submitPrediction(base, token, matchId) {
  throw new Error(`C2 is not implemented yet (${base}, match ${matchId}): fill infra/loadtest/c2.js first`);
}

// 사용자 흐름 (demo.js가 부른다). 요청마다 name 태그를 붙여 경기 ID가 달라도 결과가 한 줄로 모인다.
import http from 'k6/http';
import { check, sleep } from 'k6';
import { joinGame, submitPrediction } from './c2.js';

function get(url, name) {
  const res = http.get(url, { tags: { name } });
  check(res, { [`${name} 200`]: (r) => r.status === 200 });
  return res;
}

function pause(think, min, max) {
  if (think) sleep(min + Math.random() * (max - min));
}

// 킥오프 35분 전, 공식 라인업이 떴다는 소식을 보고 들어온 사용자 한 명. 요청 약 7번, 약 75초
export function lineupRush(base, data, { think, c2Rate }) {
  // 1 홈: 이번 주 경기 목록과 '최근 업데이트'
  get(`${base}/api/matches?from=${data.from}&to=${data.to}`, 'matches');
  get(`${base}/api/meta/freshness`, 'freshness');
  pause(think, 3, 8);

  // 2 경기 상세: 확률(예측), 라인업, 모델 성적
  const id = data.matchId;
  get(`${base}/api/matches/${id}`, 'match');
  get(`${base}/api/matches/${id}/lineups`, 'lineups');
  get(`${base}/api/predictions/accuracy`, 'accuracy');

  // (C2) 예측 제출: setup이 만든 프로필 풀의 토큰으로 제출한다. 기본 0이라 부르지 않는다
  if (c2Rate > 0 && Math.random() < c2Rate) {
    const token = joinGame(base, data);
    submitPrediction(base, token, id);
  }

  // 3 공식 라인업이 바뀌었는지 보며 새로 고침
  for (let i = 0; i < 2; i++) {
    pause(think, 20, 40);
    get(`${base}/api/matches/${id}/lineups`, 'lineups');
  }
}

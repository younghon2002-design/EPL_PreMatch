// 좁은 칸에 쓰는 짧은 한글 팀 이름 (없으면 API의 nameKo)
const SHORT = {
  MCI: '맨시티', MUN: '맨유', TOT: '토트넘', NEW: '뉴캐슬', NOT: '노팅엄', BHA: '브라이턴', CRY: '팰리스',
  LEE: '리즈', IPS: '입스위치', COV: '코번트리', BOU: '본머스', AVL: '애스턴 빌라', SUN: '선덜랜드', BRE: '브렌트퍼드',
}

export const shortName = (team) => (team ? SHORT[team.tla] ?? team.nameKo ?? team.shortName : '')

/** 받침에 따라 조사 고르기: josa('아스널', '이', '가') → '아스널이' */
export function josa(word, withFinal, withoutFinal) {
  const last = word.charCodeAt(word.length - 1)
  const hasFinal = last >= 0xac00 && last <= 0xd7a3 && (last - 0xac00) % 28 !== 0
  return `${word}${hasFinal ? withFinal : withoutFinal}`
}

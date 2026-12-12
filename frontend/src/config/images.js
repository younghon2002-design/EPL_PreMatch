// 이미지 경로는 이 파일 한곳에만 둔다 (11-20 영훈과 합의)
//
// 1) 팀 대문 이미지: AI로 만든 '가상의 선수'가 그 구단 유니폼을 입은 컷, 팀당 1장
//    - 프롬프트에 실존 선수 이름을 넣지 않는다
//    - AI가 엠블럼·스폰서를 뭉개거나 틀리게 그리면 그 장은 다시 만든다
//    - 두 세트를 같은 파일 이름으로 둔다: public/hero/kit/ARS.webp (실제 유니폼) · public/hero/plain/ARS.webp (엠블럼·스폰서 없는 구단 색)
//    - 공개 배포·포트폴리오·대회 제출 때는 .env에 VITE_HERO_SET=plain → 코드 수정 없이 한 번에 바뀐다
//    - 아직 만들지 않은 팀은 READY에서 빼 두면 이미지 없이 기존 화면 그대로 (없는 파일을 부르지 않게)
// 2) 선수 얼굴: API-Football 사진(photoUrl, 백엔드가 넘김)을 이름 옆 프로필 크기로만 쓴다. 없으면 이니셜
// 3) 구단 표시(카드·이름 옆)는 지금처럼 API의 crestUrl (TeamBadge)
// 4) 리그 섹션 헤더의 프리미어리그 사자 로고: .env에 VITE_LEAGUE_LOGO=off면 끄고 아이콘으로 (공개 배포 때)
// 5) 뉴스 썸네일이 없을 때: 관련 팀 대문 이미지(1번) → 없으면 구단 엠블럼, 팀이 없는 리그 전체 기사는 기본 이미지(직접 그린 경기장 그림)
// 6) 팀 페이지 배너 (12-12): public/hero/banner/{TLA}.webp (2400×393, AI로 만든 경기장 + 왼쪽에 구단 엠블럼, 글자 없음)
//    - 엠블럼은 그림 폭의 왼쪽 17% 안에 있다. 팀 이름은 19%부터 글자로 올린다
// 7) 선수 페이지 머리글 배경 (12-12): public/hero/stadium/{TLA}.webp (같은 장면에서 엠블럼을 뺀 경기장, 2400×393)
//    - 경기장 안 전광판·지붕 등에 구단 표시가 조금 있어 6)·7) 모두 kit 세트로 본다: VITE_HERO_SET=plain이면 끄고 기존 머리글 그대로
// 8) 사이트 로고 (B안, 12-12): public/brand/epl-logo-*.webp (AI로 만든 이미지). 헤더·하단·관리자·공유 이미지는 BRAND_LOGO
//    - 화면 로고(높이 30 이하)는 높이 60·90으로 줄인 epl-logo-notag-60/-90.webp를 srcset으로, 원본(1388×334)은 공유 이미지 캔버스만
//    - 파비콘은 epl-icon으로 만든 public/favicon-32.png · apple-touch-icon.png (index.html)
// 9) 홈 주요 매치 카드 배경 (B안, 12-12): public/images/matchday-bg.webp (AI로 만든 경기장 사진). CSS(HomePage.module.css .hero::before)에서 부른다

export const HERO_SET = import.meta.env.VITE_HERO_SET === 'plain' ? 'plain' : 'kit'

/** 대문 이미지를 만들어 둔 팀 TLA. 이미지를 public/hero/{kit,plain}/에 넣은 뒤 여기에 추가한다 */
const READY = new Set([
  // 'ARS', 'AVL', 'BHA', 'BOU', 'BRE', 'CHE', 'COV', 'CRY', 'EVE', 'FUL',
  // 'HUL', 'IPS', 'LEE', 'LIV', 'MCI', 'MUN', 'NEW', 'NOT', 'SUN', 'TOT',
])

/** 팀 대문 이미지 주소 (없으면 null) */
export function teamHeroImage(tla, set = HERO_SET) {
  return tla && READY.has(tla) ? `/hero/${set}/${tla}.webp` : null
}

/** 배너·경기장 이미지를 만들어 둔 팀 TLA (public/hero/banner/, public/hero/stadium/에 있음) */
const BANNER_READY = new Set([
  'ARS', 'AVL', 'BHA', 'BOU', 'BRE', 'CHE', 'COV', 'CRY', 'EVE', 'FUL',
  'HUL', 'IPS', 'LEE', 'LIV', 'MCI', 'MUN', 'NEW', 'NOT', 'SUN', 'TOT',
])

/** 팀 페이지 배너 주소 (없거나 plain 세트면 null) */
export function teamBanner(tla, set = HERO_SET) {
  return set === 'kit' && tla && BANNER_READY.has(tla) ? `/hero/banner/${tla}.webp` : null
}

/** 선수 페이지 머리글 배경 주소 (없거나 plain 세트면 null). 팀 목록은 배너와 같다 */
export function teamStadium(tla, set = HERO_SET) {
  return set === 'kit' && tla && BANNER_READY.has(tla) ? `/hero/stadium/${tla}.webp` : null
}

/** 선수 얼굴 사진을 보여줄지 (끄면 모두 이니셜) */
export const SHOW_PLAYER_PHOTOS = import.meta.env.VITE_PLAYER_PHOTOS !== 'off'

/** 선수 사진 주소 (없거나 꺼져 있으면 null) */
export function playerPhoto(player) {
  if (!SHOW_PLAYER_PHOTOS) return null
  return player?.photoUrl ?? null
}

/** 리그 섹션 헤더 로고 주소 (끄면 null → 아이콘) */
export const LEAGUE_LOGO = import.meta.env.VITE_LEAGUE_LOGO === 'off' ? null : '/brand/premier-league-lion.png'

/** 사이트 로고 (밝은 바탕용). 어두운 바탕용은 epl-logo-notag-dark.webp */
export const BRAND_LOGO = {
  src: '/brand/epl-logo-notag.webp', // 원본 1388×334: 공유 이미지(캔버스 1200×630)에 그릴 때
  // 화면용 (높이 30 이하): 1x·2x는 높이 60(249×60), 3x는 높이 90(374×90). 원본(41KB)은 받지 않는다
  screen: {
    src: '/brand/epl-logo-notag-60.webp',
    srcSet: '/brand/epl-logo-notag-60.webp 2x, /brand/epl-logo-notag-90.webp 3x',
  },
  ratio: 1388 / 334,
  alt: 'EPLPLUS',
}

/** 관련 팀이 없는 리그 전체 기사의 기본 이미지 (public/img/news-default.svg, /news 주소와 겹치지 않게 img 아래) */
export const NEWS_DEFAULT_IMAGE = '/img/news-default.svg'

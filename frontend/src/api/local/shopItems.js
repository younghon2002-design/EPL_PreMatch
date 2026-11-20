// 꾸미기 상점 아이템 (시안 Shop). 구단 로고를 쓰지 않은 자체 디자인. shape는 휘장 모양 이름. C2 때 서버 items 테이블의 초기값으로 쓴다
export const SHOP_ITEMS = [
  { id: 'f-silver', category: 'frame', name: '실버 링', price: 300, color: '#C3CAD5' },
  { id: 'f-blue', category: 'frame', name: '블루 링', price: 500, color: '#6E9BF2' },
  { id: 'f-mint', category: 'frame', name: '민트 링', price: 500, color: '#5DCAA5' },
  { id: 'f-gold', category: 'frame', name: '골드 링', price: 800, color: '#F2C46D' },
  { id: 'f-season', category: 'frame', name: '26/27 시즌 링', price: 1200, color: '#E8772E', tag: '시즌 한정' },
  { id: 'e-hex', category: 'emblem', name: '육각 휘장', price: 200, color: '#C3CAD5', shape: 'hex' },
  { id: 'e-shield', category: 'emblem', name: '방패 휘장', price: 300, color: '#6E9BF2', shape: 'shield' },
  { id: 'e-star', category: 'emblem', name: '별 휘장', price: 400, color: '#F2C46D', shape: 'star' },
  { id: 'e-bolt', category: 'emblem', name: '번개 휘장', price: 600, color: '#E8772E', shape: 'bolt' },
  { id: 'e-crown', category: 'emblem', name: '왕관 휘장', price: 1500, color: '#F2C46D', shape: 'crown' },
  { id: 'e-trophy', category: 'emblem', name: '트로피 휘장', price: null, color: '#5DCAA5', shape: 'trophy', achievement: '10경기 연속 적중' },
  { id: 't-upset', category: 'title', name: '이변 사냥꾼', price: 500 },
  { id: 't-over', category: 'title', name: '오버 2.5 장인', price: 400 },
  { id: 't-killer', category: 'title', name: '모델 킬러', price: 1000 },
  { id: 't-attend', category: 'title', name: '개근상', price: null, achievement: '30일 출석' },
  { id: 'n-blue', category: 'name', name: '블루 닉네임', price: 250, color: '#8FB0F5' },
  { id: 'n-mint', category: 'name', name: '민트 닉네임', price: 250, color: '#7FD9BC' },
  { id: 'n-orange', category: 'name', name: '오렌지 닉네임', price: 250, color: '#F2A46A' },
  { id: 'n-lavender', category: 'name', name: '라벤더 닉네임', price: 250, color: '#B9A6F2' },
]

export const ITEM_BY_ID = Object.fromEntries(SHOP_ITEMS.map((i) => [i.id, i]))

// 휘장 모양 (구단 로고를 쓰지 않은 자체 디자인)
const PATHS = {
  shield: 'M12 2 L20 5 V11 C20 16.5 16.5 20.5 12 22 C7.5 20.5 4 16.5 4 11 V5 Z',
  star: 'M12 2.5 L14.9 8.6 L21.5 9.3 L16.5 13.8 L17.9 20.4 L12 17 L6.1 20.4 L7.5 13.8 L2.5 9.3 L9.1 8.6 Z',
  hex: 'M12 2 L20.7 7 V17 L12 22 L3.3 17 V7 Z',
  bolt: 'M13.5 2 L5 13.5 H11 L10 22 L19 10 H13 Z',
  crown: 'M3 8 L7.5 12 L12 5 L16.5 12 L21 8 L19 18 H5 Z',
  trophy: 'M7 3 H17 V8 A5 5 0 0 1 12 13 A5 5 0 0 1 7 8 Z M11 13 H13 V17 H16 V20 H8 V17 H11 Z',
}

function Emblem({ item, size = 24, label }) {
  if (!item?.shape) return null
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" role={label ? 'img' : undefined} aria-label={label} aria-hidden={label ? undefined : 'true'}>
      <path d={PATHS[item.shape]} fill={item.color} />
    </svg>
  )
}

export default Emblem

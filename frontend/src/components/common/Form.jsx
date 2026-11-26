// 최근 경기 결과 칸 (승·무·패). results: ['W','D','L'] 또는 'W,D,L' 문자열
const KO = { W: '승', D: '무', L: '패' }

function Form({ results }) {
  const list = typeof results === 'string' ? results.split(',').filter(Boolean) : (results ?? [])
  if (!list.length) return <span className="muted">—</span>
  return (
    <span className="form" aria-label={`최근 ${list.length}경기 ${list.map((r) => KO[r]).join(' ')}`}>
      {list.map((r, i) => (
        <span key={i} className={r} aria-hidden="true">
          {KO[r]}
        </span>
      ))}
    </span>
  )
}

export default Form

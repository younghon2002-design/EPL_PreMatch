import styles from './MatchStats.module.css'

// 경기 기록 (시안 DetailFinished 12-09). 경기 상세 stats = {home: [{type, value}], away: [...], fetchedAt} (API-Football 원본).
// 외부 원본이라 글자로만 그린다 (HTML로 넣지 않음). 값이 null이면 0, 점유율·패스 성공률은 "58%" 문자열 그대로. goals_prevented는 뺀다
const GROUPS = [
  ['슈팅', [['Total Shots', '슈팅'], ['Shots on Goal', '유효 슈팅'], ['Shots off Goal', '빗나간 슈팅'], ['Blocked Shots', '막힌 슈팅'],
    ['Shots insidebox', '박스 안 슈팅'], ['Shots outsidebox', '박스 밖 슈팅'], ['expected_goals', '기대 득점 (xG)']]],
  ['패스', [['Total passes', '패스'], ['Passes accurate', '정확한 패스'], ['Passes %', '패스 성공률']]],
  ['그 밖의 기록', [['Corner Kicks', '코너킥'], ['Goalkeeper Saves', '선방'], ['Fouls', '파울'], ['Free Kicks', '프리킥'],
    ['Offsides', '오프사이드'], ['Yellow Cards', '경고'], ['Red Cards', '퇴장']]],
]

const valueMap = (list) => new Map((Array.isArray(list) ? list : []).map((x) => [x?.type, x?.value]))
const shown = (v) => (v == null || v === '' ? '0' : String(v))
const num = (v) => {
  const n = parseFloat(v)
  return Number.isFinite(n) ? n : 0
}

/** 두 팀 모두 값이 없는 항목은 숨긴다 (원본에 그 항목이 없을 때) */
function rowOf(h, a, type, label) {
  if (!h.has(type) && !a.has(type)) return null
  const hv = h.get(type)
  const av = a.get(type)
  const hn = num(hv)
  const an = num(av)
  const max = Math.max(hn, an) || 1
  return { type, label, home: shown(hv), away: shown(av), hp: (hn / max) * 100, ap: (an / max) * 100, hMore: hn > an, aMore: an > hn }
}

function MatchStats({ stats, names }) {
  const h = valueMap(stats?.home)
  const a = valueMap(stats?.away)
  if (!h.size && !a.size) return null
  const poss = rowOf(h, a, 'Ball Possession', '점유율')
  const groups = GROUPS.map(([title, rows]) => ({ title, rows: rows.map(([t, l]) => rowOf(h, a, t, l)).filter(Boolean) })).filter((g) => g.rows.length)
  const homeShare = poss ? Math.max(0, Math.min(100, num(poss.home))) : null

  return (
    <section className="panel" id="stats" aria-labelledby="stats-title">
      <div className="panel-head">
        <div>
          <h2 className="panel-title" id="stats-title">경기 기록</h2>
          <p className="panel-sub">두 팀 중 더 많은 쪽 막대를 진하게 표시합니다</p>
        </div>
        <span className={styles.legend}>
          <span className={styles.homeText}>{names.home}</span>
          <span className={styles.awayText}>{names.away}</span>
        </span>
      </div>

      {poss && (
        <div className={styles.poss}>
          <div className={styles.possHead}>
            <strong className={styles.homeText}>{poss.home}</strong>
            <span>점유율</span>
            <strong className={styles.awayText}>{poss.away}</strong>
          </div>
          <div className={styles.possBar} role="img" aria-label={`점유율 ${names.home} ${poss.home}, ${names.away} ${poss.away}`}>
            <span className={styles.possHome} style={{ width: `${homeShare}%` }} />
            <span className={styles.possAway} />
          </div>
        </div>
      )}

      <div className={styles.groups}>
        {groups.map((g) => (
          <div key={g.title} className={styles.group}>
            <h3 className={styles.groupTitle}>{g.title}</h3>
            <dl className={styles.rows}>
              {g.rows.map((r) => (
                <div key={r.type} className={styles.row}>
                  <dt>{r.label}</dt>
                  <dd className={`${styles.val} ${styles.valHome} ${r.hMore ? styles.more : ''}`}>
                    <span className="sr-only">{names.home} </span>{r.home}
                  </dd>
                  <dd className={`${styles.val} ${styles.valAway} ${r.aMore ? styles.more : ''}`}>
                    <span className="sr-only">{names.away} </span>{r.away}
                  </dd>
                  <span className={styles.bars} aria-hidden="true">
                    <span className={styles.track}><span className={`${styles.fillHome} ${r.hMore ? styles.strong : ''}`} style={{ width: `${r.hp}%` }} /></span>
                    <span className={styles.track}><span className={`${styles.fillAway} ${r.aMore ? styles.strong : ''}`} style={{ width: `${r.ap}%` }} /></span>
                  </span>
                </div>
              ))}
            </dl>
          </div>
        ))}
      </div>
      <p className={styles.source}>경기 기록: API-Football · 기대 득점(xG)은 API-Football 값이라 위의 예상 득점과 다릅니다</p>
    </section>
  )
}

export default MatchStats

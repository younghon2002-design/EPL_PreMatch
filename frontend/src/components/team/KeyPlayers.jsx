import { Link } from 'react-router-dom'
import { keyPlayerImpacts } from '../../lib/teamSeason.js'
import styles from './TeamSeason.module.css'

// 팀 상세 › 키플레이어 (12-10 시안 Team 오른쪽 칸): 다음 경기에서 이 선수가 빠지면 이 팀 승 확률이 몇 %p 바뀌는지 (모델 가정)
// 후보는 핵심 선수 + 결장 선수(공격·수비 비중이 있는 선수), 영향 큰 순 4명. 운영 예측엔 결장 보정이 없어 결장 중인 선수도 '결장 중'만 붙인다
function KeyPlayers({ next, team, model, candidates }) {
  const r = keyPlayerImpacts(next, team.id, model, candidates)
  if (!r || r.rows.length === 0) return null
  return (
    <section className="panel" aria-labelledby="kp-title">
      <h2 className="panel-title" id="kp-title">키플레이어</h2>
      <p className={styles.kpSub}>다음 경기(vs {r.opponent.nameKo}) 예상 승률 대비 결장 시 변화 · 모델 가정 기준</p>
      <ul className={styles.kpList}>
        {r.rows.map(({ player: p, delta }) => {
          const out = p.status === 'out'
          return (
            <li key={p.id}>
              <Link to={`/players/${p.id}`} className={`${styles.kpItem} fx-row ${out ? styles.kpOut : ''}`}>
                <span className={styles.kpName}>
                  <strong>{p.name}</strong>
                  {p.position && <span>{p.position}</span>}
                </span>
                {out ? (
                  <span className="badge badge-danger">결장 중</span>
                ) : (
                  <span className={`${styles.kpDelta} ${delta < 0 ? styles.kpDown : delta > 0 ? styles.kpUp : styles.kpZero}`}>
                    {delta === 0 ? '±0%p' : `${delta > 0 ? '+' : '−'}${Math.abs(delta)}%p`}
                  </span>
                )}
              </Link>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export default KeyPlayers

import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { useAuth } from '../../context/auth.js'
import StateMessage from '../../components/common/StateMessage.jsx'
import { fmtProfit } from '../../lib/points.js'
import { LeaderboardNote, modelAndMe } from './GameParts.jsx'
import styles from './Game.module.css'

const MEDALS = ['#f2c46d', '#c4cbd5', '#d49a6a']
const sign = (n) => (n > 0 ? styles.plus : n < 0 ? styles.minus : '')

// 예측 게임 › 랭킹 (시안 GameRanking, 11-30): 1~3위 카드 + 4위부터 표 (서버가 주는 만큼, 상위 50명).
// 기준은 예측 순이익(맞혀서 받은 포인트 − 참여 포인트). 출석·시작 보상은 빼고 예측 실력만 본다
function RankingPage() {
  const { user, walletVersion } = useAuth()
  const { data, error, loading, reload } = useApi((signal) => api.leaderboard(signal), [user?.nickname, walletVersion])
  if (loading && !data) return <div className="page"><StateMessage kind="loading">랭킹을 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  const podium = data.top.slice(0, 3)
  const rest = data.top.slice(3)
  return (
    <div className="page">
      <div className={styles.narrow}>
        <div className={styles.rankHead}>
          <div>
            <h1 className="page-title">랭킹</h1>
            <p className="page-sub">
              예측 순이익(받은 포인트 − 참여 포인트) 순{data.top.length ? ` · 상위 ${data.top.length}명` : ''}
            </p>
          </div>
          {data.participants !== null && <span className="small muted">참여자 {data.participants.toLocaleString()}명</span>}
        </div>

        <section className={styles.summary} aria-label="내 순위와 기준선">
          {modelAndMe(data).map((r) => (
            <div key={r.kind} className={styles.sumCard} data-kind={r.kind}>
              <span className={styles.sumLabel}>{r.label}</span>
              <strong className={styles.sumRank}>{r.rank ? `${r.rank.toLocaleString()}위` : '—'}</strong>
              <span className={`${styles.sumProfit} ${sign(r.profit)}`}>{fmtProfit(r.profit)}</span>
            </div>
          ))}
        </section>
        <LeaderboardNote lb={data} />

        {podium.length > 0 && (
          <section className={styles.podium} aria-label="1~3위">
            {podium.map((r, i) => (
              <div key={r.name} className={styles.podiumCard} style={{ '--medal': MEDALS[i] }}>
                <span className={styles.medal}>{r.rank}</span>
                <strong className={styles.podiumName}>{r.name}</strong>
                <span className={`${styles.podiumProfit} ${sign(r.profit)}`}>{fmtProfit(r.profit)}</span>
              </div>
            ))}
          </section>
        )}

        {rest.length > 0 && (
          <section className={styles.board} aria-label={`4~${data.top.length}위`}>
            <div className={styles.boardHead} aria-hidden="true">
              <span>순위</span>
              <span>닉네임</span>
              <span className={styles.num}>순이익</span>
            </div>
            <ol className={styles.boardList}>
              {rest.map((r) => (
                <li key={r.name} className={styles.boardRow}>
                  <span className={styles.boardRank}>{r.rank}</span>
                  <span className={styles.boardName}>{r.name}</span>
                  <span className={styles.num}>{fmtProfit(r.profit)}</span>
                </li>
              ))}
            </ol>
            <p className={styles.boardEnd}>{data.top.length}위까지 보여요 · 내 순위는 위에서 확인하세요</p>
          </section>
        )}
      </div>
    </div>
  )
}

export default RankingPage

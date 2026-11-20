import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { useAuth } from '../../context/auth.js'
import StateMessage from '../../components/common/StateMessage.jsx'
import { fmtProfit } from '../../lib/points.js'
import { LeaderboardNote, Rules, modelAndMe } from './GameParts.jsx'
import styles from './Game.module.css'

// 예측 게임 › 랭킹 (예측 순이익 순: 맞혀서 받은 포인트 − 참여 포인트. 출석·시작 보상은 빼고 예측 실력만 본다)
function RankingPage() {
  const { user, walletVersion } = useAuth()
  const { data, error, loading, reload } = useApi((signal) => api.leaderboard(signal), [user?.nickname, walletVersion])
  if (loading && !data) return <div className="page"><StateMessage kind="loading">랭킹을 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  return (
    <div className="page">
      <div>
        <h1 className="page-title">예측 순이익 랭킹</h1>
        <p className="page-sub">
          {data.scope === 'browser'
            ? '지금은 이 브라우저의 내 기록과 모델만 비교해요'
            : `참여자 ${data.participants.toLocaleString()}명 · 모델보다 위에 있는 사람 ${data.aboveModel.toLocaleString()}명`}
        </p>
      </div>
      <div className="split">
        <section className="panel" aria-label="랭킹 표">
          <table className="tbl">
            <thead>
              <tr>
                <th>순위</th>
                <th>닉네임</th>
                <th className="num">예측 순이익</th>
              </tr>
            </thead>
            <tbody>
              {data.top.map((r) => (
                <tr key={r.rank}>
                  <td className="strong">{r.rank}</td>
                  <td>{r.name}</td>
                  <td className="num strong">{fmtProfit(r.profit)}</td>
                </tr>
              ))}
              {modelAndMe(data).map((r) => (
                <tr key={r.kind} className={r.kind === 'me' ? styles.rowMe : styles.rowModel}>
                  <td className="strong">{r.rank?.toLocaleString() ?? '—'}</td>
                  <td>{r.label}</td>
                  <td className="num strong">{fmtProfit(r.profit)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <LeaderboardNote lb={data} />
        </section>
        <aside>
          <Rules />
        </aside>
      </div>
    </div>
  )
}

export default RankingPage

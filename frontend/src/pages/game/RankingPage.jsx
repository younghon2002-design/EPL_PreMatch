import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { useAuth } from '../../context/auth.js'
import StateMessage from '../../components/common/StateMessage.jsx'
import { Rules } from './GameParts.jsx'
import styles from './Game.module.css'

// 예측 게임 › 랭킹
function RankingPage() {
  const { user } = useAuth()
  const { data, error, loading, reload } = useApi((signal) => api.leaderboard(signal), [user?.nickname])
  if (loading && !data) return <div className="page"><StateMessage kind="loading">랭킹을 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  return (
    <div className="page">
      <div>
        <h1 className="page-title">시즌 랭킹</h1>
        <p className="page-sub">
          참여자 {data.participants.toLocaleString()}명 · 모델보다 위에 있는 사람 {data.aboveModel.toLocaleString()}명
        </p>
      </div>
      <div className="split">
        <section className="panel" aria-label="랭킹 표">
          <table className="tbl">
            <thead>
              <tr>
                <th>순위</th>
                <th>닉네임</th>
                <th className="num">점수</th>
              </tr>
            </thead>
            <tbody>
              {data.top.map((r) => (
                <tr key={r.rank}>
                  <td className="strong">{r.rank}</td>
                  <td>{r.name}</td>
                  <td className="num strong">{r.points.toLocaleString()}</td>
                </tr>
              ))}
              <tr className={styles.rowModel}>
                <td className="strong">{data.model.rank}</td>
                <td>{data.model.name}</td>
                <td className="num strong">{data.model.points.toLocaleString()}</td>
              </tr>
              {data.me && (
                <tr className={styles.rowMe}>
                  <td className="strong">{data.me.rank.toLocaleString()}</td>
                  <td>나 ({data.me.name})</td>
                  <td className="num strong">{data.me.points.toLocaleString()}</td>
                </tr>
              )}
            </tbody>
          </table>
          <p className="note">모델 점수는 26/27 끝난 경기에서 모델의 픽(가장 높게 본 결과)에 같은 점수 규칙을 적용한 값이에요.</p>
        </section>
        <aside>
          <Rules />
        </aside>
      </div>
    </div>
  )
}

export default RankingPage

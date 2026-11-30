import { Link } from 'react-router-dom'
import { MODEL_NAME } from '../lib/model.js'
import styles from './AboutPage.module.css'

const STEPS = [
  ['경기 기록 모으기', '모든 EPL 경기의 결과와 xG를 매일 수집합니다'],
  ['팀 실력 계산', '상대 수준을 보정한 공격력·수비력과 Elo를 경기 전 기준으로 갱신합니다'],
  ['예상 득점', '두 팀이 각각 몇 골을 넣을지 포아송 회귀로 계산합니다'],
  ['확률과 보상 배수', '0-0부터 10-10까지 모든 스코어 확률을 더해 승무패 확률과 예측 게임 보상 배수를 만듭니다'],
]

const CONCEPTS = [
  ['xG (기대 득점)', '슈팅 하나가 골이 될 확률입니다. 위치·각도·상황이 비슷한 과거 슈팅 수십만 개로 계산합니다. 실제 골보다 운의 영향을 덜 받습니다.', '페널티킥 ≈ 0.76골 · 박스 밖 중거리 슈팅 ≈ 0.03골'],
  ['상대 수준 보정', '같은 xG 2.0이라도 수비가 강한 팀을 상대로 만든 것이 더 가치 있습니다. 상대가 평소 내주는 xG와 비교해 공정하게 맞춥니다.', '짠물 수비 상대로 0.95 → 보정 후 1.27'],
  ['최근 경기 가중 평균', '최근 경기일수록 크게 반영하되, 오래된 경기도 가볍게 남깁니다. 한두 경기의 운에 흔들리지 않게 하기 위해서입니다.', '시즌 초반에는 지난 시즌 값에서 출발 · 승격팀은 승격팀 평균에서 출발'],
  ['Elo 레이팅', '이기면 오르고 지면 내려가는 전력 점수입니다. 강팀을 이기면 많이, 약팀에 지면 크게 움직입니다. xG와 다른 종류의 정보라 함께 씁니다.', '경기당 반영 강도 K=20 · 홈 이점 60점 · 승격팀 1450점에서 시작'],
  ['스코어 확률표', '예상 득점으로 각 팀이 0골, 1골, 2골…을 넣을 확률을 구하고, 두 팀을 곱해 모든 스코어의 확률을 만듭니다.', '홈 1.21골 · 원정 1.58골 → 1-1이 11.7%로 가장 높음'],
  ['보상 배수 계산', '예측 게임에서 맞혔을 때 받는 배수입니다. 확률의 역수에 5%를 덜어 내서, 모두 모델대로 예측하면 포인트가 조금씩 줄게 했습니다.', '확률 46% → 1 ÷ (0.46 × 1.05) = ×2.07'],
]

const UNKNOWN = [
  ['컵 대회·유럽대항전 일정', '리그 경기만 봐서 피로도를 모릅니다'],
  ['감독 교체·전술 변화', '기록에 쌓일 때까지 늦게 반영됩니다'],
  ['동기부여·날씨·심판', '검증해 보니 효과가 없어 뺐습니다'],
  ['결장 영향의 크기', '대체 선수가 절반을 메운다는 가정값입니다'],
]

// 모델 › 작동 원리 (시안 About)
function AboutPage() {
  return (
    <div className={`page ${styles.narrow}`}>
      <section>
        <h1 className={styles.h1}>{MODEL_NAME}는 확률을 어떻게 계산합니까?</h1>
        <p className={styles.lead}>
          두 팀이 평소 얼마나 좋은 기회를 만들고 막는지(xG)와 실제로 얼마나 이겨 왔는지(Elo)를 바탕으로 각 팀의 예상 득점을 계산하고, 거기서 나올 수 있는 모든 스코어의 확률을 더해 승·무·패 확률을 만듭니다.
        </p>
      </section>

      <ol className={styles.steps}>
        {STEPS.map(([title, body], i) => (
          <li key={title} className="panel">
            <span className={styles.num}>{i + 1}</span>
            <strong>{title}</strong>
            <span>{body}</span>
          </li>
        ))}
      </ol>

      <section aria-labelledby="concepts">
        <h2 className={styles.h2} id="concepts">핵심 개념</h2>
        <div className={styles.concepts}>
          {CONCEPTS.map(([title, body, ex]) => (
            <article key={title} className="panel">
              <h3 className={styles.h3}>{title}</h3>
              <p className={styles.body}>{body}</p>
              <p className={styles.ex}>{ex}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="panel" aria-labelledby="validate">
        <h2 className={styles.h2} id="validate">어떻게 검증했습니까?</h2>
        <p className={styles.body}>
          2016/17 시즌부터 10시즌, 3,800경기로 학습했습니다. 채점할 때는 항상 그 시즌보다 앞선 경기로만 학습하고, 모든 지표는 그 경기 전까지의 기록만 씁니다. 설정을 고르는 시즌과 최종 점수를 매기는 시즌을 나눠서, 고른 시즌으로 점수를 매기지 않도록 했습니다. 점수는 같은 경기에 대한 Elo와 배당사 확률을 나란히 놓고 비교합니다.
        </p>
        <Link to="/model" className="link-btn">검증 결과 보기</Link>
      </section>

      <section className="panel panel-warm" aria-labelledby="unknown">
        <h2 className={styles.h2} id="unknown">{MODEL_NAME}가 모르는 것</h2>
        <ul className={styles.unknown}>
          {UNKNOWN.map(([t, d]) => (
            <li key={t}>
              <strong>{t}</strong> — {d}
            </li>
          ))}
        </ul>
      </section>

      <p className="note">
        데이터 출처와 이용 조건은 <Link to="/legal">고지·정책</Link>에서 확인할 수 있습니다. 모든 확률은 참고용이고, 예측 게임 포인트는 실제 돈과 연결되지 않습니다.
      </p>
    </div>
  )
}

export default AboutPage

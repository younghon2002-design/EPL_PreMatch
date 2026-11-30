import StateMessage from './StateMessage.jsx'
import { josa } from '../../lib/teams.js'

// 모델 결과가 아직 없을 때(서버 404) 오류 대신 보여 주는 안내
function ModelPending({ what = '모델 결과', children }) {
  return (
    <StateMessage kind="empty">
      {children ?? `${josa(what, '을', '를')} 준비 중입니다. 모델 배치가 끝나면 여기에 보입니다`}
    </StateMessage>
  )
}

export default ModelPending

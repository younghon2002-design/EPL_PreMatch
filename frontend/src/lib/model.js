// 화면에 보여 주는 모델 이름 (11-29 정함). 결과 파일·DB의 modelVersion(xg-poisson-v1)과는 별개라 그대로 둔다
export const MODEL_NAME = 'PLUS xG'

/**
 * 예측 하나를 만든 모델의 화면 이름. xG 예측이 없는 경기는 Elo 기준선(elo-baseline-v1)이 대신 채우므로
 * 그 경기에 'PLUS xG'를 붙이지 않는다 (PR #5 재리뷰)
 */
export const modelName = (version) => (String(version ?? '').startsWith('elo') ? 'Elo 기준선' : MODEL_NAME)

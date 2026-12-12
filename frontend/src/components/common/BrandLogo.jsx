import { BRAND_LOGO } from '../../config/images.js'

// 사이트 로고 이미지 (B안). 높이만 받고 폭은 원본 비율로 계산해 width·height를 함께 적는다 → 불러오는 동안 자리가 흔들리지 않는다
function BrandLogo({ height, className }) {
  return (
    <img
      className={className}
      src={BRAND_LOGO.src}
      width={Math.round(height * BRAND_LOGO.ratio)}
      height={height}
      alt={BRAND_LOGO.alt}
    />
  )
}

export default BrandLogo

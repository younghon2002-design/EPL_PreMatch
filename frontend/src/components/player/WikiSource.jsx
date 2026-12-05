import { WIKI_LICENSE_URL } from '../../lib/players.js'

// 이적 출처 표시 (위키백과 CC BY-SA 4.0 조건, conventions '출처 표시'): 이적이 나오는 화면마다 원문 링크를 함께 둔다.
// urls: 보이는 이적 행들의 sourceUrl (창마다 문서가 달라서 여러 개일 수 있다)
function WikiSource({ urls }) {
  const list = [...new Set(urls.filter(Boolean))]
  if (!list.length) return null
  const ext = { target: '_blank', rel: 'noopener noreferrer' }
  return (
    <p className="note">
      출처:{' '}
      {list.length === 1 ? (
        <a href={list[0]} {...ext}>위키백과</a>
      ) : (
        <>
          위키백과{' '}
          {list.map((u, i) => (
            <span key={u}>
              {i > 0 && ' · '}
              <a href={u} {...ext}>원문 {i + 1}</a>
            </span>
          ))}
        </>
      )}{' '}
      (<a href={WIKI_LICENSE_URL} {...ext}>CC BY-SA 4.0</a>)
    </p>
  )
}

export default WikiSource

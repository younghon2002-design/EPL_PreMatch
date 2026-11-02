import { useEffect, useState } from 'react'

function App() {
  const [message, setMessage] = useState('백엔드 확인 중')

  useEffect(() => {
    fetch('/actuator/health')
      .then((res) => (res.ok ? res.json() : null))
      .then((health) => {
        setMessage(health?.status === 'UP' ? '백엔드 연결됨' : '백엔드 연결 안 됨')
      })
      .catch(() => setMessage('백엔드 연결 안 됨'))
  }, [])

  return (
    <>
      <h1>EPL 프리매치</h1>
      <p>{message}</p>
    </>
  )
}

export default App

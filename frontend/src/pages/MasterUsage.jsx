import React, { useEffect, useState } from 'react'
import { call } from '../api.js'

const labels = { analysis: '분석·재분석', chat: 'AI 대화', mail: 'AI 메일 초안' }
const usage = (suffix = '', options) => call(`/llm-usage${suffix}`, { prefix: '/master/api', credentials: 'omit', ...options })
const koreanTime = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', timeStyle: 'short' })

export function MasterUsage() {
  const [stats, setStats] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  useEffect(() => {
    document.title = 'AI 사용량 관리 | MORRONO'
    let active = true
    usage().then(data => { if (active) setStats(data) })
      .catch(e => { if (active) setError(e.message) })
    return () => { active = false }
  }, [])

  async function update(row) {
    if (row && !window.confirm(`${row.ip}의 ${labels[row.feature]} 한도를 초기화할까요? 오늘 실제 사용 기록은 유지됩니다.`)) return
    setBusy(true); setError(''); setNotice('')
    try {
      const data = row ? await usage('/reset', { method: 'POST', body: {
        day: stats.day, ip: row.ip, feature: row.feature, expected_reset_count: row.resetCount,
      } }) : await usage()
      setStats(data)
      if (row) setNotice(`${row.ip}의 ${labels[row.feature]} 한도를 초기화했습니다.`)
    } catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }

  return <main className="section-container">
    <p><a href="/#/home">← 공개 데모로 돌아가기</a></p>
    {error && <p className="error" role="alert">{error}</p>}
    <section className="panel" aria-label="AI 사용량 관리">
      <h1>AI 사용량 관리</h1>
      <p>내부망 전용입니다. 같은 IP를 쓰는 사용자는 한도를 공유합니다.</p>
      <button type="button" className="ghost" disabled={busy} onClick={() => update()}>사용량 새로고침</button>
      {!stats && !error && <p role="status">사용량 불러오는 중…</p>}
      {stats && <>
        <p>IP당 하루: {Object.entries(labels).map(([key, label]) => `${label} ${stats.limits[key]}회`).join(' / ')}</p>
        <p>다음 자동 초기화: {stats.resetAt.slice(0, 10)} 00:00 (한국시간)</p>
        {stats.rows.length === 0 ? <p>오늘 기록된 AI 사용이 없습니다.</p> : <div style={{ overflowX: 'auto' }}>
          <table>
            <caption>오늘의 IP별 AI 사용량</caption>
            <thead><tr>{['접속 IP', '기능', '오늘 실제 사용', '남음', '최근 수동 초기화', '관리'].map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
            <tbody>{stats.rows.map(row => <tr key={`${row.ip}/${row.feature}`}>
              <td>{row.ip}</td><td>{labels[row.feature]}</td><td>{row.todayTotal}회</td><td>{row.remaining}회</td>
              <td>{row.lastManualResetAt ? koreanTime.format(new Date(row.lastManualResetAt)) : '—'}</td>
              <td>{row.remaining === 0 && <button type="button" className="ghost" disabled={busy}
                aria-label={`${row.ip} ${labels[row.feature]} 한도 초기화`} onClick={() => update(row)}>한도 초기화</button>}</td>
            </tr>)}</tbody>
          </table>
        </div>}
      </>}
      {notice && <p role="status">{notice}</p>}
    </section>
  </main>
}

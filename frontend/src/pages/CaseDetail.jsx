import React, { useState } from 'react'
import { canResolve, isAnalysisRunning, mailLines } from '../domain/workflow.js'
import { Avatar, formatTime } from '../ui.jsx'
import { CALL_REASONS } from '../domain/catalog.js'
import { Activity } from './Activity.jsx'
import { ChatPanel } from './ChatPanel.jsx'
import { TriagePanel } from './TriagePanel.jsx'
import { IntakeDetailRows } from './IntakeDetails.jsx'
import { RequestPhotos } from './RequestPhotos.jsx'

// 요청 상세: 왼쪽에 요청 정보·AI 분석·대화·활동, 오른쪽에 상태와 종결·세부 정보 패널. 분석 전에는 분석 시작만 보이고, 분석 후에 나머지가 나타난다.
export function CaseDetail({ item, dispatch, me, onAnalyze, analyzing, analysisError, csrf, onChanged }) {
  if (!item) return <section className="center-card"><h1>요청을 찾을 수 없습니다</h1><a href="#/cases">대기열로</a></section>
  return (
    <article className="issue" aria-labelledby="detail-title">
      <div className="crumbs"><a href="#/cases">← 뒤로</a><span className="key">{item.id}</span><StatusBadge item={item} /></div>
      <div className="issue-grid">
        <div className="issue-main">
          <h1 id="detail-title">{item.title}</h1>
          <RequestCard item={item} dispatch={dispatch} />
          {csrf && <ChatPanel item={item} csrf={csrf} onChanged={onChanged} dispatch={dispatch} onAnalyze={onAnalyze} analyzing={analyzing} analysisError={analysisError} />}
          <Activity item={item} />
        </div>
        <aside className="issue-side" aria-label="상태와 세부 정보">
          <ResolvePanel item={item} dispatch={dispatch} />
          <TriagePanel item={item} dispatch={dispatch} />
          <DetailsPanel item={item} />
        </aside>
      </div>
    </article>
  )
}

// 접수 유형은 고객이 고른 값이다. 내용과 맞지 않으면 확인 필요로 표시하고, 운영진이 정정하거나 그대로 확인한다.
// 정정해도 고객의 처음 선택은 남고, 정정 이후에 만들어진 AI 분석은 새 유형을 쓰지 않았을 수 있다.
function ReasonRow({ item, dispatch }) {
  const review = item.reasonReview ?? {}
  const [editing, setEditing] = useState(false)
  const [reason, setReason] = useState(item.intake.type)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const same = reason === item.intake.type
  const lastAnalysis = item.analysisHistory?.at(-1)?.at
  const stale = Boolean(review.changedAt) && item.status === '처리 중' && Boolean(item.analysis)
    && (!lastAnalysis || Date.parse(review.changedAt) > Date.parse(lastAnalysis))

  const open = (value = item.intake.type) => { setReason(value); setNote(''); setEditing(true) }
  async function save(event) {
    event.preventDefault()
    if (busy || !note.trim()) return
    setBusy(true)
    try { await dispatch({ type: 'RECLASSIFY', id: item.id, reason, note: note.trim() }); setEditing(false) }
    finally { setBusy(false) }
  }

  return (
    <div className="reason-row">
      <dt>접수 사유</dt>
      <dd>
        {item.intake.type}
        {review.suggested && <span className="lozenge lozenge-yellow reason-badge">유형 확인 필요</span>}
        {review.original && <span className="lozenge lozenge-blue reason-badge">정정됨 (원래: {review.original})</span>}
        {review.reviewed && !review.original && <span className="lozenge lozenge-green reason-badge">확인됨</span>}
        {dispatch && !editing && <> <button className="linkish small" onClick={() => open()} aria-label="접수 유형 정정 또는 확인">유형 정정·확인</button></>}
        {review.suggested && !editing && (
          <p className="small muted">메시지 내용이 ‘{review.suggested}’에 더 가까워 보입니다. 고객이 선택한 유형이 맞는지 확인해 주세요. <button className="linkish small" onClick={() => open(review.suggested)}>‘{review.suggested}’로 정정</button></p>
        )}
        {stale && <p className="notice warn small" role="status">분석은 정정 전 유형으로 작성됐을 수 있습니다. 재분석하면 정정된 유형이 반영됩니다.</p>}
        {editing && (
          <form className="reason-form" onSubmit={save} aria-busy={busy}>
            <label className="small">접수 유형<select value={reason} onChange={(e) => setReason(e.target.value)} disabled={busy}>{CALL_REASONS.map((value) => <option key={value}>{value}</option>)}</select></label>
            <label className="small">{same ? '확인 사유 (내부 기록)' : '정정 사유 (내부 기록)'}<input maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} disabled={busy} required /></label>
            <p className="muted small">{same ? '고객이 고른 유형을 그대로 두고 확인됨으로 표시합니다.' : '고객의 처음 선택은 기록으로 남습니다. 정정 내용은 고객 이력에 표시되지 않습니다.'}</p>
            <div className="reason-form-actions">
              <button type="button" onClick={() => setEditing(false)} disabled={busy}>취소</button>
              <button type="submit" className="primary" disabled={busy || !note.trim()}>{busy ? '저장 중…' : same ? '확인됨으로 표시' : '유형 정정'}</button>
            </div>
          </form>
        )}
      </dd>
    </div>
  )
}

function RequestCard({ item, dispatch }) {
  const [hidden, setHidden] = useState(false)
  const { intake } = item
  return (
    <div className="request-card">
      <div className="request-head">
        <Avatar name={intake.creator} />
        <p><strong>{intake.creator}</strong>님이 포털로 접수했습니다<br /><small>{formatTime(item.createdAt)}</small></p>
        <button className="linkish" onClick={() => setHidden(!hidden)} aria-expanded={!hidden}>{hidden ? '세부 정보 보기' : '세부 정보 숨기기'}</button>
      </div>
      {!hidden && (
        <>
          <dl className="qa">
            <ReasonRow item={item} dispatch={dispatch} />
            <div><dt>기종</dt><dd>{intake.company} · {intake.machine}</dd></div>
            <IntakeDetailRows intake={intake} />
            <div><dt>메시지</dt><dd className="pre">{intake.symptom}</dd></div>
          </dl>
          <RequestPhotos id={item.id} />
        </>
      )}
    </div>
  )
}

function StatusBadge({ item }) {
  return <div className="status-menu"><span className={`status-btn status-${item.status === '종결' ? 'green' : 'blue'}`} role="status" aria-label={`상태 ${item.status}`}>{item.status}</span></div>
}

// 처리 결과는 고객 포털과 완료 메일에 전달된다. 종결은 운영진이 직접 한다.
function ResolvePanel({ item, dispatch }) {
  const [note, setNote] = useState('')
  if (item.status === '종결') {
    return <div className="side-panel resolved"><h3>종결됨</h3><p><strong>{item.resolution.by}</strong> · {formatTime(item.resolution.at)}</p><p className="small pre">{item.resolution.note}</p><p className="muted small">고객 포털에서 완료로 표시되고, 처리 결과가 보입니다.</p></div>
  }
  if (isAnalysisRunning(item)) return <div className="side-panel"><h3>분석 중</h3><p className="muted small">분석이 끝나면 처리 결과를 적어 종결할 수 있습니다.</p></div>
  if (!canResolve(item)) return <div className="side-panel"><h3>처리 대기</h3><p className="muted small">‘분석 시작’을 선택하면 처리 중이 되고, 그 뒤에 처리 결과를 적어 종결할 수 있습니다.</p></div>
  return (
    <div className="side-panel resolution">
      <h3>처리 결과 · 종결</h3>
      <p className="small">처리 결과는 고객 포털과 완료 메일로 전달됩니다.</p>
      <label className="small">처리 결과 (고객에게 보입니다)<textarea rows={4} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <button className="primary" disabled={!dispatch || !note.trim()} onClick={() => dispatch({ type: 'RESOLVE', id: item.id, note: note.trim() })}>요청 종결</button>
    </div>
  )
}

function DetailsPanel({ item }) {
  const { intake, analysis } = item
  const manual = analysis?.evidence.filter((e) => e.kind === 'manual').length ?? 0
  const cases = analysis?.evidence.filter((e) => e.kind === 'fsr').length ?? 0
  return (
    <div className="side-panel details">
      <h3>세부 정보</h3>
      <dl className="detail-list">
        <div><dt>접수자</dt><dd><Avatar name={intake.creator} /> {intake.creator}</dd></div>
        <div><dt>접수 사유</dt><dd>{intake.type}</dd></div>
        <div><dt>고객사</dt><dd>{intake.company}</dd></div>
        <div><dt>기종</dt><dd>{intake.machine}</dd></div>
        <div><dt>지식 근거</dt><dd>{analysis ? `${manual + cases}건 (매뉴얼 ${manual}, 과거 사례 ${cases})` : '미분석'}</dd></div>
        {mailLines(item.mail).length > 0 && <div><dt>알림 메일</dt><dd><ul className="mail-lines">{mailLines(item.mail).map((line) => <li key={line}>{line}</li>)}</ul></dd></div>}
      </dl>
      <p className="muted small">생성 {formatTime(item.createdAt)}{item.revision > 1 ? ` · 재분석 ${item.revision - 1}회` : ''}</p>
    </div>
  )
}

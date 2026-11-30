import React, { useEffect, useState } from 'react'
import { call } from '../api.js'
import { lineLabel, triagePatch, triageValues, URGENCIES } from '../domain/triage.js'

function TriageForm({ item, dispatch, onClose }) {
  const [before] = useState(() => triageValues(item.triage))
  const [draft, setDraft] = useState(before)
  const [assignees, setAssignees] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const patch = triagePatch(before, draft)
  const set = (key, value) => setDraft(current => ({ ...current, [key]: value }))
  useEffect(() => {
    let ignore = false
    call('/service-requests/triage/assignees').then(result => {
      if (!ignore) setAssignees(result.assignees)
    }).catch(() => { if (!ignore) setError('담당자 목록을 불러오지 못했습니다. 다른 항목은 변경할 수 있습니다.') })
    return () => { ignore = true }
  }, [])
  async function save(event) {
    event.preventDefault()
    if (busy || !Object.keys(patch).length) return
    setBusy(true)
    try {
      if (await dispatch({ type: 'UPDATE_TRIAGE', id: item.id, patch })) onClose()
    } finally { setBusy(false) }
  }
  const current = item.triage?.assignee
  return <form className="reason-form" onSubmit={save} aria-busy={busy}>
    <label>긴급도<select value={draft.urgency ?? ''} onChange={e => set('urgency', e.target.value || null)} disabled={busy}>
      <option value="">미지정</option>{URGENCIES.map(value => <option key={value}>{value}</option>)}
    </select></label>
    <label>설비 가동 중단<select value={draft.line_down == null ? '' : String(draft.line_down)} onChange={e => set('line_down', e.target.value === '' ? null : e.target.value === 'true')} disabled={busy}>
      <option value="">미확인</option><option value="true">중단</option><option value="false">중단 아님</option>
    </select></label>
    <label>담당자<select value={draft.assignee_id ?? ''} onChange={e => set('assignee_id', e.target.value || null)} disabled={busy || !assignees}>
      <option value="">미지정</option>
      {current && !assignees?.some(user => user.id === current.id) && <option value={current.id} disabled>{current.name}</option>}
      {assignees?.map(user => <option key={user.id} value={user.id}>{user.name}</option>)}
    </select></label>
    {error && <p className="muted small" role="status">{error}</p>}
    <label>처리기한<input type="date" value={draft.due_at ?? ''} onChange={e => set('due_at', e.target.value || null)} disabled={busy} /></label>
    <div className="reason-form-actions">
      <button type="button" onClick={onClose} disabled={busy}>취소</button>
      <button type="submit" className="primary" disabled={busy || !Object.keys(patch).length}>{busy ? '저장 중…' : '처리 정보 저장'}</button>
    </div>
  </form>
}

export function TriagePanel({ item, dispatch }) {
  const [editing, setEditing] = useState(false)
  const triage = item.triage ?? {}
  return <section className="panel triage-panel" aria-labelledby="triage-title">
    <h2 id="triage-title">처리 정보</h2>
    {editing ? <TriageForm item={item} dispatch={dispatch} onClose={() => setEditing(false)} /> : <>
      <dl>
        <div><dt>긴급도</dt><dd>{triage.urgency ?? '미지정'}</dd></div>
        <div><dt>설비 가동 중단</dt><dd>{lineLabel(triage.lineDown)}</dd></div>
        <div><dt>담당자</dt><dd>{triage.assignee?.name ?? '미지정'}</dd></div>
        <div><dt>처리기한</dt><dd>{triage.dueAt ?? '미지정'}</dd></div>
      </dl>
      {dispatch && <button className="linkish small" onClick={() => setEditing(true)}>처리 정보 수정</button>}
    </>}
  </section>
}

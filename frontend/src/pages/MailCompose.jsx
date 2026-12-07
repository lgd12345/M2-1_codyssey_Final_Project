import React, { useEffect, useId, useRef, useState } from 'react'
import { call } from '../api.js'
import { mailAiUrl, mailTemplateUrl } from '../domain/analysis.js'
import { mailDraftUrl } from '../domain/chat.js'
import { MailReferences } from './MailReferences.jsx'

// 권장 활동 아래에 펼쳐지는 메일 작성 영역. 고정 양식으로 미리 채워 열리며(AI 호출 없음), \`AI로 작성\`을 누르면 에이전트가 채운다.
// 펼치기만 해서는 아무것도 저장·발송되지 않고, 보내기를 눌러야 초안이 저장되고 발송된다. 접으면 흔적 없이 닫힌다.
// 수신 주소는 서버가 부서 정보에서 찾는다.
export function MailCompose({ item, departmentKey, csrf, onSent, onChanged }) {
  const [form, setForm] = useState(null)
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [references, setReferences] = useState([])
  const [instruction, setInstruction] = useState('')
  const confirmationSelect = useId()
  const [confirmationKind, setConfirmationKind] = useState('alarm')
  const [confirmationNotice, setConfirmationNotice] = useState('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const draftId = useRef(null)
  useEffect(() => {
    let live = true
    call(mailTemplateUrl(item.id, departmentKey)).then((data) => {
      if (!live) return
      setForm(data); setSubject(data.subject); setBody(data.body); setReferences(data.references ?? [])
    }).catch((e) => { if (live) setError(e.message) })
    return () => { live = false }
  }, [item.id, departmentKey])

  async function aiCompose() {
    setBusy('ai'); setError('')
    try {
      const data = await call(mailAiUrl(item.id), { method: 'POST', body: { department_key: departmentKey, instruction }, csrf })
      setSubject(data.subject); setBody(data.body); setReferences(data.references ?? [])
    } catch (e) { setError(e.message) }
    setBusy('')
  }

  async function createConfirmation() {
    setBusy('confirmation'); setError(''); setConfirmationNotice('')
    try {
      await call(`/service-requests/${item.id}/confirmation-mail-drafts`, {
        method: 'POST', csrf, body: { department_key: departmentKey, kind: confirmationKind },
      })
      setConfirmationNotice('확인 요청 초안을 만들었습니다. 부서 메일 카드에서 내용을 확인하고 보내세요.')
      await onChanged?.()
    } catch (e) { setError(e.message) }
    finally { setBusy('') }
  }

  async function sendMail() {
    setBusy('send'); setError('')
    try {
      if (draftId.current === null) {
        const made = await call(`/service-requests/${item.id}/mail-drafts`, { method: 'POST', body: { department_key: departmentKey, subject, body, include_references: true }, csrf })
        draftId.current = made.id
      }
      await call(mailDraftUrl(item.id, draftId.current, 'send'), { method: 'POST', body: { subject, body }, csrf })
      await onChanged?.()
      onSent?.()
      return
    } catch (e) { setError(e.message) }
    await onChanged?.()
    setBusy('')
  }

  return (
    <section className="mail-compose" aria-label={`${form?.departmentName ?? ''} 메일 작성`.trim()}>
      {!form && !error && <p className="muted" role="status">메일 양식을 불러오는 중…</p>}
      {form && (
        <>
          <p className="mail-to"><strong>받는 사람</strong> {form.departmentName} · {form.recipients.join(', ')}</p>
          <label>제목<input aria-label="메일 제목" value={subject} maxLength={150} disabled={Boolean(busy)} onChange={(e) => setSubject(e.target.value)} /></label>
          <label>본문<textarea aria-label="메일 본문" rows={12} maxLength={4000} value={body} disabled={Boolean(busy)} onChange={(e) => setBody(e.target.value)} /></label>
          <MailReferences references={references} />
          <div className="ai-compose">
            <input aria-label="AI에게 요청(선택)" placeholder="AI에게 요청(선택): 예) 긴급 건임을 강조" value={instruction} maxLength={500} disabled={Boolean(busy)} onChange={(e) => setInstruction(e.target.value)} />
            <button type="button" className="ai-button" disabled={Boolean(busy)} onClick={aiCompose}>{busy === 'ai' ? 'AI가 작성하는 중…' : 'AI로 작성'}</button>
          </div>
        </>
      )}
      {form && <details>
        <summary>확인 요청 메일 (편집 불가)</summary>
        <p className="muted small">현재 작성 내용과 별도로, 기술 판단을 확정하지 않는 확인 질문만 담습니다.</p>
        <label htmlFor={confirmationSelect}>확인 항목</label>
        <select id={confirmationSelect} value={confirmationKind} disabled={Boolean(busy)} onChange={(e) => setConfirmationKind(e.target.value)}>
          <option value="alarm">알람 설명</option><option value="part_compatibility">부품 호환</option>
        </select>
        <button type="button" className="ghost" disabled={Boolean(busy)} onClick={createConfirmation}>{busy === 'confirmation' ? '작성 중…' : '확인 요청 초안 만들기'}</button>
        {confirmationNotice && <p className="muted small" role="status">{confirmationNotice}</p>}
      </details>}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="actions">
        <button type="button" className="primary" disabled={!form || Boolean(busy) || !subject.trim() || !body.trim()} onClick={sendMail}>{busy === 'send' ? '보내는 중…' : '보내기'}</button>
      </div>
    </section>
  )
}

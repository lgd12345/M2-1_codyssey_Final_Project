import React, { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { CALL_REASONS } from '../domain/catalog.js'
import { NC_SERIES, optionalIntake } from '../domain/intake.js'
import { compressPhoto, preparePhotos } from '../domain/photos.js'
import { portalHref } from '../navigation.js'
import { ModelPicker } from './ModelPicker.jsx'

export function NewCaseModal({ onCreate, onUploadPhoto, onCheckReason, equipment = [], related }) {
  const home = '/portal'
  const [reason, setReason] = useState('')
  const [equipmentId, setEquipmentId] = useState('')
  const messageLabel = useId()
  const reference = related ? '관련 요청: ' + related : ''
  const [message, setMessage] = useState(() => reference ? reference + '\n\n' : '')
  const [extras, setExtras] = useState({ serial: '', nc: '', alarms: '', conditions: '' })
  const setExtra = key => event => setExtras(current => ({ ...current, [key]: event.target.value }))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submitting = useRef(false)
  const savedId = useRef(null)
  const [createdId, setCreatedId] = useState(null)
  const [photos, setPhotos] = useState([])
  const [photoError, setPhotoError] = useState('')
  const photoHint = useId()
  // The type the message fits better (a hint from the server) and the one the customer chose to keep anyway.
  const [suggested, setSuggested] = useState('')
  const [kept, setKept] = useState('')
  const warn = suggested && suggested !== kept && suggested !== reason
  const close = () => { if (!submitting.current) window.location.hash = savedId.current ? portalHref(savedId.current).slice(1) : home }
  const ready = reason && equipment.some(item => item.id === equipmentId) && message.trim() && message.trim() !== reference

  // Layout effect: the Escape handler is in place before the dialog is painted, so a key pressed the moment it appears closes it.
  useLayoutEffect(() => {
    const onKey = event => { if (event.key === 'Escape') close() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [home])

  // Ask after the customer stops typing. A failed check shows nothing: filing must never depend on it.
  useEffect(() => {
    if (!onCheckReason || createdId || !reason || !message.trim()) { setSuggested(''); return undefined }
    let current = true
    const timer = setTimeout(() => {
      onCheckReason({ reason, message: message.trim() })
        .then(result => { if (current) setSuggested(result?.suggested ?? '') })
        .catch(() => { if (current) setSuggested('') })
    }, 500)
    return () => { current = false; clearTimeout(timer) }
  }, [reason, message, onCheckReason, createdId])

  function choosePhotos(event) {
    try {
      setPhotos(preparePhotos(event.target.files))
      setPhotoError('')
    } catch (failure) { setPhotoError(failure.message) }
    event.target.value = ''  // React state is the selection; choosing the same files again must trigger change.
  }

  async function send(event) {
    event.preventDefault()
    if (submitting.current || (!savedId.current && !ready)) return
    submitting.current = true; setBusy(true); setError('')
    try {
      if (!savedId.current) {
        const created = await onCreate({ equipment_id: equipmentId, reason, message: message.trim(), ...optionalIntake(extras) })
        savedId.current = created.id
        setCreatedId(created.id)
      }
      const remaining = []
      for (const photo of photos) {
        let compressed = photo.compressed
        try {
          compressed ??= await compressPhoto(photo)
          await onUploadPhoto(savedId.current, compressed)
        } catch (failure) { remaining.push({ ...photo, compressed, error: failure.message }) }
      }
      if (remaining.length) setPhotos(remaining)
      else window.location.hash = portalHref(savedId.current).slice(1)
    } catch (failure) { setError(failure.message) }
    finally { submitting.current = false; setBusy(false) }
  }

  return (
    <div className="modal-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) close() }}>
      <form className="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title" onSubmit={send} aria-busy={busy}>
        <button type="button" className="modal-x" onClick={close} disabled={busy} aria-label="닫기">×</button>
        <h2 id="modal-title">{createdId ? '서비스 요청 접수 완료' : '새 서비스 요청'}</h2>
        {createdId ? <>
          <p><strong>{createdId}</strong> 요청은 접수되었습니다.</p>
          {busy ? <p role="status">사진을 준비해 업로드하고 있습니다…</p> : <>
            <p className="notice warn" role="alert">사진 {photos.length}장을 올리지 못했습니다. 요청을 다시 접수할 필요는 없습니다.</p>
            <ul className="photo-selection">{photos.map(photo => <li key={photo.slot}>{photo.file.name}: {photo.error}</li>)}</ul>
            <div className="modal-actions">
              <button type="button" onClick={close}>요청 상세 보기</button>
              <button type="submit" className="primary">실패한 사진 다시 올리기</button>
            </div>
          </>}
        </> : <>
        {equipment.length === 0 && <p className="notice warn" role="status">선택할 수 있는 기종이 없습니다. 고객사 소속과 기종 등록 정보를 관리자에게 확인해 주세요.</p>}
        {error && <p className="error" role="alert">{error}</p>}
        <label>접수 사유 *<select value={reason} onChange={event => setReason(event.target.value)} required disabled={busy}><option value="">선택</option>{CALL_REASONS.map(value => <option key={value}>{value}</option>)}</select></label>
        <ModelPicker models={equipment} value={equipmentId} onChange={setEquipmentId} disabled={busy} />
        <label><span id={messageLabel}>메시지 *</span><textarea aria-labelledby={messageLabel} rows={4} maxLength={10000} value={message} onChange={event => setMessage(event.target.value)} placeholder="예: 공구 교환 중 ATC가 멈춥니다. 발생 시점, 알람 번호, 반복 여부를 적어 주세요." required disabled={busy} /></label>
        {warn && (
          <div className="notice warn reason-hint" role="status">
            <p>입력하신 내용은 ‘{suggested}’에 더 가까워 보입니다. 접수 유형을 다시 확인해 주세요.</p>
            <div className="reason-hint-actions">
              <button type="button" onClick={() => { setReason(suggested); setSuggested('') }} disabled={busy}>‘{suggested}’로 변경</button>
              <button type="button" className="linkish" onClick={() => setKept(suggested)} disabled={busy}>그대로 접수</button>
            </div>
          </div>
        )}
        <details className="intake-extras">
          <summary>장비·증상 추가 정보 (선택)</summary>
          <div>
            <label>제조번호<input maxLength={80} value={extras.serial} onChange={setExtra('serial')} disabled={busy} /></label>
            <label>NC 시리즈<input list="nc-series-options" maxLength={80} value={extras.nc} onChange={setExtra('nc')} placeholder="목록에서 선택하거나 직접 입력" disabled={busy} /></label>
            <datalist id="nc-series-options">{NC_SERIES.map(value => <option key={value} value={value} />)}</datalist>
            <label>알람번호<textarea rows={2} maxLength={1620} value={extras.alarms} onChange={setExtra('alarms')} placeholder="예: 2023, SV0401 (쉼표 또는 줄바꿈으로 구분)" disabled={busy} /></label>
            <label>발생 조건<textarea rows={2} maxLength={1000} value={extras.conditions} onChange={setExtra('conditions')} placeholder="예: 예열 후 첫 공구 교환에서만 발생" disabled={busy} /></label>
            {onUploadPhoto && <>
              <label>사진 첨부<input type="file" accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp" multiple aria-describedby={photoHint} onChange={choosePhotos} disabled={busy} /></label>
              <p id={photoHint} className="muted small">JPG·PNG·WebP 최대 3장. 큰 사진은 이 기기에서 자동 압축 후 전송됩니다.</p>
              {photos.length > 0 && <>
                <ul className="photo-selection">{photos.map(photo => <li key={photo.slot}>{photo.file.name}</li>)}</ul>
                <button className="linkish small" type="button" onClick={() => { setPhotos([]); setPhotoError('') }} disabled={busy}>사진 선택 지우기</button>
              </>}
              {photoError && <p role="alert" className="error">{photoError}{photos.length > 0 && ' 이전에 선택한 사진은 유지됩니다.'}</p>}
            </>}
          </div>
        </details>
        <p className="muted small">* 표시는 필수 항목입니다. 접수자는 로그인한 계정으로 기록됩니다. 접수 후에도 서비스 담당자가 유형을 확인·정정할 수 있습니다.</p>
        <div className="modal-actions"><button type="button" onClick={close} disabled={busy}>취소</button><button type="submit" className="primary" disabled={busy || !ready}>{busy ? '접수 중…' : '전송'}</button></div>
        </>}
      </form>
    </div>
  )
}

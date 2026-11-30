import React, { useMemo, useState } from 'react'
import { caseHref } from '../navigation.js'
import { STATUSES, statusCounts } from '../domain/workflow.js'
import { CALL_REASONS } from '../domain/catalog.js'
import { lineLabel, matchesTriage, orderByTriage, URGENCIES } from '../domain/triage.js'
import { Lozenge, formatDate } from '../ui.jsx'

const unique = (items) => [...new Set(items)]
const EMPTY_FILTERS = { machine: '', creator: '', type: '', from: '', to: '', urgency: '', line: '', assignee: '', due: '' }

// Jira의 큐 사이드바(건수 포함)와 TRUMPF "My service cases"(기간·필터·결과 표)를 합친 목록.
export function CaseList({ cases }) {
  const [queue, setQueue] = useState('전체')
  const [search, setSearch] = useState('')
  const [onlyReview, setOnlyReview] = useState(false)  // 접수 유형이 메시지 내용과 맞지 않아 확인이 필요한 요청만
  const [filters, setFilters] = useState(EMPTY_FILTERS)
  const [order, setOrder] = useState('received')
  const counts = statusCounts(cases)
  const reviewCount = cases.filter((c) => c.reasonReview?.suggested).length
  const set = (key) => (e) => setFilters({ ...filters, [key]: e.target.value })

  const machines = useMemo(() => unique(cases.map((c) => c.intake.machine)).sort(), [cases])
  const creators = useMemo(() => unique(cases.map((c) => c.intake.creator)).sort(), [cases])

  const assignees = useMemo(() => new Map(cases.flatMap(({ triage }) => triage?.assignee ? [[triage.assignee.id, triage.assignee.name]] : [])
    .sort((a, b) => a[1].localeCompare(b[1]))), [cases])

  const shown = orderByTriage(cases.filter((c) => {
    const day = formatDate(c.createdAt)
    const hay = `${c.id} ${c.title} ${c.intake.machine} ${c.intake.company}`.toLowerCase()
    return (queue === '전체' || c.status === queue)
      && (!search || hay.includes(search.toLowerCase()))
      && (!onlyReview || c.reasonReview?.suggested)
      && (!filters.machine || c.intake.machine === filters.machine)
      && (!filters.creator || c.intake.creator === filters.creator)
      && (!filters.type || c.intake.type === filters.type)
      && (!filters.from || day >= filters.from)
      && (!filters.to || day <= filters.to)
      && matchesTriage(c.triage, filters)
  }), order)

  const active = [
    filters.machine && ['기계', filters.machine, 'machine'], filters.creator && ['접수자', filters.creator, 'creator'],
    filters.type && ['유형', filters.type, 'type'], filters.from && ['시작일', filters.from, 'from'], filters.to && ['종료일', filters.to, 'to'],
    filters.urgency && ['긴급도', filters.urgency === 'unset' ? '미지정' : filters.urgency, 'urgency'],
    filters.line && ['가동 중단', filters.line, 'line'],
    filters.assignee && ['담당자', assignees.get(filters.assignee) ?? '미지정', 'assignee'],
    filters.due && ['처리기한', filters.due + '까지', 'due'],
  ].filter(Boolean)

  return (
    <div className="queue-layout">
      <aside className="queue-side" aria-label="대기열">
        <h2>대기열</h2>
        <ul>
          {['전체', ...STATUSES].map((s) => (
            <li key={s}>
              <button className={queue === s ? 'queue-item active' : 'queue-item'} aria-current={queue === s ? 'true' : undefined} onClick={() => setQueue(s)}>
                <span>{s === '전체' ? '모든 요청' : s}</span><span className="count">{s === '전체' ? cases.length : counts[s]}</span>
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <section className="queue-main" aria-labelledby="list-title">
        <div className="page-head row">
          <div><p className="page-eyebrow">CLAIM OPERATIONS</p><h1 id="list-title" className="page-title">서비스 요청</h1><p className="page-lead">접수된 요청을 분석하고, 필요한 부서에 메일로 전달한 뒤 처리 결과를 적어 종결합니다.</p></div>
        </div>

        <div className="filters">
          <input type="search" className="search" placeholder="요청 번호, 제목, 기계 검색" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="검색" />
          <label>시작일<input type="date" value={filters.from} onChange={set('from')} /></label>
          <label>종료일<input type="date" value={filters.to} onChange={set('to')} /></label>
          <label>기계<select value={filters.machine} onChange={set('machine')}><option value="">전체</option>{machines.map((m) => <option key={m}>{m}</option>)}</select></label>
          <label>접수자<select value={filters.creator} onChange={set('creator')}><option value="">전체</option>{creators.map((m) => <option key={m}>{m}</option>)}</select></label>
          <label>유형<select value={filters.type} onChange={set('type')}><option value="">전체</option>{CALL_REASONS.map((m) => <option key={m}>{m}</option>)}</select></label>
          <label className="check-filter"><input type="checkbox" checked={onlyReview} onChange={(e) => setOnlyReview(e.target.checked)} />유형 확인 필요만 ({reviewCount})</label>
        </div>
        <div className="filters" role="group" aria-label="처리 정보 필터 및 정렬">
          <label>긴급도<select value={filters.urgency} onChange={set('urgency')}><option value="">전체</option><option value="unset">미지정</option>{URGENCIES.map(value => <option key={value}>{value}</option>)}</select></label>
          <label>설비 가동 중단<select value={filters.line} onChange={set('line')}><option value="">전체</option>{[true, false, null].map(value => <option key={lineLabel(value)}>{lineLabel(value)}</option>)}</select></label>
          <label>담당자<select value={filters.assignee} onChange={set('assignee')}><option value="">전체</option><option value="unset">미지정</option>{Array.from(assignees, ([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
          <label>처리기한 (이 날짜까지)<input type="date" value={filters.due} onChange={set('due')} /></label>
          <label>정렬<select value={order} onChange={(e) => setOrder(e.target.value)}><option value="received">최근 접수순</option><option value="urgency">긴급도 높은순</option><option value="due">처리기한 빠른순</option></select></label>
        </div>
        {active.length > 0 && (
          <div className="active-filters" aria-label="적용된 필터">
            <span className="muted small">적용된 필터</span>
            {active.map(([label, value, key]) => <button key={key} className="chip link" onClick={() => setFilters({ ...filters, [key]: '' })}>{label}: {value} ×</button>)}
            <button className="ghost small" onClick={() => setFilters(EMPTY_FILTERS)}>모두 지우기</button>
          </div>
        )}

        <div className="panel table-wrap">
          <table className="results" role="table" aria-label="서비스 요청 목록">
            <thead role="rowgroup"><tr role="row"><th>요청 번호</th><th>요약</th><th>기계</th><th>유형</th><th>상태</th><th>긴급도</th><th>가동 중단</th><th>담당자</th><th>처리기한</th><th>접수자</th><th>접수일</th><th><span className="sr-only">상세</span></th></tr></thead>
            <tbody role="rowgroup">
              {shown.length === 0 && <tr><td colSpan={12} className="empty">조건에 맞는 요청이 없습니다.</td></tr>}
              {shown.map((c) => (
                <tr key={c.id} role="row">
                  <td data-label="요청 번호"><a href={caseHref(c.id)} className="key">{c.id}</a></td>
                  <td data-label="요약"><a href={caseHref(c.id)} className="title-link">{c.title}</a></td>
                  <td data-label="기계">{c.intake.machine}</td>
                  <td data-label="유형">{c.intake.type}
                    {c.reasonReview?.suggested && <span className="lozenge lozenge-yellow reason-badge" title={`메시지 내용이 ‘${c.reasonReview.suggested}’에 더 가까워 보입니다`}>유형 확인 필요</span>}
                    {c.reasonReview?.original && <span className="lozenge lozenge-blue reason-badge" title={`고객 선택: ${c.reasonReview.original}`}>정정됨</span>}
                  </td>
                  <td data-label="상태"><Lozenge status={c.status} /></td>
                  <td data-label="긴급도">{c.triage?.urgency ?? '미지정'}</td>
                  <td data-label="가동 중단">{lineLabel(c.triage?.lineDown)}</td>
                  <td data-label="담당자">{c.triage?.assignee?.name ?? '미지정'}</td>
                  <td data-label="처리기한">{c.triage?.dueAt ?? '미지정'}</td>
                  <td data-label="접수자">{c.intake.creator}</td>
                  <td data-label="접수일">{formatDate(c.createdAt)}</td>
                  <td><a href={caseHref(c.id)} aria-label={`${c.id} 상세 보기`} className="arrow">›</a></td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="table-foot muted small">총 {shown.length}건</p>
        </div>
      </section>

    </div>
  )
}

import React from 'react'
import { customerStatus } from '../domain/workflow.js'
import { customerEvents } from '../domain/actions.js'
import { formatDate, formatTime } from '../ui.jsx'
import { IntakeDetailRows } from './IntakeDetails.jsx'
import { followUpHref } from '../navigation.js'

const TONE = { 접수됨: 'neutral', '처리 중': 'blue', 완료: 'green' }
const NOTIFICATION_GUIDE = {
  enabled: '접수·처리 시작·완료 시 요청을 접수한 계정의 이메일로 알림을 보냅니다.',
  no_address: '요청을 접수한 계정에 이메일 주소가 없어 알림을 보낼 수 없습니다. 상태 변경은 아래 이력에서 확인할 수 있습니다.',
  disabled: '현재 이메일 알림을 보내지 않습니다. 상태 변경은 아래 이력에서 확인할 수 있습니다.',
}

// 고객은 접수한 요청의 진행과 처리 결과만 확인한다. AI 분석·매뉴얼·내부 정보는 표시하지 않는다.
export function PortalDetail({ item }) {
  if (!item) return <section className="center-card"><h1>서비스 요청을 찾을 수 없습니다</h1><a href="#/portal">내 서비스 요청으로</a></section>

  const status = customerStatus(item)
  const done = status === '완료'
  const events = customerEvents(item)
  const progress = item.customerProgress

  return (
    <article className="portal-detail" aria-labelledby="pd-title">
      <a className="back" href="#/portal">← 내 서비스 요청</a>
      <div className="pd-head">
        <div>
          <h1 id="pd-title">{item.intake.machine} · {item.title}</h1>
          <dl className="pd-meta">
            <div><dt>요청 번호</dt><dd>{item.id}</dd></div>
            <div><dt>접수자</dt><dd>{item.intake.creator}</dd></div>
            <div><dt>접수일</dt><dd>{formatDate(item.createdAt)}</dd></div>
            <div><dt>기계</dt><dd>{item.intake.machine}</dd></div>
            <div><dt>상태</dt><dd><span className={`lozenge lozenge-${TONE[status]}`}>{status}</span></dd></div>
            {progress && <>
              <div><dt>담당부서</dt><dd className="pre">{progress.departments.length ? progress.departments.join(' · ') : '아직 안내되지 않음'}</dd></div>
              {!done && <div><dt>예상 회신일</dt><dd>{progress.expectedReplyDate
                ? <time dateTime={progress.expectedReplyDate}>{progress.expectedReplyDate}</time> : '아직 안내되지 않음'}</dd></div>}
            </>}
            <IntakeDetailRows intake={item.intake} />
          </dl>
          <p className="pd-desc"><strong>설명</strong><br />{item.intake.symptom}</p>
        </div>
      </div>

      {done && <section className="notice ok" aria-label="완료 및 후속 문의">
        <strong>이 서비스 요청은 완료되었습니다.</strong>
        {item.resolution?.note && <p className="pre">{item.resolution.note}</p>}
        <p>추가 문의가 필요하면 <a href="#/support">고객센터</a>를 이용하거나 <a href={followUpHref(item.id)}>관련 요청으로 새 문의 접수</a>를 선택해 주세요.</p>
      </section>}

      <section className="panel pd-panel" aria-labelledby="pd-history-title">
        <h2 id="pd-history-title">요청 이력</h2>
        {NOTIFICATION_GUIDE[progress?.notifications] && <p className="muted small">{NOTIFICATION_GUIDE[progress.notifications]}</p>}
        <ul className="activity portal-events">
          {events.map((e) => (
            <li key={e.id} className="event">
              <div><p className="comment-meta"><strong>{e.who}</strong> <time>{formatTime(e.at)}</time></p><p className="comment-text">{e.text}</p></div>
            </li>
          ))}
        </ul>
      </section>
    </article>
  )
}

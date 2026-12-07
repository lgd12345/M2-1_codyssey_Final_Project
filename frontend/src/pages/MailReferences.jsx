import React from 'react'

export function MailReferences({ references = [] }) {
  if (references.length === 0) return null
  return (
    <div className="small" aria-label="메일 참고자료">
      {references.map(({ label, text, url }, index) => (
        <p key={index}><strong>{label}:</strong>{' '}
          {url ? <a href={url} target="_blank" rel="noreferrer">{text}</a> : text}
        </p>
      ))}
    </div>
  )
}

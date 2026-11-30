import React, { useEffect, useState } from 'react'
import { call } from '../api.js'
import { photoPath, photosPath } from '../domain/photos.js'

export function RequestPhotos({ id }) {
  const [slots, setSlots] = useState([])
  const [error, setError] = useState(false)
  useEffect(() => {
    let current = true
    call(photosPath(id)).then(result => { if (current) setSlots(result.photos) })
      .catch(() => { if (current) setError(true) })
    return () => { current = false }
  }, [id])
  if (error) return <p className="muted small" role="status">첨부 사진을 불러오지 못했습니다.</p>
  if (!slots.length) return null
  return <section aria-label="첨부 사진">
    <h3>첨부 사진 {slots.length}장</h3>
    <ul className="request-photos">
      {slots.map(slot => {
        const url = '/api/v1' + photoPath(id, slot)
        return <li key={slot}><a href={url} target="_blank" rel="noopener noreferrer">
          <img loading="lazy" src={url} alt={'첨부 사진 ' + slot} />
        </a></li>
      })}
    </ul>
  </section>
}

import React from 'react'

export function IntakeDetailRows({ intake }) {
  return <>
    {intake.serialNumber && <div><dt>제조번호</dt><dd className="pre">{intake.serialNumber}</dd></div>}
    {intake.ncSeries && <div><dt>NC 시리즈</dt><dd className="pre">{intake.ncSeries}</dd></div>}
    {intake.alarm && <div><dt>알람번호</dt><dd className="pre">{intake.alarm}</dd></div>}
    {intake.occurrenceConditions && <div><dt>발생 조건</dt><dd className="pre">{intake.occurrenceConditions}</dd></div>}
  </>
}

export const URGENCIES = ['높음', '보통', '낮음']
export const lineLabel = value => value === true ? '중단' : value === false ? '중단 아님' : '미확인'

export function triageValues(triage = {}) {
  return { urgency: triage.urgency ?? null, line_down: triage.lineDown ?? null,
    assignee_id: triage.assignee?.id ?? null, due_at: triage.dueAt ?? null }
}

export function triagePatch(before, after) {
  return Object.fromEntries(Object.keys(triageValues()).filter(key => before[key] !== after[key]).map(key => [key, after[key]]))
}

const urgencyRank = value => URGENCIES.includes(value) ? URGENCIES.indexOf(value) : URGENCIES.length
export function orderByTriage(cases, order) {
  if (order === 'urgency') return [...cases].sort((a, b) => urgencyRank(a.triage?.urgency) - urgencyRank(b.triage?.urgency))
  if (order === 'due') return [...cases].sort((a, b) => (a.triage?.dueAt ?? '9999-99-99').localeCompare(b.triage?.dueAt ?? '9999-99-99'))
  return cases
}

export function matchesTriage(triage, { urgency, line, assignee, due }) {
  return (!urgency || (triage?.urgency ?? 'unset') === urgency)
    && (!line || lineLabel(triage?.lineDown) === line)
    && (!assignee || (triage?.assignee?.id ?? 'unset') === assignee)
    && (!due || (triage?.dueAt && triage.dueAt <= due))
}

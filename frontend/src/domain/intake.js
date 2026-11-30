// Controller families identified in the local manual corpus; suggestions are not a restriction.
export const NC_SERIES = [
  'FANUC 0i-D', 'FANUC 0i-F', 'FANUC 0i-F Plus',
  'FANUC 16i', 'FANUC 18i', 'FANUC 21i', 'FANUC 30i', 'FANUC 31i', 'FANUC 32i',
  'SIEMENS SINUMERIK 828D', 'SIEMENS SINUMERIK 840D',
]

export function optionalIntake({ serial, nc, alarms, conditions }) {
  const fields = {}
  for (const [key, input] of [['serial_number', serial], ['nc_series', nc], ['occurrence_conditions', conditions]]) {
    if (input.trim()) fields[key] = input.trim()
  }
  const numbers = alarms.split(/[,，\r\n]+/u).map(value => value.trim()).filter(Boolean)
  if (numbers.length > 20 || numbers.some(value => Array.from(value).length > 80)) {
    throw new Error('알람번호는 최대 20개, 번호 하나당 80자까지 입력할 수 있습니다.')
  }
  if (numbers.length) fields.alarm_numbers = numbers
  return fields
}

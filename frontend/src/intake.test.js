import test from 'node:test'
import assert from 'node:assert/strict'
import { NC_SERIES, optionalIntake } from './domain/intake.js'

const blank = { serial: '', nc: '', alarms: '', conditions: '' }

test('optional intake preserves the existing payload when the new fields are blank', () => {
  assert.deepEqual(optionalIntake({ ...blank, serial: ' ', alarms: ',\n ' }), {})
})

test('optional intake supports unlisted controllers and preserves leading zeroes and alphanumeric alarm codes', () => {
  assert.ok(NC_SERIES.includes('FANUC 0i-F Plus'))
  assert.deepEqual(optionalIntake({ serial: ' SN-07 ', nc: ' OTHER NC ', alarms: ' 0023, SV0401\n PS001，AL-1 ', conditions: ' 예열 후\n첫 가공 ' }), {
    serial_number: 'SN-07', nc_series: 'OTHER NC', alarm_numbers: ['0023', 'SV0401', 'PS001', 'AL-1'],
    occurrence_conditions: '예열 후\n첫 가공',
  })
})

test('alarm entry rejects excess length and count without silently dropping any numbers', () => {
  assert.throws(() => optionalIntake({ ...blank, alarms: '0'.repeat(81) }), /80자/)
  assert.throws(() => optionalIntake({ ...blank, alarms: Array(21).fill('2023').join(',') }), /20개/)
})

import { describe, expect, it } from 'vitest'
import { fmtDate, fmtDateTime, parseDate } from './dates'

describe('parseDate', () => {
  it('наивная строка бэкенда трактуется как UTC', () => {
    expect(parseDate('2026-09-09T03:00:01').toISOString()).toBe('2026-09-09T03:00:01.000Z')
  })

  it('строка с зоной не меняется', () => {
    expect(parseDate('2026-09-09T03:00:01Z').toISOString()).toBe('2026-09-09T03:00:01.000Z')
    expect(parseDate('2026-09-09T06:00:01+03:00').toISOString()).toBe('2026-09-09T03:00:01.000Z')
  })

  it('пустое значение — null', () => {
    expect(parseDate(null)).toBeNull()
    expect(parseDate('')).toBeNull()
  })
})

describe('fmtDate / fmtDateTime', () => {
  it('дата без времени не зависит от часового пояса', () => {
    expect(fmtDate('2026-08-15')).toBe('15.08.2026')
    expect(fmtDate('2026-08-15T23:59:00')).toBe('15.08.2026')
  })

  it('пустые значения — прочерк', () => {
    expect(fmtDate(null)).toBe('—')
    expect(fmtDateTime(undefined)).toBe('—')
  })
})

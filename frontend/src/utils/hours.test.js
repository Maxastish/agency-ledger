import { describe, expect, it } from 'vitest'
import { fmtHours, parseHours, sameHours } from './hours'

describe('fmtHours', () => {
  it('показывает часы:минуты как в Jira', () => {
    expect(fmtHours(5.5)).toBe('5:30')
    expect(fmtHours(0.25)).toBe('0:15')
    expect(fmtHours(1.3333)).toBe('1:20')
    expect(fmtHours(100)).toBe('100:00')
    expect(fmtHours('7.75')).toBe('7:45')
  })
  it('пусто и нечисло — прочерк, минуты не округляются до 60', () => {
    expect(fmtHours(null)).toBe('—')
    expect(fmtHours(undefined)).toBe('—')
    expect(fmtHours('')).toBe('—')
    expect(fmtHours('abc')).toBe('—')
    expect(fmtHours(1.999)).toBe('2:00')
  })
  it('минус', () => {
    expect(fmtHours(-1.5)).toBe('-1:30')
  })
})

describe('parseHours', () => {
  it('разбирает часы:минуты и привычные записи', () => {
    expect(parseHours('5:30')).toBe(5.5)
    expect(parseHours('0:15')).toBe(0.25)
    expect(parseHours('5ч 30м')).toBe(5.5)
    expect(parseHours('2h')).toBe(2)
    expect(parseHours('45m')).toBe(0.75)
    expect(parseHours('5,5')).toBe(5.5)
    expect(parseHours('7')).toBe(7)
  })
  it('пусто — null, мусор — undefined', () => {
    expect(parseHours('')).toBeNull()
    expect(parseHours('  ')).toBeNull()
    expect(parseHours('abc')).toBeUndefined()
    expect(parseHours('5:')).toBeUndefined()
  })
})

describe('sameHours', () => {
  it('часы:минуты и округлённая десятичная запись — одно значение', () => {
    expect(sameHours(parseHours('1:20'), 1.33)).toBe(true)
    expect(sameHours(1.5, 1.6)).toBe(false)
    expect(sameHours(null, null)).toBe(true)
    expect(sameHours(null, 0)).toBe(false)
  })
})

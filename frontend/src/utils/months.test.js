import { describe, expect, it } from 'vitest'
import { currentMonth, monthLabel, monthValue, shiftMonth, yearOf } from './months'

describe('months', () => {
  it('сдвигает через границу года', () => {
    expect(shiftMonth('2026-01', -1)).toBe('2025-12')
    expect(shiftMonth('2025-12', 1)).toBe('2026-01')
    expect(shiftMonth('2026-05', 13)).toBe('2027-06')
  })
  it('подпись по-русски', () => {
    expect(monthLabel('2026-09')).toBe('Сентябрь 2026')
    expect(monthLabel('')).toBe('')
  })
  it('текущий месяц', () => {
    expect(currentMonth(new Date(2026, 0, 15))).toBe('2026-01')
  })
  it('значение по году и номеру месяца', () => {
    expect(monthValue(2026, 0)).toBe('2026-01')
    expect(monthValue(2026, 11)).toBe('2026-12')
  })
  it('год из значения, иначе запасной', () => {
    expect(yearOf('2025-07')).toBe(2025)
    expect(yearOf('', 2030)).toBe(2030)
  })
})

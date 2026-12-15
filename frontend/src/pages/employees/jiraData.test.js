import { describe, expect, it } from 'vitest'
import { employmentTypeFromJira, rateDefaultsFromStaff } from './JiraDataBlock'

describe('employmentTypeFromJira', () => {
  it('формат договора Jira -> тип занятости', () => {
    expect(employmentTypeFromJira('ИП')).toBe('ip')
    expect(employmentTypeFromJira('СЗ')).toBe('self_employed')
    expect(employmentTypeFromJira('ТК (СТД, ГПХ)')).toBe('labor_contract')
    expect(employmentTypeFromJira('ГПХ (РБ)')).toBe('gph')
    expect(employmentTypeFromJira(null)).toBeUndefined()
    expect(employmentTypeFromJira('неизвестно')).toBeUndefined()
  })
})

describe('rateDefaultsFromStaff', () => {
  const today = new Date('2026-10-21T10:00:00Z')
  it('почасовая и месячная ставки', () => {
    const hourly = rateDefaultsFromStaff({ contract_format: 'ИП', rate_amount: 1800, rate_unit: 'hour' }, today)
    expect(hourly).toMatchObject({ effective_from: '2026-10-21', employment_type: 'ip', rate_type: 'hourly', rate_amount: 1800 })
    const monthly = rateDefaultsFromStaff({ contract_format: 'СЗ', rate_amount: 90000, rate_unit: 'month' }, today)
    expect(monthly).toMatchObject({ employment_type: 'self_employed', rate_type: 'monthly', rate_amount: 90000 })
  })
  it('нет ставки — нет значений', () => {
    expect(rateDefaultsFromStaff({ rate_amount: null }, today)).toBeNull()
    expect(rateDefaultsFromStaff(null, today)).toBeNull()
  })
})

import { describe, expect, it } from 'vitest'
import { DEPARTMENTS, departmentForPnlLabel, normName } from './departments'

describe('normName', () => {
  it('убирает регистр, пробелы, знаки и приводит ё к е', () => {
    expect(normName('  Инфра-структурный Отдел ')).toBe('инфраструктурныйотдел')
    expect(normName('Ёлка')).toBe('елка')
    expect(normName(null)).toBe('')
  })
})

describe('departmentForPnlLabel', () => {
  it('строки блока «Накладные компании» сопоставляются с отделами', () => {
    expect(departmentForPnlLabel('Руководство+Налоги')).toBe('Руководство')
    expect(departmentForPnlLabel('Продажи+Налоги')).toBe('Продажи')
    expect(departmentForPnlLabel('HR+Налоги')).toBe('HR')
  })

  it('опечатка в источнике «Инфраструтурный» учтена', () => {
    expect(departmentForPnlLabel('Инфраструтурный отдел')).toBe('Инфраструктурный отдел')
    expect(departmentForPnlLabel('Инфраструктурный отдел')).toBe('Инфраструктурный отдел')
  })

  it('строка «Маркетинг» связана с отделом «Маркетинг», «Сервисы» — ни с каким', () => {
    expect(departmentForPnlLabel('Маркетинг')).toBe('Маркетинг')
    expect(departmentForPnlLabel('Сервисы')).toBeNull()
  })

  it('регистр и пробелы в подписи не важны', () => {
    expect(departmentForPnlLabel('  продажи + налоги ')).toBe('Продажи')
  })
})

describe('DEPARTMENTS', () => {
  it('названия отделов уникальны', () => {
    const names = DEPARTMENTS.map((d) => d.name)
    expect(new Set(names).size).toBe(names.length)
  })
})

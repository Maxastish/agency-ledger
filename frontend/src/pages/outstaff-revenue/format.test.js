import { describe, expect, it } from 'vitest'
import { describeWarning, findClientTab, fmt, fmtPct } from './format'

describe('fmt / fmtPct', () => {
  it('null и undefined — прочерк, а не 0', () => {
    expect(fmt(null)).toBe('—')
    expect(fmt(undefined)).toBe('—')
    expect(fmtPct(null)).toBe('—')
  })

  it('число форматируется по-русски, не больше двух знаков', () => {
    expect(fmt(1234.5678).replace(/\s/g, ' ')).toBe('1 234,57')
    expect(fmt(0)).toBe('0')
  })

  it('маржинальность из доли превращается в проценты', () => {
    expect(fmtPct(0.5)).toBe('50%')
    expect(fmtPct(0.255)).toBe('25,5%')
  })
})

describe('describeWarning', () => {
  it('#REF! с IMPORTRANGE объясняет, что нужно разрешить доступ', () => {
    const text = describeWarning({
      column: 'bmp_income',
      raw_value: '#REF! (Please use a desktop web browser to connect this sheet.)',
    })
    expect(text).toContain('bmp_income')
    expect(text).toContain('IMPORTRANGE')
  })

  it('#DIV/0! — деление на ноль', () => {
    expect(describeWarning({ column: 'margin_pct', raw_value: '#DIV/0! (Function DIVIDE parameter 2 cannot be zero.)' })).toContain(
      'деление на ноль',
    )
  })

  it('неизвестное значение показывается как есть', () => {
    expect(describeWarning({ column: 'x', raw_value: 'abc' })).toContain('«abc»')
  })
})

describe('findClientTab', () => {
  const tabs = [
    { title: 'Мед-Плюс', gid: 1 },
    { title: 'Vega', gid: 2 },
    { title: 'ЗГ', gid: 3 },
    { title: 'НордТех', gid: 4 },
    { title: 'Орбита', gid: 5 },
    { title: 'Орбита 2', gid: 6 },
  ]

  it('точное совпадение без учёта регистра, пробелов и дефисов', () => {
    expect(findClientTab(tabs, 'мед плюс')?.gid).toBe(1)
    expect(findClientTab(tabs, 'НОРДТЕХ')?.gid).toBe(4)
  })

  it('явные соответствия: «Вега» → Vega, «Зелёный Город» → ЗГ', () => {
    expect(findClientTab(tabs, 'Вега')?.gid).toBe(2)
    expect(findClientTab(tabs, 'Зелёный Город')?.gid).toBe(3)
  })

  it('частичное совпадение работает только для уникальной вкладки', () => {
    expect(findClientTab(tabs, 'НордТех Групп')?.gid).toBe(4)
    // «Орбита» подходит и к «Орбита», и к «Орбита 2» точно по первой — точное совпадение побеждает
    expect(findClientTab(tabs, 'Орбита')?.gid).toBe(5)
  })

  it('неоднозначное частичное совпадение — null, лучше не ссылаться', () => {
    const ambiguous = [
      { title: 'Север Плюс', gid: 10 },
      { title: 'Север Минус', gid: 11 },
    ]
    expect(findClientTab(ambiguous, 'Север')).toBeNull()
  })

  it('короткие имена не совпадают случайно', () => {
    // «чи» входит в «рычи», но имена короче 4 символов частично не сопоставляются
    expect(findClientTab([{ title: 'Рычи', gid: 9 }], 'Чи')).toBeNull()
  })

  it('пустые данные не падают', () => {
    expect(findClientTab([], 'Клиент')).toBeNull()
    expect(findClientTab(tabs, '')).toBeNull()
    expect(findClientTab(undefined, 'Клиент')).toBeNull()
  })
})

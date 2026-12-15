import { describe, expect, it } from 'vitest'
import { filenameFromHeaders } from './common'

describe('filenameFromHeaders', () => {
  it('берёт имя файла из Content-Disposition', () => {
    expect(filenameFromHeaders({ 'content-disposition': 'attachment; filename="vedomost_2026-08_month_all.pdf"' }, 'x.pdf')).toBe('vedomost_2026-08_month_all.pdf')
  })
  it('без заголовка — запасное имя', () => {
    expect(filenameFromHeaders({}, 'vedomost.xlsx')).toBe('vedomost.xlsx')
    expect(filenameFromHeaders(undefined, 'a.csv')).toBe('a.csv')
  })
})

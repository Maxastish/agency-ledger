import { describe, expect, it } from 'vitest'
import { jiraWorklogUrl, showValue } from './CellContextMenu'

describe('jiraWorklogUrl', () => {
  it('собирает JQL по автору, месяцу и проектам', () => {
    const url = jiraWorklogUrl({
      baseUrl: 'https://x.atlassian.net', email: 'a@b.c', periodIso: '2026-09-01', projectKeys: ['ALFA', 'BETA'],
    })
    const jql = decodeURIComponent(url.split('jql=')[1])
    expect(url.startsWith('https://x.atlassian.net/issues/?jql=')).toBe(true)
    expect(jql).toContain('worklogAuthor = "a@b.c"')
    expect(jql).toContain('worklogDate >= "2026-09-01"')
    expect(jql).toContain('worklogDate <= "2026-09-30"')
    expect(jql).toContain('project in (ALFA, BETA)')
  })
  it('без email или месяца ссылки нет', () => {
    expect(jiraWorklogUrl({ baseUrl: 'https://x', email: null, periodIso: '2026-09-01', projectKeys: [] })).toBeNull()
    expect(jiraWorklogUrl({ baseUrl: 'https://x', email: 'a@b.c', periodIso: null, projectKeys: [] })).toBeNull()
  })
})

describe('showValue', () => {
  it('часы — ч:мм, рубли — числом, пусто — словом', () => {
    expect(showValue('fact_expense_hours', 5.5)).toBe('5:30')
    expect(showValue('cost_rate', 2500)).toMatch(/2.?500/)
    expect(showValue('cost_rate', null)).toBe('пусто')
    expect(showValue('role', 'ПМ')).toBe('ПМ')
  })
})

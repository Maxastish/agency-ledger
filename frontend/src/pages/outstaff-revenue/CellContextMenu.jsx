import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { fmt } from './format'
import { fmtHours } from '../../utils/hours'

// Меню по правой кнопке мыши на ячейке таблицы проекта: взять значение из таблицы бухгалтера или
// из Jira (в скобках — сколько там), обнулить, посмотреть источник.

const HOURS_FIELDS = (field) => field.endsWith('_hours')
const TEXT_FIELDS = ['person_name', 'role']
const JIRA_HOURS_FIELD = 'fact_expense_hours'
const JIRA_RATE_FIELD = 'cost_rate'

export function showValue(field, value) {
  if (value === null || value === undefined || value === '') return 'пусто'
  if (TEXT_FIELDS.includes(field)) return String(value)
  return HOURS_FIELDS(field) ? fmtHours(value) : fmt(value)
}

// Ссылка на поиск worklog сотрудника за месяц блока в Jira (JQL), если известны email, месяц и проекты
export function jiraWorklogUrl({ baseUrl, email, periodIso, projectKeys }) {
  if (!baseUrl || !email || !periodIso) return null
  const start = new Date(periodIso)
  const first = `${start.getFullYear()}-${String(start.getMonth() + 1).padStart(2, '0')}-01`
  const last = new Date(start.getFullYear(), start.getMonth() + 1, 0)
  const lastIso = `${last.getFullYear()}-${String(last.getMonth() + 1).padStart(2, '0')}-${String(last.getDate()).padStart(2, '0')}`
  const projects = projectKeys?.length ? ` AND project in (${projectKeys.join(', ')})` : ''
  const jql = `worklogAuthor = "${email}" AND worklogDate >= "${first}" AND worklogDate <= "${lastIso}"${projects} ORDER BY updated DESC`
  return `${baseUrl}/issues/?jql=${encodeURIComponent(jql)}`
}

export default function CellContextMenu({ menu, jira, employeeEmail, openUrl, onClose, onTakeSheet, onTakeJira, onZero }) {
  const ref = useRef(null)
  const [pos, setPos] = useState({ x: menu.x, y: menu.y })
  const { row, field } = menu

  // не вылезать за экран
  useLayoutEffect(() => {
    const box = ref.current?.getBoundingClientRect()
    if (!box) return
    setPos({
      x: Math.min(menu.x, window.innerWidth - box.width - 8),
      y: Math.min(menu.y, window.innerHeight - box.height - 8),
    })
  }, [menu.x, menu.y])

  useEffect(() => {
    const close = () => onClose()
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('click', close)
    window.addEventListener('scroll', close, true)
    window.addEventListener('resize', close)
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('click', close)
      window.removeEventListener('scroll', close, true)
      window.removeEventListener('resize', close)
      window.removeEventListener('keydown', onKey)
    }
  }, [onClose])

  const isText = TEXT_FIELDS.includes(field)
  const sheetHas = row.source !== 'jira' && field in (row.sheet_values || {})
  const sheetValue = (row.sheet_values || {})[field]
  const jiraValue = field === JIRA_HOURS_FIELD ? row.jira_hours : field === JIRA_RATE_FIELD ? row.jira_rate : undefined
  const hasJira = jiraValue !== undefined && jiraValue !== null

  const sheetCell = (row.sheet_cells || {})[field]
  const sheetLink = sheetCell && openUrl ? `${openUrl}&range=${sheetCell}` : null
  let jiraLink = null
  if (field === JIRA_HOURS_FIELD && jira) {
    jiraLink = jiraWorklogUrl({ baseUrl: jira.base_url, email: employeeEmail, periodIso: jira.period, projectKeys: jira.project_keys })
  } else if (field === JIRA_RATE_FIELD && (row.jira_rate_issue || row.jira_rate_info) && jira?.base_url) {
    jiraLink = `${jira.base_url}/browse/${row.jira_rate_issue || row.jira_rate_info.issue_key}`
  }

  const item = 'block w-full text-left px-3 py-1.5 text-sm hover:bg-gray-800 disabled:opacity-40 disabled:hover:bg-transparent'
  const run = (fn) => () => {
    onClose()
    fn()
  }
  return (
    <div
      ref={ref}
      style={{ position: 'fixed', left: pos.x, top: pos.y }}
      className="z-[70] min-w-[15rem] bg-gray-900 border border-gray-700 rounded-lg shadow-xl py-1 text-gray-100"
      onClick={(e) => e.stopPropagation()}
      onContextMenu={(e) => e.preventDefault()}
    >
      <button className={item} disabled={!sheetHas} onClick={run(() => onTakeSheet(row, field))}
        title={sheetHas ? undefined : 'В таблице бухгалтера для этой ячейки значения нет'}>
        Взять из таблицы <span className="text-gray-400">({sheetHas ? showValue(field, sheetValue) : '—'})</span>
      </button>
      {(field === JIRA_HOURS_FIELD || field === JIRA_RATE_FIELD) && (
        <button className={item} disabled={!hasJira} onClick={run(() => onTakeJira(row, field, jiraValue))}
          title={hasJira ? undefined : 'Нет данных Jira: не привязан сотрудник или нет часов/карточки со ставкой'}>
          Взять из Jira <span className="text-gray-400">({hasJira ? showValue(field, jiraValue) : '—'})</span>
        </button>
      )}
      <button className={item} onClick={run(() => onZero(row, field, isText))}>
        {isText ? 'Очистить' : 'Обнулить'}
      </button>
      <div className="my-1 border-t border-gray-800" />
      {(field === JIRA_HOURS_FIELD || field === JIRA_RATE_FIELD) && (
        jiraLink ? (
          <a className={item} href={jiraLink} target="_blank" rel="noreferrer" onClick={onClose}>Посмотреть в Jira</a>
        ) : (
          <button className={item} disabled title="Нужен привязанный сотрудник с email (для часов) или карточка Developer со ставкой">
            Посмотреть в Jira
          </button>
        )
      )}
      {sheetLink ? (
        <a className={item} href={sheetLink} target="_blank" rel="noreferrer" onClick={onClose}>
          Посмотреть в таблице <span className="text-gray-400">({sheetCell})</span>
        </a>
      ) : (
        <button className={item} disabled
          title={row.source === 'jira' ? 'Строка создана из Jira, в таблице бухгалтера её нет' : 'Адрес ячейки появится после следующей синхронизации таблицы'}>
          Посмотреть в таблице
        </button>
      )}
    </div>
  )
}

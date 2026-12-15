import { usePersistedState } from '../../utils/persisted'
import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle, BarChart3, Building2, CheckCircle2, ChevronDown, ChevronRight, ExternalLink, History, Inbox, RefreshCw, Search, Users,
} from 'lucide-react'
import { outsourceProjectsApi, payrollEntriesApi, sheetsSyncApi } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { fmtDateTime } from '../../utils/dates'
import { useSort } from '../../utils/sort'
import SortableTh from '../../components/SortableTh'
import { departmentForPnlLabel, normName } from '../../utils/departments'
import HistoryModal from './HistoryModal'
import JournalModal from './JournalModal'
import AcceptAllButtons from './AcceptAllButtons'
import RevenueTabs from './RevenueTabs'
import AutoSyncToggle from '../../components/AutoSyncToggle'
import { fmt, fmtPct, describeWarning, findClientTab } from './format'
import { fmtHours } from '../../utils/hours'

const SHEET_URLS = {
  specialists: import.meta.env.VITE_OUTSTAFF_SHEET_URL || 'https://docs.google.com/spreadsheets',
  clients: import.meta.env.VITE_OUTSOURCE_SHEET_URL || 'https://docs.google.com/spreadsheets',
  company: import.meta.env.VITE_COMPANY_PNL_SHEET_URL || 'https://docs.google.com/spreadsheets',
  services: import.meta.env.VITE_SERVICES_SHEET_URL || 'https://docs.google.com/spreadsheets',
}

const TABS = [
  { key: 'specialists', label: 'Аутстафф', source: 'outstaff_pnl', icon: Users },
  { key: 'clients', label: 'Аутсорс', source: 'outsource_budget', icon: Building2 },
  { key: 'company', label: 'P&L компании', source: 'company_pnl', icon: BarChart3 },
]

const SECTION_TITLES = {
  specialists: 'Выручка · Аутстафф',
  clients: 'Выручка · Аутсорс',
  company: 'Выручка · P&L компании',
}

// Раздел меню = модуль синхронизации: какой переключатель автосинка и какие
// источники обновляет кнопка (в P&L компании «Сервисы» живут внутри раздела).
const SECTION_MODULES = { specialists: 'outstaff', clients: 'outsource', company: 'company_pnl' }
const SECTION_SOURCES = {
  specialists: ['outstaff_pnl'],
  clients: ['outsource_budget', 'outsource_projects'],
  company: ['company_pnl', 'services_budget'],
}

const SECTION_PATHS = {
  specialists: '/revenue/outstaff',
  clients: '/revenue/outsource',
  company: '/revenue/company-pnl',
}

const SECTION_SUBTITLES = {
  specialists: 'Выручка и маржа по специалистам из бухгалтерской таблицы — с историей изменений',
  clients: 'Выручка и маржа по клиентам из «Бюджета Аутсорса» — с историей изменений',
  company: 'Сводный P&L компании по месяцам — с историей изменений; справа — данные системы по отделам и сервисам',
}

const BLOCKS = [
  { key: 'bmp', label: 'БМП' },
  { key: 'op', label: 'ОП' },
  { key: 'fact', label: 'Факт' },
]

const QUERIES = {
  specialists: ['outstaff-pnl', sheetsSyncApi.outstaffPnl],
  clients: ['outsource-budget', sheetsSyncApi.outsourceBudget],
  company: ['company-pnl', sheetsSyncApi.companyPnl],
}

const MONTHS_SHORT = ['Янв', 'Фев', 'Мар', 'Апр', 'Май', 'Июн', 'Июл', 'Авг', 'Сен', 'Окт', 'Ноя', 'Дек']
const MONTHS_FULL = [
  'Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь',
  'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь',
]

const pad = (m) => String(m).padStart(2, '0')
const periodKey = (year, month) => `${year}-${pad(month)}`

function numTone(n) {
  if (n === null || n === undefined) return 'text-gray-500'
  return Number(n) < 0 ? 'text-red-400' : 'text-gray-300'
}

function WarningBadge({ warnings }) {
  if (!warnings?.length) return null
  const title = warnings.map((w) => `${w.column}: ошибка в источнике («${w.raw_value}»)`).join('\n')
  return (
    <span title={title} className="inline-flex items-center text-amber-400 ml-1.5 align-middle">
      <AlertTriangle size={13} />
    </span>
  )
}

function Segmented({ items, value, onChange }) {
  return (
    <div className="inline-flex p-1 bg-gray-900 border border-gray-800 rounded-xl">
      {items.map(({ key, label, icon: Icon }) => (
        <button
          key={key}
          onClick={() => onChange(key)}
          className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-sm transition-colors ${
            value === key ? 'bg-blue-600 text-white shadow' : 'text-gray-400 hover:text-gray-200'
          }`}
        >
          {Icon && <Icon size={14} />}
          {label}
        </button>
      ))}
    </div>
  )
}

// ── Итоговые карточки ────────────────────────────────────────────────────

function sumField(rows, key) {
  let total = 0
  let missing = 0
  for (const row of rows) {
    const v = row[key]
    if (v === null || v === undefined) missing += 1
    else total += Number(v)
  }
  return { total, missing }
}

function StatCard({ label, value, missing, tone = 'text-white', hours = false }) {
  return (
    <div className="bg-gray-900 border border-gray-800 rounded-2xl px-5 py-4">
      <div className="text-xs uppercase tracking-wider text-gray-500">{label}</div>
      <div className={`mt-1.5 text-2xl font-semibold tabular-nums ${tone}`}>{hours ? fmtHours(value) : fmt(value)}</div>
      {missing > 0 && <div className="mt-1 text-xs text-amber-500/80">нет значения у {missing} стр.</div>}
    </div>
  )
}

function Summary({ tab, rows, block }) {
  const incomeKey = tab === 'specialists' ? `${block}_revenue` : `${block}_income`
  const income = sumField(rows, incomeKey)
  const expense = sumField(rows, `${block}_expense`)
  const margin = sumField(rows, `${block}_margin`)
  const hours = tab === 'specialists' ? sumField(rows, `${block}_hours`) : null

  return (
    <div className={`grid gap-3 mb-5 ${hours ? 'grid-cols-2 lg:grid-cols-4' : 'grid-cols-1 sm:grid-cols-3'}`}>
      <StatCard label="Доход" value={income.total} missing={income.missing} />
      <StatCard label="Расход" value={expense.total} missing={expense.missing} />
      <StatCard
        label="Маржа"
        value={margin.total}
        missing={margin.missing}
        tone={margin.total < 0 ? 'text-red-400' : 'text-emerald-400'}
      />
      {hours && <StatCard label="Часы" value={hours.total} missing={hours.missing} hours />}
    </div>
  )
}

// ── Таблицы ──────────────────────────────────────────────────────────────

const rowClass = 'border-b border-gray-800/60 last:border-0 cursor-pointer hover:bg-gray-800/40 transition-colors'
const numCell = 'px-4 py-3 text-right tabular-nums'
const headRow = 'border-b border-gray-800 text-left text-xs text-gray-500 uppercase tracking-wider bg-gray-900/60'

function useColumnHeader(sortState) {
  const { sortKey, sortDir, toggleSort } = sortState
  return (label, key, right) => (
    <SortableTh
      label={label} sortKey={key} currentKey={sortKey} currentDir={sortDir} onSort={toggleSort}
      align={right ? 'right' : 'left'} className={right ? 'text-right' : ''}
    />
  )
}

function SpecialistsTable({ rows, block, onHistory }) {
  const sortState = useSort(rows)
  const th = useColumnHeader(sortState)

  return (
    <table className="w-full text-sm">
      <thead>
        <tr className={headRow}>
          {th('Специалист', 'specialist_name')}
          {th('Проект', 'project')}
          {th('Часы', `${block}_hours`, true)}
          {th('Доход', `${block}_revenue`, true)}
          {th('Доп. затраты', `${block}_extra_costs`, true)}
          {th('Расход', `${block}_expense`, true)}
          {th('Маржа', `${block}_margin`, true)}
          {th('Маржин-ть', `${block}_margin_pct`, true)}
        </tr>
      </thead>
      <tbody>
        {sortState.sorted.map((row) => (
          <tr
            key={row.id}
            className={rowClass}
            onClick={() =>
              onHistory({
                kind: 'outstaff',
                params: { specialist_name: row.specialist_name, project: row.project, stack: row.stack },
                title: `${row.specialist_name} — ${row.project} (${row.stack})`,
              })
            }
          >
            <td className="px-4 py-3">
              <div className="text-gray-100 font-medium">
                {row.specialist_name}
                <WarningBadge warnings={row.parse_warnings} />
              </div>
              {row.manager_name && <div className="text-xs text-gray-500">менеджер: {row.manager_name}</div>}
            </td>
            <td className="px-4 py-3">
              <div className="text-gray-300">{row.project}</div>
              <div className="text-xs text-gray-500">{[row.client_name, row.stack].filter(Boolean).join(' · ')}</div>
            </td>
            <td className={`${numCell} text-gray-400`}>{fmtHours(row[`${block}_hours`])}</td>
            <td className={`${numCell} text-gray-100 font-medium`}>{fmt(row[`${block}_revenue`])}</td>
            <td className={`${numCell} text-gray-400`}>{fmt(row[`${block}_extra_costs`])}</td>
            <td className={`${numCell} text-gray-400`}>{fmt(row[`${block}_expense`])}</td>
            <td className={`${numCell} font-medium ${numTone(row[`${block}_margin`])}`}>{fmt(row[`${block}_margin`])}</td>
            <td className={`${numCell} ${numTone(row[`${block}_margin_pct`])}`}>{fmtPct(row[`${block}_margin_pct`])}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}


// Клик по строке открывает на сайте таблицу клиента (его вкладку из исходной
// таблицы), если вкладка нашлась; история изменений — отдельной кнопкой в строке.
function ClientsTable({ rows, block, onHistory, tabs, onOpenTab }) {
  const sortState = useSort(rows)
  const th = useColumnHeader(sortState)

  const openHistory = (row) =>
    onHistory({
      kind: 'budget',
      params: { client_name: row.client_name, work_name: row.work_name },
      title: `${row.client_name} — ${row.work_name || 'без названия работы'}`,
    })

  return (
    <table className="w-full text-sm">
      <thead>
        <tr className={headRow}>
          {th('Клиент', 'client_name')}
          {th('Доход', `${block}_income`, true)}
          {block === 'fact' && th('Согласовано с заказчиком', 'fact_income_agreed', true)}
          {th('Расход', `${block}_expense`, true)}
          {th('Маржа', `${block}_margin`, true)}
          {th('Маржин-ть', `${block}_margin_pct`, true)}
          <th className="px-4 py-3 w-10"></th>
        </tr>
      </thead>
      <tbody>
        {sortState.sorted.map((row) => {
          const clientTab = row.project_tab ?? findClientTab(tabs, row.client_name)
          return (
          <tr
            key={row.id}
            className={rowClass}
            title={clientTab ? `Открыть таблицу «${clientTab.title}»` : 'Открыть историю изменений'}
            onClick={() => (clientTab ? onOpenTab(clientTab) : openHistory(row))}
          >
            <td className="px-4 py-3">
              <div className="text-gray-100 font-medium">{row.client_name}</div>
              {row.work_name && <div className="text-xs text-gray-500">{row.work_name}</div>}
              {row.project_only && (
                <div className="text-xs text-sky-400" title="В бюджете клиентов за этот месяц строки нет: итоги посчитаны по таблице проекта">
                  по таблице проекта
                </div>
              )}
            </td>
            <td className={`${numCell} text-gray-100 font-medium`}>{fmt(row[`${block}_income`])}</td>
            {block === 'fact' && (
              <td className={`${numCell} text-gray-400`}>
                {fmt(row.fact_income_agreed)}
                <WarningBadge warnings={row.parse_warnings} />
              </td>
            )}
            <td className={`${numCell} text-gray-400`}>{fmt(row[`${block}_expense`])}</td>
            <td className={`${numCell} font-medium ${numTone(row[`${block}_margin`])}`}>{fmt(row[`${block}_margin`])}</td>
            <td className={`${numCell} ${numTone(row[`${block}_margin_pct`])}`}>{fmtPct(row[`${block}_margin_pct`])}</td>
            <td className="px-3 py-3 text-right">
              {!row.project_only && (
              <button
                type="button"
                title="История изменений"
                aria-label="История изменений"
                onClick={(e) => {
                  e.stopPropagation()
                  openHistory(row)
                }}
                className="p-1.5 rounded-lg text-gray-500 hover:text-gray-200 hover:bg-gray-800"
              >
                <History size={15} />
              </button>
              )}
            </td>
          </tr>
          )
        })}
      </tbody>
    </table>
  )
}

// Ячейка колонки «По данным системы»: у строки-отдела — сумма начислений
// сотрудников отдела за месяц, у строки «Сервисы» — сумма платежей из «Бюджета
// сервисов». Клик раскрывает состав суммы.
const SERVICES_LABEL = normName('Сервисы')
const SERVICES_KEY = '__services__'

function PayrollCell({ dept, expanded, onToggle, title = 'Показать сотрудников отдела' }) {
  if (!dept) return <span className="text-gray-700">—</span>
  const total = dept.employees_total
  const withPayroll = dept.employees_with_payroll
  return (
    <span className="inline-flex flex-col items-end">
      <button
        onClick={(e) => {
          e.stopPropagation()
          onToggle()
        }}
        title={title}
        className="inline-flex items-center gap-1 text-gray-100 hover:text-blue-400 tabular-nums"
      >
        {expanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
        {fmt(dept.gross_amount)}
      </button>
      {total !== undefined && (
        <span
          className={`text-[11px] leading-tight ${withPayroll < total ? 'text-amber-400/90' : 'text-gray-500'}`}
          title={
            total === 0
              ? 'В отделе нет сотрудников'
              : `Сотрудников в отделе: ${total}; с начислением за месяц: ${withPayroll}`
          }
        >
          {total === 0 ? 'нет сотрудников' : `${total} сотр. · начислено ${withPayroll}`}
        </span>
      )}
    </span>
  )
}

function CompanyPnlTable({ rows, onHistory, payrollByDept, services, servicesTab }) {
  const [expanded, setExpanded] = useState(() => new Set())
  const toggle = (name) =>
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(name)) next.delete(name)
      else next.add(name)
      return next
    })

  // начисления по отделам, ключ — нормализованное название отдела
  const payrollMap = new Map((payrollByDept ?? []).filter((d) => d.department).map((d) => [normName(d.department), d]))
  const matchedKeys = new Set()
  for (const row of rows) {
    const dept = departmentForPnlLabel(row.metric_label)
    if (dept) matchedKeys.add(normName(dept))
  }
  // отделы с начислениями, которым не нашлось строки в P&L (включая «без отдела»)
  const unmatched = (payrollByDept ?? []).filter((d) => !d.department || !matchedKeys.has(normName(d.department)))

  const servicesTotal = (services ?? []).reduce((sum, r) => sum + (r.amount_rub == null ? 0 : Number(r.amount_rub)), 0)

  // строки уже отсортированы бэкендом по source_row_number — группируем по
  // секциям подряд, как в самом листе (Аутстафф / Проектная деятельность / ...)
  const sections = []
  for (const row of rows) {
    let section = sections[sections.length - 1]
    if (!section || section.name !== row.section) {
      section = { name: row.section, rows: [] }
      sections.push(section)
    }
    section.rows.push(row)
  }

  return (
    <table className="w-full text-sm">
      <thead>
        <tr className={headRow}>
          <th className="px-4 py-3 font-medium">Показатель</th>
          <th className="px-4 py-3 font-medium text-right">БМП</th>
          <th className="px-4 py-3 font-medium text-right">ОПП</th>
          <th className="px-4 py-3 font-medium text-right">Факт</th>
          <th
            className="px-4 py-3 font-medium text-right"
            title="Отделы — начисления сотрудников за месяц (gross); «Сервисы» — платежи из «Бюджета сервисов»"
          >
            По данным системы
          </th>
        </tr>
      </thead>
      <tbody>
        {sections.map((section) => (
          <Fragment key={section.name}>
            <tr className="bg-gray-800/40 border-y border-gray-800">
              <td colSpan={5} className="px-4 py-2.5 text-gray-100 font-semibold border-l-2 border-blue-500">
                {section.name}
              </td>
            </tr>
            {section.rows.map((row) => {
              const deptName = departmentForPnlLabel(row.metric_label)
              const dept = deptName ? payrollMap.get(normName(deptName)) : null
              const isServices = normName(row.metric_label) === SERVICES_LABEL
              const isOpen = isServices ? expanded.has(SERVICES_KEY) : !!deptName && expanded.has(deptName)
              return (
              <Fragment key={row.id}>
              <tr
                className={rowClass}
                onClick={() =>
                  onHistory({
                    kind: 'company',
                    params: { section: row.section, metric_label: row.metric_label },
                    title: `${row.section} — ${row.metric_label}`,
                  })
                }
              >
                <td className="px-4 py-3 text-gray-300 pl-6">
                  {row.metric_label}
                  <WarningBadge warnings={row.parse_warnings} />
                </td>
                <td className={`${numCell} ${numTone(row.bmp)}`}>{fmt(row.bmp)}</td>
                <td className={`${numCell} ${numTone(row.opp)}`}>{fmt(row.opp)}</td>
                <td className={`${numCell} font-medium ${row.fact < 0 ? 'text-red-400' : 'text-gray-100'}`}>{fmt(row.fact)}</td>
                <td className={numCell}>
                  {isServices ? (
                    services?.length ? (
                      <PayrollCell
                        dept={{ gross_amount: servicesTotal }}
                        expanded={isOpen}
                        onToggle={() => toggle(SERVICES_KEY)}
                        title="Показать платежи за сервисы"
                      />
                    ) : (
                      <span className="text-gray-700" title="За этот месяц нет данных в «Бюджете сервисов»">—</span>
                    )
                  ) : deptName ? (
                    <PayrollCell
                      dept={dept ?? { gross_amount: 0, employees_total: 0, employees_with_payroll: 0 }}
                      expanded={isOpen}
                      onToggle={() => toggle(deptName)}
                    />
                  ) : null}
                </td>
              </tr>
              {isOpen && isServices && <ServicesRows services={services} tab={servicesTab} />}
              {isOpen && !isServices && <DeptEmployeesRows dept={dept} name={deptName} />}
              </Fragment>
              )
            })}
          </Fragment>
        ))}
        {unmatched.length > 0 && (
          <>
            <tr className="bg-gray-800/40 border-y border-gray-800">
              <td colSpan={5} className="px-4 py-2.5 text-gray-100 font-semibold border-l-2 border-amber-500">
                Сотрудники и начисления вне строк P&L
              </td>
            </tr>
            {unmatched.map((d) => {
              const key = d.department ?? '__none__'
              const isOpen = expanded.has(key)
              return (
                <Fragment key={key}>
                  <tr className="border-b border-gray-800/60">
                    <td colSpan={4} className="px-4 py-3 pl-6 text-gray-300">
                      {d.department ?? 'Без отдела'}
                    </td>
                    <td className={numCell}>
                      <PayrollCell dept={d} expanded={isOpen} onToggle={() => toggle(key)} />
                    </td>
                  </tr>
                  {isOpen && <DeptEmployeesRows dept={d} name={d.department ?? 'Без отдела'} />}
                </Fragment>
              )
            })}
          </>
        )}
      </tbody>
    </table>
  )
}

// Раскрытие строки «Сервисы»: платежи месяца + ссылка на вкладку в исходной таблице
function ServicesRows({ services, tab }) {
  const href = tab ? `${SHEET_URLS.services}/edit?gid=${tab.gid}#gid=${tab.gid}` : SHEET_URLS.services
  return (
    <>
      {services.map((r) => (
        <tr key={r.id} className="bg-gray-950/40 text-xs">
          <td colSpan={4} className="px-4 py-2 pl-10 text-gray-400">
            {r.service_name}
            {r.description && <span className="text-gray-600"> · {r.description}</span>}
            {r.payment_source && <span className="text-gray-600"> · {r.payment_source}</span>}
          </td>
          <td className="px-4 py-2 text-right tabular-nums text-gray-300">{fmt(r.amount_rub)}</td>
        </tr>
      ))}
      <tr className="bg-gray-950/40 text-xs">
        <td colSpan={5} className="px-4 py-2 pl-10">
          <a
            href={href}
            target="_blank"
            rel="noreferrer"
            onClick={(e) => e.stopPropagation()}
            className="inline-flex items-center gap-1.5 text-gray-500 hover:text-gray-300"
          >
            {tab ? `Открыть вкладку «${tab.title}» в «Бюджете сервисов»` : 'Открыть «Бюджет сервисов»'}
            <ExternalLink size={11} />
          </a>
        </td>
      </tr>
    </>
  )
}

function DeptEmployeesRows({ dept, name }) {
  if (!dept?.employees?.length) {
    return (
      <tr className="bg-gray-950/40">
        <td colSpan={5} className="px-4 py-2.5 pl-10 text-xs text-gray-500">
          В отделе «{name}» нет сотрудников: назначьте отдел на странице «Сотрудники».
        </td>
      </tr>
    )
  }
  return dept.employees.map((e) => (
    <tr key={e.employee_id} className="bg-gray-950/40 text-xs">
      <td colSpan={4} className="px-4 py-2 pl-10 text-gray-400">
        {e.full_name}
        {e.has_payroll && e.status !== 'confirmed' && <span className="ml-2 text-amber-500/80">черновик</span>}
        {!e.has_payroll && (
          <span className="ml-2 text-amber-500/80">
            нет начисления за месяц{e.has_rate ? '' : ' · не назначена ставка'}
          </span>
        )}
      </td>
      <td className="px-4 py-2 text-right tabular-nums text-gray-300">{e.has_payroll ? fmt(e.gross_amount) : '—'}</td>
    </tr>
  ))
}

function Placeholder({ icon: Icon = Inbox, title, children }) {
  return (
    <div className="py-16 px-6 text-center">
      <Icon size={36} className="mx-auto text-gray-700 mb-3" />
      <p className="text-gray-300">{title}</p>
      {children && <p className="text-sm text-gray-500 mt-1.5">{children}</p>}
    </div>
  )
}

// ── Страница ─────────────────────────────────────────────────────────────

// Один компонент на три раздела меню: «Аутстафф», «Аутсорс», «P&L компании» —
// раздел задаётся маршрутом (см. App.jsx), а не переключателем внутри страницы.
export default function OutstaffRevenuePage({ section = 'specialists' }) {
  const { role } = useAuthStore()
  const isAdmin = role === 'admin'
  const queryClient = useQueryClient()

  const now = new Date()
  const tab = section
  const [block, setBlock] = usePersistedState(`revenue.${tab}.block`, 'fact')
  const [year, setYear] = usePersistedState(`revenue.${tab}.year`, now.getFullYear())
  const [month, setMonth] = usePersistedState(`revenue.${tab}.month`, now.getMonth() + 1)
  const [search, setSearch] = usePersistedState(`revenue.${tab}.search`, '')
  const [historyTarget, setHistoryTarget] = useState(null)
  const [journalOpen, setJournalOpen] = useState(false)
  const navigate = useNavigate()

  const jiraAll = useMutation({
    mutationFn: () => outsourceProjectsApi.applyJiraAll().then((r) => r.data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['project-table'] })
      queryClient.invalidateQueries({ queryKey: ['outsource-journal'] })
    },
  })

  const activeTab = TABS.find((t) => t.key === tab)
  const period = periodKey(year, month)

  const { data: status } = useQuery({
    queryKey: ['sheets-sync-status'],
    queryFn: () => sheetsSyncApi.status().then((r) => r.data),
  })
  const tabStatus = status?.[activeTab.source]

  // месяцы таблиц проектов (в том числе из Jira): у бюджета клиентов в таблице бухгалтера виден только текущий
  const { data: projectMonths } = useQuery({
    queryKey: ['outsource-project-months'],
    queryFn: () => outsourceProjectsApi.months().then((r) => r.data.months),
    enabled: tab === 'clients',
  })

  // месяцы, за которые реально есть данные, по годам — фильтр показывает только их
  const monthsByYear = useMemo(() => {
    const map = {}
    const periods = new Set(tabStatus?.available_periods ?? [])
    if (tab === 'clients') for (const m of projectMonths ?? []) periods.add(m)
    for (const p of periods) {
      const [y, m] = p.split('-').map(Number)
      ;(map[y] ||= []).push(m)
    }
    for (const y of Object.keys(map)) map[y].sort((a, b) => a - b)
    return map
  }, [tabStatus, projectMonths, tab])

  const years = useMemo(() => {
    const set = new Set(Object.keys(monthsByYear).map(Number))
    set.add(now.getFullYear())
    return [...set].sort((a, b) => a - b)
  }, [monthsByYear])
  const monthsOfYear = monthsByYear[year] ?? []

  // при первой загрузке — на самый свежий год с данными; дальше, если выбранного
  // месяца в этом году/источнике нет, — на последний месяц с данными
  const initialized = useRef(false)
  useEffect(() => {
    if (!tabStatus) return
    if (!initialized.current) {
      initialized.current = true
      const all = Object.keys(monthsByYear).map(Number).sort((a, b) => b - a)
      if (all.length && !monthsByYear[year]) {
        setYear(all[0])
        return
      }
    }
    if (monthsOfYear.length && !monthsOfYear.includes(month)) setMonth(monthsOfYear[monthsOfYear.length - 1])
  }, [tabStatus, monthsByYear, year, monthsOfYear, month])

  const hasData = monthsOfYear.includes(month)

  const { data: budgetTabs } = useQuery({
    queryKey: ['outsource-budget-tabs'],
    queryFn: () => sheetsSyncApi.outsourceBudgetTabs().then((r) => r.data.tabs),
    enabled: tab === 'clients',
    staleTime: 10 * 60 * 1000,
  })

  const { data: payrollByDept } = useQuery({
    queryKey: ['payroll-by-department', period],
    queryFn: () => payrollEntriesApi.byDepartment(`${period}-01`).then((r) => r.data),
    enabled: tab === 'company' && hasData,
  })

  // платежи за сервисы за месяц — для строки «Сервисы» в P&L; вкладка месяца — для ссылки
  const { data: servicesRows } = useQuery({
    queryKey: ['services-budget', period],
    queryFn: () => sheetsSyncApi.servicesBudget({ period: `${period}-01` }).then((r) => r.data),
    enabled: tab === 'company' && hasData,
  })
  const { data: servicesTabs } = useQuery({
    queryKey: ['services-budget-tabs'],
    queryFn: () => sheetsSyncApi.servicesBudgetTabs().then((r) => r.data.tabs),
    enabled: tab === 'company',
    staleTime: 10 * 60 * 1000,
  })
  const servicesTab = servicesTabs?.find(
    (t) => t.title.trim().toLowerCase() === `${MONTHS_FULL[month - 1]} ${year}`.toLowerCase()
  )

  const [queryKeyName, queryFn] = QUERIES[tab]
  const { data, isLoading } = useQuery({
    queryKey: [queryKeyName, period],
    queryFn: () => queryFn({ period: `${period}-01` }).then((r) => r.data),
    enabled: hasData,
  })

  const { data: projectSummary } = useQuery({
    queryKey: ['outsource-project-summary', period],
    queryFn: () => outsourceProjectsApi.summary(`${period}-01`).then((r) => r.data),
    enabled: tab === 'clients' && hasData,
  })

  // «Аутсорс» — одна таблица за месяц: строки бюджета клиентов (из таблицы бухгалтера) и проекты, которых в
  // бюджете этого месяца нет (например, месяц собран только из Jira) — их итоги берутся из таблицы проекта
  const tableData = useMemo(() => {
    if (!data) return []
    if (tab !== 'clients') return data
    const covered = new Set(data.map((row) => findClientTab(budgetTabs, row.client_name)?.gid).filter((g) => g != null))
    const extra = budgetTabs
      ? (projectSummary ?? [])
          .filter((item) => !covered.has(item.tab_gid))
          .map((item) => {
            const row = {
              id: `project-${item.tab_gid}`,
              client_name: item.tab_title,
              work_name: '',
              project_only: true,
              project_tab: { gid: item.tab_gid, title: item.tab_title },
              fact_income_agreed: item.totals.agreed_income_rub || null,
            }
            for (const b of ['bmp', 'op', 'fact']) {
              const income = item.totals[`${b}_income_rub`]
              const result = item.totals[`${b}_result_rub`]
              row[`${b}_income`] = income
              row[`${b}_expense`] = item.totals[`${b}_expense_rub`]
              row[`${b}_margin`] = result
              row[`${b}_margin_pct`] = income ? result / income : null
            }
            return row
          })
      : []
    return [...data, ...extra]
  }, [data, tab, budgetTabs, projectSummary])

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q || tab === 'company') return tableData
    const fields =
      tab === 'specialists'
        ? ['specialist_name', 'manager_name', 'project', 'client_name', 'stack']
        : ['client_name', 'work_name']
    return tableData.filter((row) => fields.some((f) => row[f] && row[f].toLowerCase().includes(q)))
  }, [tableData, search, tab])

  const syncMutation = useMutation({
    // кнопка обновляет только источники этого раздела; ответы склеиваем в один
    mutationFn: async () => {
      const merged = {}
      for (const source of SECTION_SOURCES[tab]) {
        const data = (await sheetsSyncApi.run({ year, source })).data
        if (data.skipped) return data
        Object.assign(merged, data)
      }
      return merged
    },
    onSettled: () => queryClient.invalidateQueries(),
  })

  const results = syncMutation.data && !syncMutation.data.skipped ? syncMutation.data : null
  const syncErrors = results
    ? [...TABS.map((t) => ({ label: t.label, source: t.source })), { label: 'Сервисы', source: 'services_budget' }, { label: 'Таблицы проектов', source: 'outsource_projects' }]
        .filter((t) => results[t.source]?.ok === false)
        .map((t) => ({ label: t.label, text: results[t.source].error }))
    : []

  // зелёное «обновлено» гаснет само; ошибки остаются, пока не нажали снова
  useEffect(() => {
    if (!syncMutation.isSuccess || syncErrors.length) return
    const t = setTimeout(() => syncMutation.reset(), 4000)
    return () => clearTimeout(t)
  }, [syncMutation.isSuccess, syncErrors.length])

  // ошибка прошлого (например, ночного) прогона — только если нет свежего результата
  const staleError = !results && tabStatus?.last_error ? [{ label: activeTab.label, text: tabStatus.last_error }] : []
  const errors = syncErrors.length ? syncErrors : staleError

  return (
    <div className="p-6">
      {/* Заголовок + обновление */}
      <div className="flex items-start justify-between gap-4 flex-wrap mb-6">
        <div>
          <h1 className="text-2xl font-bold text-white">{SECTION_TITLES[tab]}</h1>
          <p className="text-sm text-gray-500 mt-1">{SECTION_SUBTITLES[tab]}</p>
          <div className="flex items-center gap-2 mt-3 flex-wrap">
            <button
              onClick={() => setJournalOpen(true)}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-gray-800 hover:bg-gray-700 text-gray-200 rounded-lg text-sm"
              title="Что менялось на этой странице: когда, что и кем"
            >
              <History size={14} />
              Журнал изменений
            </button>
            {tab === 'clients' && (
              <button
                onClick={() => jiraAll.mutate()}
                disabled={jiraAll.isPending}
                className="flex items-center gap-1.5 px-3 py-1.5 bg-gray-800 hover:bg-gray-700 disabled:opacity-50 text-gray-200 rounded-lg text-sm"
                title="Подтянуть из Jira часы и ставки по всем проектам, добавить новые месяцы и людей, которых нет в таблице"
              >
                <RefreshCw size={14} className={jiraAll.isPending ? 'animate-spin' : ''} />
                {jiraAll.isPending ? 'Обновляю из Jira...' : 'Обновить из Jira'}
              </button>
            )}
          </div>
          {tab === 'clients' && (
            <div className="mt-2">
              <AcceptAllButtons />
            </div>
          )}
          {tab === 'clients' && jiraAll.isSuccess && (
            <p className="text-xs text-emerald-400 mt-2">
              Из Jira: новых строк {jiraAll.data.created}, часы обновлены у {jiraAll.data.refreshed + jiraAll.data.filled}, ставки подставлены у{' '}
              {jiraAll.data.rates_filled}.
            </p>
          )}
          {tab === 'clients' && jiraAll.isError && (
            <p className="text-xs text-red-400 mt-2">Не удалось обновить из Jira. Попробуйте ещё раз.</p>
          )}
        </div>
        {isAdmin && (
          <div className="flex flex-col items-end gap-2">
            <AutoSyncToggle module={SECTION_MODULES[tab]} canEdit={isAdmin} />
            <button
              onClick={() => syncMutation.mutate()}
              disabled={syncMutation.isPending || status?.configured === false}
              className="flex items-center gap-2 px-4 py-2.5 bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white rounded-xl text-sm font-medium shadow"
              title="Загрузит данные этого раздела за выбранный год из Google Таблиц"
            >
              <RefreshCw size={15} className={syncMutation.isPending ? 'animate-spin' : ''} />
              {syncMutation.isPending ? 'Синхронизирую...' : `Синхронизировать за ${year} год`}
            </button>
            <span className="text-xs text-gray-600">
              {tabStatus?.last_synced_at ? `Последнее обновление: ${fmtDateTime(tabStatus.last_synced_at)}` : 'Ещё не обновлялось'}
            </span>
          </div>
        )}
      </div>

      {/* Сообщения о состоянии */}
      {status?.configured === false && (
        <div className="mb-4 p-3 rounded-xl bg-amber-900/20 border border-amber-700/40 text-sm text-amber-300">
          Не настроен доступ к Google Таблицам на сервере — обновление недоступно.
        </div>
      )}
      {syncMutation.isSuccess && results && syncErrors.length === 0 && (
        <div className="mb-4 p-3 rounded-xl bg-emerald-900/20 border border-emerald-700/40 text-sm text-emerald-300 flex items-center gap-2">
          <CheckCircle2 size={16} /> Данные за {year} год обновлены.
        </div>
      )}
      {syncMutation.isError && (
        <div className="mb-4 p-3 rounded-xl bg-red-900/20 border border-red-700/40 text-sm text-red-300">
          Не удалось связаться с сервером. Попробуйте ещё раз.
        </div>
      )}
      {errors.length > 0 && (
        <div className="mb-4 p-3 rounded-xl bg-red-900/20 border border-red-700/40 text-sm text-red-300 space-y-1">
          {errors.map((e) => (
            <p key={e.label}>
              <span className="font-medium">{e.label}:</span> {e.text}
            </p>
          ))}
        </div>
      )}

      {/* Разделы */}
      <div className="flex items-center gap-3 flex-wrap mb-4">
        <RevenueTabs />
        {tab !== 'company' && (
          <div className="flex items-center gap-2">
            <span className="text-xs text-gray-500">Показатель</span>
            <Segmented items={BLOCKS} value={block} onChange={setBlock} />
          </div>
        )}
      </div>

      {/* Год и месяц */}
      <div className="flex items-center gap-4 flex-wrap mb-5">
        <div className="flex items-center gap-1.5">
          {years.map((y) => (
            <button
              key={y}
              onClick={() => setYear(y)}
              className={`px-3 py-1.5 rounded-lg text-sm font-medium ${
                y === year ? 'bg-gray-100 text-gray-900' : 'text-gray-400 hover:bg-gray-800'
              }`}
            >
              {y}
            </button>
          ))}
        </div>
        <div className="h-5 w-px bg-gray-800" />
        {monthsOfYear.length ? (
          <div className="flex items-center gap-1.5 flex-wrap">
            {monthsOfYear.map((m) => (
              <button
                key={m}
                onClick={() => setMonth(m)}
                title={MONTHS_FULL[m - 1]}
                className={`px-3 py-1.5 rounded-full text-sm ${
                  m === month ? 'bg-blue-600 text-white' : 'bg-gray-900 border border-gray-800 text-gray-300 hover:border-gray-600'
                }`}
              >
                {MONTHS_SHORT[m - 1]}
              </button>
            ))}
          </div>
        ) : (
          <span className="text-sm text-gray-500">за {year} год данных пока нет</span>
        )}
      </div>

      {/* Итоги + таблица */}
      {hasData && tab !== 'company' && !isLoading && <Summary tab={tab} rows={rows} block={block} />}

      <div className="bg-gray-900 rounded-2xl border border-gray-800 overflow-hidden">
        {tab !== 'company' && hasData && (
          <div className="flex items-center justify-between gap-3 px-4 py-3 border-b border-gray-800">
            <div className="text-sm text-gray-400">
              {MONTHS_FULL[month - 1]} {year} · {rows.length} {rows.length === 1 ? 'строка' : 'строк'}
            </div>
            <div className="relative">
              <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Найти по имени, проекту, клиенту"
                className="bg-gray-800 border border-gray-700 rounded-lg pl-9 pr-3 py-1.5 text-sm text-gray-100 focus:outline-none focus:border-blue-500 w-72"
              />
            </div>
          </div>
        )}

        <div className="overflow-x-auto">
          {!hasData ? (
            <Placeholder title={`За ${year} год данных нет`}>
              {isAdmin ? 'Нажмите «Синхронизировать» — приложение загрузит вкладки года из таблицы.' : 'Попросите администратора обновить данные.'}
            </Placeholder>
          ) : isLoading ? (
            <div className="p-8 text-sm text-gray-500">Загрузка...</div>
          ) : !tableData.length ? (
            <Placeholder title="За этот месяц строк нет" />
          ) : !rows.length ? (
            <Placeholder title="Ничего не найдено">Попробуйте изменить запрос.</Placeholder>
          ) : tab === 'specialists' ? (
            <SpecialistsTable key={block} rows={rows} block={block} onHistory={setHistoryTarget} />
          ) : tab === 'clients' ? (
            <ClientsTable key={block} rows={rows} block={block} onHistory={setHistoryTarget} tabs={budgetTabs} onOpenTab={(t) => navigate(`/revenue/outsource/${t.gid}?month=${period}-01`)} />
          ) : (
            <CompanyPnlTable
              rows={rows}
              onHistory={setHistoryTarget}
              payrollByDept={payrollByDept}
              services={servicesRows}
              servicesTab={servicesTab}
            />
          )}
        </div>
      </div>

      <div className="flex items-center justify-between mt-3 text-xs text-gray-600">
        <span>
          {tab === 'clients'
            ? 'Клик по строке открывает страницу проекта; история изменений — кнопка с часами в конце строки.'
            : 'Нажмите на строку, чтобы посмотреть историю её изменений.'}
        </span>
        <a href={SHEET_URLS[tab]} target="_blank" rel="noreferrer" className="flex items-center gap-1.5 hover:text-gray-300">
          Открыть исходную таблицу
          <ExternalLink size={12} />
        </a>
      </div>

      {journalOpen && <JournalModal section={tab} onClose={() => setJournalOpen(false)} />}

      {historyTarget && (
        <HistoryModal
          kind={historyTarget.kind}
          params={historyTarget.params}
          title={historyTarget.title}
          onClose={() => setHistoryTarget(null)}
        />
      )}

    </div>
  )
}

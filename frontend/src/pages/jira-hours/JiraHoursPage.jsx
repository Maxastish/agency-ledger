import { usePersistedState } from '../../utils/persisted'
import MonthPicker from '../../components/MonthPicker'
import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ListTree, ExternalLink, RefreshCw, FileSpreadsheet } from 'lucide-react'
import { employeesApi, jiraSyncApi } from '../../api/client'
import { fmtDateTime } from '../../utils/dates'
import { fmtHours } from '../../utils/hours'
import { useAuthStore } from '../../store/auth'
import { useSort } from '../../utils/sort'
import SortableTh from '../../components/SortableTh'
import AutoSyncToggle from '../../components/AutoSyncToggle'
import { downloadEmployeeTimesheet } from '../statements/common'

const JIRA_BASE_URL = import.meta.env.VITE_JIRA_BASE_URL || 'https://your-org.atlassian.net'
const PAYROLL_STATUS_LABELS = { draft: 'Черновик', confirmed: 'Подтверждено' }

function currentMonth() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

function fmt(n) {
  if (n === null || n === undefined) return '—'
  return Number(n).toLocaleString('ru-RU', { maximumFractionDigits: 2 })
}

function fmtPeriod(period) {
  const [y, m] = period.split('-')
  return `${m}.${y}`
}

function daysInMonth(period) {
  const [y, m] = period.split('-').map(Number)
  return new Date(y, m, 0).getDate()
}

function WorklogDetailModal({ employeeId, period, employeeName, onClose }) {
  const { data, isLoading } = useQuery({
    queryKey: ['jira-worklogs', employeeId, period],
    queryFn: () => jiraSyncApi.worklogs(employeeId, period).then((r) => r.data),
  })

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <div className="bg-gray-900 rounded-xl border border-gray-700 p-6 w-96">
        <h2 className="font-bold text-white mb-1">Часы из Jira</h2>
        <p className="text-xs text-gray-500 mb-4">{employeeName}</p>

        {isLoading ? (
          <p className="text-sm text-gray-500">Загрузка...</p>
        ) : !data?.length ? (
          <p className="text-sm text-gray-500">Нет данных за этот период</p>
        ) : (
          <div className="space-y-2">
            {data.map((w, i) => (
              <div key={i} className="flex items-start justify-between gap-3 text-sm">
                <div className="min-w-0">
                  <a
                    href={`${JIRA_BASE_URL}/browse/${w.jira_issue_key}`}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center gap-1 text-blue-400 hover:text-blue-300"
                  >
                    {w.jira_issue_key}
                    <ExternalLink size={11} />
                  </a>
                  {w.issue_summary && (
                    <div className="text-xs text-gray-400 truncate" title={w.issue_summary}>
                      {w.issue_summary}
                    </div>
                  )}
                </div>
                <span className="text-gray-500 whitespace-nowrap">{fmtHours(w.hours)}</span>
              </div>
            ))}
            <div className="flex items-center justify-between text-sm pt-2 border-t border-gray-800 font-medium">
              <span className="text-gray-200">Итого</span>
              <span className="text-gray-200">{fmtHours(data.reduce((s, w) => s + Number(w.hours), 0))}</span>
            </div>
          </div>
        )}

        <button onClick={onClose} className="w-full mt-5 py-2 bg-gray-700 text-gray-300 rounded-lg text-sm">
          Закрыть
        </button>
      </div>
    </div>
  )
}

const SYNC_POLL_MS = 3000
const SYNC_GIVE_UP_MS = 5 * 60 * 1000

// Синхронизация с Jira прямо отсюда (раньше кнопка была только в «Настройках»).
// Сервер запускает её в фоне, поэтому после клика ждём, пока в статусе появится
// новый прогон, и тогда перечитываем часы.
function SyncNowButton() {
  const queryClient = useQueryClient()
  const [waitingSince, setWaitingSince] = useState(null) // { baseline, startedAt }
  const [message, setMessage] = useState(null) // { ok, text }
  const [since, setSince] = useState('') // перечитать все часы, изменённые с этой даты

  const marker = (s) => s?.last_run?.finished_at || s?.last_synced_at || null

  const { data: status } = useQuery({
    queryKey: ['jira-sync-status'],
    queryFn: () => jiraSyncApi.status().then((r) => r.data),
    refetchInterval: waitingSince ? SYNC_POLL_MS : false,
  })

  const runMutation = useMutation({
    mutationFn: (since) => jiraSyncApi.run(since),
    onMutate: () => {
      setMessage(null)
      setWaitingSince({ baseline: marker(status), errorBaseline: status?.last_error?.at ?? null, startedAt: Date.now() })
    },
    onError: (e) => {
      setWaitingSince(null)
      setMessage({ ok: false, text: e?.response?.data?.detail || 'Не удалось запустить синхронизацию' })
    },
  })

  useEffect(() => {
    if (!waitingSince) return
    if (status?.last_error && status.last_error.at !== waitingSince.errorBaseline) {
      setWaitingSince(null)
      setMessage({ ok: false, text: status.last_error.message })
    } else if (marker(status) && marker(status) !== waitingSince.baseline) {
      setWaitingSince(null)
      setMessage({ ok: true, text: 'Часы обновлены' })
      queryClient.invalidateQueries({ queryKey: ['jira-hours-summary'] })
      queryClient.invalidateQueries({ queryKey: ['jira-hours-grid'] })
      queryClient.invalidateQueries({ queryKey: ['jira-worklogs'] })
    }
  }, [status, waitingSince, queryClient])

  // статус не меняется, пока прогон не завершился, так что эффект выше сам не
  // перезапустится — отдельный таймер, чтобы кнопка не крутилась вечно
  useEffect(() => {
    if (!waitingSince) return undefined
    const timer = setTimeout(() => {
      setWaitingSince(null)
      setMessage({ ok: false, text: 'Синхронизация идёт дольше обычного — обновите страницу через пару минут' })
    }, SYNC_GIVE_UP_MS)
    return () => clearTimeout(timer)
  }, [waitingSince])

  const running = !!waitingSince

  return (
    <div className="flex items-center gap-3">
      {message && <span className={`text-xs max-w-md ${message.ok ? 'text-green-400' : 'text-red-400'}`}>{message.text}</span>}
      {!message && status?.last_error && (
        <span className="text-xs text-red-400 max-w-md" title={`Ошибка от ${fmtDateTime(status.last_error.at)}`}>
          {status.last_error.message}
        </span>
      )}
      {!message && !status?.last_error && status?.last_run?.finished_at && (
        <span className="text-xs text-gray-500" title="Время последнего запуска, даже если новых часов не было">
          Последний запуск {fmtDateTime(status.last_run.finished_at)}
        </span>
      )}
      <input
        type="date"
        value={since}
        onChange={(e) => setSince(e.target.value)}
        title="Дата, с которой перечитать часы из Jira (например, после активации сотрудника)"
        className="bg-gray-800 border border-gray-700 rounded-lg px-2 py-2 text-sm text-gray-100 w-36"
      />
      <button
        onClick={() => runMutation.mutate(since)}
        disabled={running || !since || status?.configured === false}
        title="Перечитать из Jira все часы, изменённые с выбранной даты, а не только свежие"
        className="flex items-center gap-1.5 px-3 py-2 bg-gray-800 hover:bg-gray-700 disabled:opacity-50 text-gray-200 rounded-lg text-sm"
      >
        Перечитать с даты
      </button>
      <button
        onClick={() => runMutation.mutate(undefined)}
        disabled={running || status?.configured === false}
        title={status?.configured === false ? 'Токен Jira не настроен' : 'Подтянуть свежие часы из Jira'}
        className="flex items-center gap-1.5 px-3 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-sm"
      >
        <RefreshCw size={14} className={running ? 'animate-spin' : ''} />
        {running ? 'Синхронизация…' : 'Синхронизировать'}
      </button>
    </div>
  )
}

function BackfillDailyButton() {
  const [done, setDone] = useState(false)
  const mutation = useMutation({
    mutationFn: () => jiraSyncApi.backfillDaily(['2026-08-01', '2026-09-01']),
    onSuccess: () => setDone(true),
  })

  return (
    <div className="flex items-center gap-2">
      <button
        onClick={() => mutation.mutate()}
        disabled={mutation.isPending}
        className="flex items-center gap-1.5 px-3 py-2 bg-gray-800 hover:bg-gray-700 disabled:opacity-50 text-gray-200 rounded-lg text-sm"
        title="Дозаполнить дневную разбивку за август и сентябрь по уже синканным часам"
      >
        <RefreshCw size={14} className={mutation.isPending ? 'animate-spin' : ''} />
        Дозаполнить дни (авг+сен)
      </button>
      {done && <span className="text-xs text-green-400">Запущено в фоне — обновите через пару минут</span>}
    </div>
  )
}

export default function JiraHoursPage() {
  const { role } = useAuthStore()
  const [view, setView] = usePersistedState('jirahours.view', 'periods') // periods | days
  const [employeeId, setEmployeeId] = usePersistedState('jirahours.employee', '')
  const [period, setPeriod] = usePersistedState('jirahours.period', '')
  const [onlyMissingPayroll, setOnlyMissingPayroll] = usePersistedState('jirahours.onlyMissingPayroll', false)
  const [detailTarget, setDetailTarget] = useState(null)

  const { data: employees } = useQuery({
    queryKey: ['employees', true],
    queryFn: () => employeesApi.list(true).then((r) => r.data),
  })

  const { data: rows, isLoading } = useQuery({
    queryKey: ['jira-hours-summary', employeeId, period],
    queryFn: () =>
      jiraSyncApi
        .hoursSummary({
          ...(employeeId ? { employee_id: employeeId } : {}),
          ...(period ? { period: `${period}-01` } : {}),
        })
        .then((r) => r.data),
    enabled: view === 'periods',
  })

  const filteredRows = useMemo(() => {
    if (!rows) return rows
    if (!onlyMissingPayroll) return rows
    return rows.filter((r) => !r.payroll_entry_id)
  }, [rows, onlyMissingPayroll])

  const { sorted, sortKey, sortDir, toggleSort } = useSort(filteredRows)

  const gridPeriod = period || currentMonth()
  const { data: gridRowsRaw, isLoading: gridLoading } = useQuery({
    queryKey: ['jira-hours-grid', gridPeriod, employeeId],
    queryFn: () =>
      jiraSyncApi
        .hoursGrid({ period: `${gridPeriod}-01`, ...(employeeId ? { employee_id: employeeId } : {}) })
        .then((r) => r.data),
    enabled: view === 'days',
  })

  const { data: logRows, isLoading: logLoading } = useQuery({
    queryKey: ['jira-hours-log', gridPeriod, employeeId],
    queryFn: () => jiraSyncApi.hoursLog(employeeId, `${gridPeriod}-01`).then((r) => r.data),
    enabled: view === 'tasks' && !!employeeId,
  })
  const logTotal = useMemo(() => (logRows || []).reduce((sum, r) => sum + r.hours, 0), [logRows])

  const gridData = useMemo(() => {
    if (!gridRowsRaw) return []
    const byEmployee = {}
    for (const r of gridRowsRaw) {
      if (!byEmployee[r.employee_id]) {
        byEmployee[r.employee_id] = { employee_id: r.employee_id, employee_name: r.employee_name, days: {}, total: 0 }
      }
      const day = Number(r.work_date.split('-')[2])
      byEmployee[r.employee_id].days[day] = r.hours
      byEmployee[r.employee_id].total += r.hours
    }
    return Object.values(byEmployee).sort((a, b) => a.employee_name.localeCompare(b.employee_name))
  }, [gridRowsRaw])

  const dayColumns = Array.from({ length: daysInMonth(gridPeriod) }, (_, i) => i + 1)

  return (
    <div className="p-6">
      <div className="flex items-center justify-between mb-5">
        <h1 className="text-xl font-bold text-white">Часы из Jira</h1>
        <div className="flex items-center gap-3">
          <select
            value={employeeId}
            onChange={(e) => setEmployeeId(e.target.value)}
            className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
          >
            <option value="">Все сотрудники</option>
            {employees?.map((emp) => (
              <option key={emp.id} value={emp.id}>
                {emp.full_name}
              </option>
            ))}
          </select>
          <MonthPicker value={period} onChange={setPeriod} allowEmpty />
          {period && view === 'periods' && (
            <button onClick={() => setPeriod('')} className="text-xs text-gray-500 hover:text-gray-300">
              сбросить период
            </button>
          )}
        </div>
      </div>

      <div className="flex items-center justify-between mb-4 flex-wrap gap-3">
        <div className="flex items-center gap-1">
          <button
            onClick={() => setView('periods')}
            className={`px-3 py-1.5 rounded-lg text-sm ${view === 'periods' ? 'bg-blue-600 text-white' : 'text-gray-400 hover:bg-gray-800'}`}
          >
            По периодам
          </button>
          <button
            onClick={() => setView('days')}
            className={`px-3 py-1.5 rounded-lg text-sm ${view === 'days' ? 'bg-blue-600 text-white' : 'text-gray-400 hover:bg-gray-800'}`}
          >
            По дням
          </button>
          <button
            onClick={() => setView('tasks')}
            className={`px-3 py-1.5 rounded-lg text-sm ${view === 'tasks' ? 'bg-blue-600 text-white' : 'text-gray-400 hover:bg-gray-800'}`}
          >
            По задачам
          </button>
        </div>
        <div className="flex items-center gap-4 flex-wrap">
          {view === 'periods' ? (
            <label className="flex items-center gap-2 text-sm text-gray-400">
              <input
                type="checkbox"
                checked={onlyMissingPayroll}
                onChange={(e) => setOnlyMissingPayroll(e.target.checked)}
                className="accent-blue-600"
              />
              Только без начисления
            </label>
          ) : (
            <>
              <button
                onClick={() => downloadEmployeeTimesheet(employeeId, gridPeriod, view === 'tasks' ? 'tasks' : 'timesheet')}
                disabled={!employeeId}
                title={employeeId ? (view === 'tasks' ? 'Дата — задача — часы выбранного сотрудника за месяц' : 'Проекты × дни выбранного сотрудника за месяц') : 'Выберите сотрудника'}
                className="flex items-center gap-1.5 px-3 py-1.5 bg-gray-800 hover:bg-gray-700 text-gray-200 rounded-lg text-sm disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <FileSpreadsheet size={14} />
                {view === 'tasks' ? 'Excel' : 'Табель в Excel'}
              </button>
              {role === 'admin' && <BackfillDailyButton />}
            </>
          )}
          {role === 'admin' && <AutoSyncToggle module="jira_hours" canEdit />}
          {role === 'admin' && <SyncNowButton />}
        </div>
      </div>

      <p className="text-xs text-gray-500 mb-4">
        Все часы, засинканные из Jira, независимо от того, заведена ли у сотрудника ставка и создано ли по ним
        начисление.
      </p>

      {view === 'periods' ? (
        <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-hidden">
          {isLoading ? (
            <div className="p-6 text-sm text-gray-500">Загрузка...</div>
          ) : !rows?.length ? (
            <div className="p-6 text-sm text-gray-500">Нет синканных часов за выбранные фильтры</div>
          ) : !sorted?.length ? (
            <div className="p-6 text-sm text-gray-500">Ничего не найдено по фильтрам</div>
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-800 text-left text-xs text-gray-500 uppercase tracking-wider">
                  <SortableTh label="Сотрудник" sortKey="employee_name" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                  <SortableTh label="Период" sortKey="period" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                  <SortableTh label="Часы" sortKey="total_hours" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} align="right" className="text-right" />
                  <SortableTh label="Начисление" sortKey="payroll_status" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                  <SortableTh label="Синхронизировано" sortKey="last_synced_at" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                  <th className="px-4 py-3"></th>
                </tr>
              </thead>
              <tbody>
                {sorted.map((row) => (
                  <tr key={`${row.employee_id}-${row.period}`} className="border-b border-gray-800/60 last:border-0">
                    <td className="px-4 py-3 text-gray-100">{row.employee_name}</td>
                    <td className="px-4 py-3 text-gray-300">{fmtPeriod(row.period)}</td>
                    <td className="px-4 py-3 text-right text-gray-200 font-medium">{fmtHours(row.total_hours)}</td>
                    <td className="px-4 py-3">
                      {row.payroll_entry_id ? (
                        <span
                          className={`px-2 py-0.5 rounded text-xs ${
                            row.payroll_status === 'confirmed'
                              ? 'bg-green-900/30 text-green-400'
                              : 'bg-gray-800 text-gray-400'
                          }`}
                        >
                          {PAYROLL_STATUS_LABELS[row.payroll_status] || row.payroll_status}
                        </span>
                      ) : (
                        <span className="px-2 py-0.5 rounded text-xs bg-amber-900/30 text-amber-400">
                          Не создано
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-gray-500">{fmtDateTime(row.last_synced_at)}</td>
                    <td className="px-4 py-3">
                      <button
                        onClick={() => setDetailTarget(row)}
                        className="p-1.5 text-gray-500 hover:text-gray-200 hover:bg-gray-800 rounded-lg"
                        title="Детализация по issue"
                      >
                        <ListTree size={14} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ) : view === 'tasks' ? (
        <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-x-auto">
          {!employeeId ? (
            <div className="p-6 text-sm text-gray-500">Выберите сотрудника — покажу его часы по задачам за {fmtPeriod(gridPeriod)}.</div>
          ) : logLoading ? (
            <div className="p-6 text-sm text-gray-500">Загрузка...</div>
          ) : !logRows?.length ? (
            <div className="p-6 text-sm text-gray-500">
              Нет дневных данных за {fmtPeriod(gridPeriod)} — если период уже синкался помесячно, нажмите «Дозаполнить дни» на вкладке «По дням»
            </div>
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-800 text-left text-xs text-gray-500 uppercase tracking-wider">
                  <th className="px-4 py-3 font-medium">Дата</th>
                  <th className="px-4 py-3 font-medium">Задача</th>
                  <th className="px-4 py-3 font-medium">Проект</th>
                  <th className="px-4 py-3 font-medium text-right">Часы</th>
                </tr>
              </thead>
              <tbody>
                {logRows.map((r, i) => (
                  <tr key={`${r.work_date}-${r.issue_key}-${i}`} className="border-b border-gray-800/60">
                    <td className="px-4 py-2 text-gray-300 whitespace-nowrap">{r.work_date.split('-').reverse().join('.')}</td>
                    <td className="px-4 py-2">
                      <a href={`${JIRA_BASE_URL}/browse/${r.issue_key}`} target="_blank" rel="noreferrer" className="flex items-center gap-1 text-blue-400 hover:text-blue-300">
                        {r.issue_key}
                        <ExternalLink size={11} />
                      </a>
                      {r.issue_summary && <div className="text-xs text-gray-400">{r.issue_summary}</div>}
                    </td>
                    <td className="px-4 py-2 text-gray-400">{r.project_key}</td>
                    <td className="px-4 py-2 text-right text-gray-200 whitespace-nowrap">{fmtHours(r.hours)}</td>
                  </tr>
                ))}
                <tr className="bg-gray-800/50 font-semibold">
                  <td className="px-4 py-3 text-gray-100" colSpan={3}>Итого · {logRows.length} записей</td>
                  <td className="px-4 py-3 text-right text-white whitespace-nowrap">{fmtHours(logTotal)}</td>
                </tr>
              </tbody>
            </table>
          )}
        </div>
      ) : (
        <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-x-auto">
          {gridLoading ? (
            <div className="p-6 text-sm text-gray-500">Загрузка...</div>
          ) : !gridData.length ? (
            <div className="p-6 text-sm text-gray-500">
              Нет дневных данных за {fmtPeriod(gridPeriod)} — если период уже синкался помесячно, нажмите
              «Дозаполнить дни»
            </div>
          ) : (
            <table className="text-sm">
              <thead>
                <tr className="border-b border-gray-800 text-left text-xs text-gray-500 uppercase tracking-wider">
                  <th className="px-4 py-3 font-medium whitespace-nowrap">Сотрудник</th>
                  {dayColumns.map((d) => (
                    <th key={d} className="px-2 py-3 text-center font-medium w-10">
                      {d}
                    </th>
                  ))}
                  <th className="px-4 py-3 font-medium text-right whitespace-nowrap">Итого</th>
                </tr>
              </thead>
              <tbody>
                {gridData.map((row) => (
                  <tr key={row.employee_id} className="border-b border-gray-800/60 last:border-0">
                    <td className="px-4 py-3 text-gray-100 whitespace-nowrap">{row.employee_name}</td>
                    {dayColumns.map((d) => (
                      <td key={d} className="px-2 py-3 text-center text-gray-400">
                        {row.days[d] ? fmtHours(row.days[d]) : ''}
                      </td>
                    ))}
                    <td className="px-4 py-3 text-right text-gray-200 font-medium whitespace-nowrap">
                      {fmtHours(row.total)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {detailTarget && (
        <WorklogDetailModal
          employeeId={detailTarget.employee_id}
          period={detailTarget.period}
          employeeName={detailTarget.employee_name}
          onClose={() => setDetailTarget(null)}
        />
      )}
    </div>
  )
}

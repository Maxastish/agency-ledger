import { usePersistedState } from '../../utils/persisted'
import MonthPicker from '../../components/MonthPicker'
import { fmtHours, parseHours } from '../../utils/hours'
import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Pencil, Trash2, CheckCircle2, RotateCcw, ListTree, ExternalLink, FileDown } from 'lucide-react'
import { employeesApi, jiraSyncApi, payrollEntriesApi } from '../../api/client'
import { useSort } from '../../utils/sort'
import SortableTh from '../../components/SortableTh'

const JIRA_BASE_URL = import.meta.env.VITE_JIRA_BASE_URL || 'https://your-org.atlassian.net'
const STATUS_LABELS = { draft: 'Черновик', confirmed: 'Подтверждено' }
const GOAL_STATUS_LABELS = { done: 'Выполнено', not_done: 'Не выполнено' }

function currentMonth() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

function fmt(n) {
  if (n === null || n === undefined) return '—'
  return Number(n).toLocaleString('ru-RU', { maximumFractionDigits: 2 })
}

function GoalStatusSelect({ value, onChange }) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="w-full bg-gray-800 border border-gray-700 rounded-lg px-2 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
    >
      <option value="">Без статуса</option>
      <option value="done">Выполнено</option>
      <option value="not_done">Не выполнено</option>
    </select>
  )
}

function GoalBadge({ status }) {
  if (!status) return null
  return (
    <span
      className={`ml-1.5 px-1.5 py-0.5 rounded text-[10px] ${
        status === 'done' ? 'bg-green-900/30 text-green-400' : 'bg-red-900/30 text-red-400'
      }`}
    >
      {status === 'done' ? '✓' : '✗'}
    </span>
  )
}

function EntryFormModal({ period, entry, employees, existingEmployeeIds, onClose }) {
  const queryClient = useQueryClient()
  const isEdit = !!entry
  const [form, setForm] = useState({
    employee_id: entry?.employee_id || '',
    base_amount: entry?.base_amount ?? '',
    advance_amount: entry?.advance_amount ?? 0,
    bonus_amount: entry?.bonus_amount ?? 0,
    penalty_amount: entry?.penalty_amount ?? 0,
    hours_worked: entry?.hours_worked != null ? fmtHours(entry.hours_worked) : '',
    kpi_text: entry?.kpi_text || '',
    kpi_status: entry?.kpi_status || '',
    bonus_reason: entry?.bonus_reason || '',
    bonus_status: entry?.bonus_status || '',
    penalty_reason: entry?.penalty_reason || '',
    penalty_status: entry?.penalty_status || '',
  })
  const [error, setError] = useState('')

  const availableEmployees = employees?.filter((e) => isEdit || !existingEmployeeIds.has(e.id)) || []

  const mutation = useMutation({
    mutationFn: () => {
      const payload = {
        base_amount: form.base_amount === '' ? null : Number(form.base_amount),
        advance_amount: Number(form.advance_amount) || 0,
        bonus_amount: Number(form.bonus_amount) || 0,
        penalty_amount: Number(form.penalty_amount) || 0,
        hours_worked: parseHours(form.hours_worked) ?? null,
        kpi_text: form.kpi_text || null,
        kpi_status: form.kpi_status || null,
        bonus_reason: form.bonus_reason || null,
        bonus_status: form.bonus_status || null,
        penalty_reason: form.penalty_reason || null,
        penalty_status: form.penalty_status || null,
      }
      if (isEdit) return payrollEntriesApi.update(entry.id, payload)
      return payrollEntriesApi.create({ ...payload, employee_id: form.employee_id, period: `${period}-01` })
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['payroll-entries', period] })
      onClose()
    },
    onError: (e) => setError(e?.response?.data?.detail || 'Ошибка'),
  })

  const handleSubmit = (e) => {
    e.preventDefault()
    setError('')
    if (!isEdit && !form.employee_id) return setError('Выберите сотрудника')
    mutation.mutate()
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <form onSubmit={handleSubmit} className="bg-gray-900 rounded-xl border border-gray-700 p-6 w-[30rem] max-h-[85vh] overflow-y-auto">
        <h2 className="font-bold text-white mb-4">{isEdit ? 'Изменить начисление' : 'Новое начисление'}</h2>
        {error && <p className="mb-3 text-xs text-red-400">{error}</p>}

        <div className="space-y-3">
          {!isEdit && (
            <div>
              <label className="block text-xs text-gray-500 mb-1">Сотрудник</label>
              <select
                value={form.employee_id}
                onChange={(e) => setForm((f) => ({ ...f, employee_id: e.target.value }))}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
              >
                <option value="">Выберите...</option>
                {availableEmployees.map((emp) => (
                  <option key={emp.id} value={emp.id}>
                    {emp.full_name}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-xs text-gray-500 mb-1">База (пусто = авто)</label>
              <input
                type="number"
                step="0.01"
                value={form.base_amount}
                onChange={(e) => setForm((f) => ({ ...f, base_amount: e.target.value }))}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
              />
            </div>
            <div>
              <label className="block text-xs text-gray-500 mb-1">Часы (почасовым), ч:мм</label>
              <input
                type="text"
                inputMode="text"
                placeholder="5:30"
                value={form.hours_worked}
                onChange={(e) => setForm((f) => ({ ...f, hours_worked: e.target.value }))}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2">
            <div>
              <label className="block text-xs text-gray-500 mb-1">Аванс</label>
              <input
                type="number"
                step="0.01"
                value={form.advance_amount}
                onChange={(e) => setForm((f) => ({ ...f, advance_amount: e.target.value }))}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-2 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
              />
            </div>
            <div>
              <label className="block text-xs text-gray-500 mb-1">Премия</label>
              <input
                type="number"
                step="0.01"
                value={form.bonus_amount}
                onChange={(e) => setForm((f) => ({ ...f, bonus_amount: e.target.value }))}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-2 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
              />
            </div>
            <div>
              <label className="block text-xs text-gray-500 mb-1">Депремир.</label>
              <input
                type="number"
                step="0.01"
                value={form.penalty_amount}
                onChange={(e) => setForm((f) => ({ ...f, penalty_amount: e.target.value }))}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-2 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
              />
            </div>
          </div>

          <div className="border-t border-gray-800 pt-3">
            <label className="block text-xs text-gray-500 mb-1">КПИ (цель за период)</label>
            <textarea
              value={form.kpi_text}
              onChange={(e) => setForm((f) => ({ ...f, kpi_text: e.target.value }))}
              rows={2}
              placeholder="Например: сдать модуль X до 25 числа"
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500 mb-2"
            />
            <GoalStatusSelect value={form.kpi_status} onChange={(v) => setForm((f) => ({ ...f, kpi_status: v }))} />
          </div>

          <div className="grid grid-cols-2 gap-3 border-t border-gray-800 pt-3">
            <div>
              <label className="block text-xs text-gray-500 mb-1">Причина премии</label>
              <input
                value={form.bonus_reason}
                onChange={(e) => setForm((f) => ({ ...f, bonus_reason: e.target.value }))}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500 mb-2"
              />
              <GoalStatusSelect value={form.bonus_status} onChange={(v) => setForm((f) => ({ ...f, bonus_status: v }))} />
            </div>
            <div>
              <label className="block text-xs text-gray-500 mb-1">Причина депремирования</label>
              <input
                value={form.penalty_reason}
                onChange={(e) => setForm((f) => ({ ...f, penalty_reason: e.target.value }))}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500 mb-2"
              />
              <GoalStatusSelect value={form.penalty_status} onChange={(v) => setForm((f) => ({ ...f, penalty_status: v }))} />
            </div>
          </div>
        </div>

        <div className="flex gap-2 mt-5">
          <button
            type="submit"
            disabled={mutation.isPending}
            className="flex-1 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-sm"
          >
            {mutation.isPending ? '...' : isEdit ? 'Сохранить' : 'Создать'}
          </button>
          <button type="button" onClick={onClose} className="flex-1 py-2 bg-gray-700 text-gray-300 rounded-lg text-sm">
            Отмена
          </button>
        </div>
      </form>
    </div>
  )
}

function WorklogDetailModal({ employeeId, period, employeeName, onClose }) {
  const { data, isLoading } = useQuery({
    queryKey: ['jira-worklogs', employeeId, period],
    queryFn: () => jiraSyncApi.worklogs(employeeId, `${period}-01`).then((r) => r.data),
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

export default function PayrollPage() {
  const queryClient = useQueryClient()
  const [period, setPeriod] = usePersistedState('payroll.period', currentMonth())
  const [modalEntry, setModalEntry] = useState(undefined) // undefined = closed, null = create, object = edit
  const [worklogTarget, setWorklogTarget] = useState(null)
  const [employeeFilter, setEmployeeFilter] = usePersistedState('payroll.employee', '')
  const [statusFilter, setStatusFilter] = useState('all') // all | draft | confirmed

  const { data: entries, isLoading } = useQuery({
    queryKey: ['payroll-entries', period],
    queryFn: () => payrollEntriesApi.list(`${period}-01`).then((r) => r.data),
  })

  const { data: employees } = useQuery({
    queryKey: ['employees', true],
    queryFn: () => employeesApi.list(true).then((r) => r.data),
  })

  const employeeName = (id) => employees?.find((e) => e.id === id)?.full_name || id

  const filteredEntries = useMemo(() => {
    if (!entries) return entries
    return entries.filter((e) => {
      if (employeeFilter && e.employee_id !== employeeFilter) return false
      if (statusFilter !== 'all' && e.status !== statusFilter) return false
      return true
    })
  }, [entries, employeeFilter, statusFilter])

  const { sorted, sortKey, sortDir, toggleSort } = useSort(filteredEntries, {
    employee_id: (row) => employeeName(row.employee_id),
  })

  const confirmMutation = useMutation({
    mutationFn: (id) => payrollEntriesApi.confirm(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['payroll-entries', period] }),
    onError: (e) => alert(e?.response?.data?.detail || 'Не удалось подтвердить'),
  })
  const unconfirmMutation = useMutation({
    mutationFn: (id) => payrollEntriesApi.unconfirm(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['payroll-entries', period] }),
  })
  const deleteMutation = useMutation({
    mutationFn: (id) => payrollEntriesApi.remove(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['payroll-entries', period] }),
    onError: (e) => alert(e?.response?.data?.detail || 'Не удалось удалить'),
  })

  const existingEmployeeIds = new Set((entries || []).map((e) => e.employee_id))

  const handleExport = async () => {
    const res = await payrollEntriesApi.exportCsv(`${period}-01`)
    const url = window.URL.createObjectURL(new Blob([res.data]))
    const a = document.createElement('a')
    a.href = url
    a.download = `registry_${period}-01.csv`
    a.click()
    window.URL.revokeObjectURL(url)
  }

  return (
    <div className="p-6">
      <div className="flex items-center justify-between mb-5">
        <h1 className="text-xl font-bold text-white">Начисления</h1>
        <div className="flex items-center gap-3">
          <MonthPicker value={period} onChange={setPeriod} />
          <button
            onClick={handleExport}
            disabled={!entries?.length}
            className="flex items-center gap-1.5 px-3 py-2 bg-gray-800 hover:bg-gray-700 disabled:opacity-50 text-gray-200 rounded-lg text-sm"
            title="Реестр на оплату за выбранный период (ФИО/форма занятости/суммы), CSV"
          >
            <FileDown size={14} />
            Скачать реестр
          </button>
          <button
            onClick={() => setModalEntry(null)}
            className="flex items-center gap-1.5 px-3 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm"
          >
            <Plus size={15} />
            Добавить
          </button>
        </div>
      </div>

      <div className="flex items-center gap-3 mb-4 flex-wrap">
        <select
          value={employeeFilter}
          onChange={(e) => setEmployeeFilter(e.target.value)}
          className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
        >
          <option value="">Все сотрудники</option>
          {employees?.map((emp) => (
            <option key={emp.id} value={emp.id}>
              {emp.full_name}
            </option>
          ))}
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
        >
          <option value="all">Все статусы</option>
          <option value="draft">Черновик</option>
          <option value="confirmed">Подтверждено</option>
        </select>
      </div>

      <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-x-auto">
        {isLoading ? (
          <div className="p-6 text-sm text-gray-500">Загрузка...</div>
        ) : !entries?.length ? (
          <div className="p-6 text-sm text-gray-500">Начислений за этот период пока нет</div>
        ) : !sorted?.length ? (
          <div className="p-6 text-sm text-gray-500">Ничего не найдено по фильтрам</div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-gray-800 text-left text-xs text-gray-500 uppercase tracking-wider">
                <SortableTh label="Сотрудник" sortKey="employee_id" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                <SortableTh label="База" sortKey="base_amount" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} align="right" className="text-right" />
                <SortableTh label="Аванс" sortKey="advance_amount" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} align="right" className="text-right" />
                <SortableTh label="Премия" sortKey="bonus_amount" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} align="right" className="text-right" />
                <SortableTh label="Депрем." sortKey="penalty_amount" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} align="right" className="text-right" />
                <SortableTh label="Часы" sortKey="hours_worked" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} align="right" className="text-right" />
                <SortableTh label="Gross" sortKey="gross_amount" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} align="right" className="text-right" />
                <SortableTh label="Net" sortKey="net_amount" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} align="right" className="text-right" />
                <SortableTh label="КПИ" sortKey="kpi_status" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                <SortableTh label="Статус" sortKey="status" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                <th className="px-4 py-3"></th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((entry) => (
                <tr key={entry.id} className="border-b border-gray-800/60 last:border-0">
                  <td className="px-4 py-3 text-gray-100">{employeeName(entry.employee_id)}</td>
                  <td className="px-4 py-3 text-right text-gray-300">{fmt(entry.base_amount)}</td>
                  <td className="px-4 py-3 text-right text-gray-400">{fmt(entry.advance_amount)}</td>
                  <td className="px-4 py-3 text-right text-gray-400">
                    <span title={entry.bonus_reason || ''}>{fmt(entry.bonus_amount)}</span>
                    <GoalBadge status={entry.bonus_status} />
                  </td>
                  <td className="px-4 py-3 text-right text-gray-400">
                    <span title={entry.penalty_reason || ''}>{fmt(entry.penalty_amount)}</span>
                    <GoalBadge status={entry.penalty_status} />
                  </td>
                  <td className="px-4 py-3 text-right text-gray-400">
                    {entry.hours_worked != null ? (
                      <button
                        onClick={() => setWorklogTarget(entry)}
                        className="inline-flex items-center gap-1 text-blue-400 hover:text-blue-300"
                        title="Детализация по issue"
                      >
                        {fmtHours(entry.hours_worked)}
                        <ListTree size={12} />
                      </button>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td className="px-4 py-3 text-right text-gray-200">{fmt(entry.gross_amount)}</td>
                  <td className="px-4 py-3 text-right text-gray-200 font-medium">{fmt(entry.net_amount)}</td>
                  <td className="px-4 py-3">
                    {entry.kpi_text ? (
                      <span
                        title={entry.kpi_text}
                        className={`px-2 py-0.5 rounded text-xs ${
                          entry.kpi_status === 'done'
                            ? 'bg-green-900/30 text-green-400'
                            : entry.kpi_status === 'not_done'
                              ? 'bg-red-900/30 text-red-400'
                              : 'bg-gray-800 text-gray-400'
                        }`}
                      >
                        {GOAL_STATUS_LABELS[entry.kpi_status] || 'Без статуса'}
                      </span>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`px-2 py-0.5 rounded text-xs ${
                        entry.status === 'confirmed' ? 'bg-green-900/30 text-green-400' : 'bg-gray-800 text-gray-400'
                      }`}
                    >
                      {STATUS_LABELS[entry.status] || entry.status}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex gap-1 justify-end">
                      {entry.status === 'draft' ? (
                        <>
                          <button
                            onClick={() => setModalEntry(entry)}
                            className="p-1.5 text-gray-500 hover:text-gray-200 hover:bg-gray-800 rounded-lg"
                            title="Изменить"
                          >
                            <Pencil size={14} />
                          </button>
                          <button
                            onClick={() => confirmMutation.mutate(entry.id)}
                            className="p-1.5 text-gray-500 hover:text-green-400 hover:bg-gray-800 rounded-lg"
                            title="Подтвердить"
                          >
                            <CheckCircle2 size={14} />
                          </button>
                          <button
                            onClick={() => confirm('Удалить начисление?') && deleteMutation.mutate(entry.id)}
                            className="p-1.5 text-gray-500 hover:text-red-400 hover:bg-gray-800 rounded-lg"
                            title="Удалить"
                          >
                            <Trash2 size={14} />
                          </button>
                        </>
                      ) : (
                        <button
                          onClick={() => unconfirmMutation.mutate(entry.id)}
                          className="p-1.5 text-gray-500 hover:text-gray-200 hover:bg-gray-800 rounded-lg"
                          title="Снять подтверждение"
                        >
                          <RotateCcw size={14} />
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {modalEntry !== undefined && (
        <EntryFormModal
          period={period}
          entry={modalEntry}
          employees={employees}
          existingEmployeeIds={existingEmployeeIds}
          onClose={() => setModalEntry(undefined)}
        />
      )}

      {worklogTarget && (
        <WorklogDetailModal
          employeeId={worklogTarget.employee_id}
          period={period}
          employeeName={employeeName(worklogTarget.employee_id)}
          onClose={() => setWorklogTarget(null)}
        />
      )}
    </div>
  )
}

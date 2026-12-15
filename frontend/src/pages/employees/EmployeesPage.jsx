import { usePersistedState } from '../../utils/persisted'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, ChevronRight, Download, Link2, Search } from 'lucide-react'
import { employeesApi, jiraSyncApi } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { useSort } from '../../utils/sort'
import SortableTh from '../../components/SortableTh'
import DepartmentInput, { departmentOptions } from '../../components/DepartmentInput'
import DepartmentSelect from '../../components/DepartmentSelect'
import PeriodFormModal from '../../components/PeriodFormModal'
import JiraLinkModal, { JiraLinkSummary } from './JiraLinkModal'

const EMPLOYMENT_TYPE_LABELS = {
  ip: 'ИП',
  self_employed: 'Самозанятый',
  labor_contract: 'Трудовой договор',
  gph: 'ГПХ',
}

// Ставка в списке: клик открывает форму новой версии прямо отсюда (карточку открывать не нужно)
function RateBadge({ current, onEdit }) {
  const handle = (e) => {
    e.stopPropagation()
    onEdit()
  }
  if (!current) {
    return (
      <button
        type="button"
        onClick={handle}
        title="Назначить ставку"
        className="px-2 py-0.5 rounded text-xs bg-amber-900/30 text-amber-400 hover:bg-amber-900/50"
      >
        Назначить ставку
      </button>
    )
  }
  return (
    <button
      type="button"
      onClick={handle}
      title="Изменить ставку (новая версия)"
      className="text-xs text-gray-300 hover:text-blue-400 text-left"
    >
      {current.rate_amount} {current.rate_currency}
      {current.rate_type === 'hourly' ? '/ч' : '/мес'} · {EMPLOYMENT_TYPE_LABELS[current.employment_type] || current.employment_type}
    </button>
  )
}

function CreateEmployeeModal({ onClose, departments }) {
  const queryClient = useQueryClient()
  const [form, setForm] = useState({ full_name: '', email: '', department: '' })
  const [error, setError] = useState('')

  const mutation = useMutation({
    mutationFn: () => employeesApi.create({ full_name: form.full_name, email: form.email || null, department: form.department || null }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['employees'] })
      onClose()
    },
    onError: (e) => setError(e?.response?.data?.detail || 'Ошибка'),
  })

  const handleSubmit = (e) => {
    e.preventDefault()
    setError('')
    if (!form.full_name.trim()) return setError('Укажите ФИО')
    mutation.mutate()
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <form onSubmit={handleSubmit} className="bg-gray-900 rounded-xl border border-gray-700 p-6 w-96">
        <h2 className="font-bold text-white mb-4">Новый сотрудник</h2>
        {error && <p className="mb-3 text-xs text-red-400">{error}</p>}
        <div className="space-y-3">
          <div>
            <label className="block text-xs text-gray-500 mb-1">ФИО</label>
            <input
              autoFocus
              value={form.full_name}
              onChange={(e) => setForm((f) => ({ ...f, full_name: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
            />
          </div>
          <div>
            <label className="block text-xs text-gray-500 mb-1">Email (для сопоставления с Jira)</label>
            <input
              type="email"
              value={form.email}
              onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
            />
          </div>
          <div>
            <label className="block text-xs text-gray-500 mb-1">Отдел</label>
            <DepartmentInput
              value={form.department}
              onChange={(department) => setForm((f) => ({ ...f, department }))}
              departments={departments}
            />
          </div>
        </div>
        <div className="flex gap-2 mt-5">
          <button
            type="submit"
            disabled={mutation.isPending}
            className="flex-1 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-sm"
          >
            {mutation.isPending ? '...' : 'Создать'}
          </button>
          <button type="button" onClick={onClose} className="flex-1 py-2 bg-gray-700 text-gray-300 rounded-lg text-sm">
            Отмена
          </button>
        </div>
      </form>
    </div>
  )
}

function ImportFromJiraButton() {
  const queryClient = useQueryClient()
  const [result, setResult] = useState(null)

  const mutation = useMutation({
    mutationFn: () => jiraSyncApi.importEmployees(),
    onSuccess: ({ data }) => {
      setResult(data)
      queryClient.invalidateQueries({ queryKey: ['employees'] })
    },
  })

  return (
    <div className="flex items-center gap-2">
      <button
        onClick={() => {
          setResult(null)
          mutation.mutate()
        }}
        disabled={mutation.isPending}
        className="flex items-center gap-1.5 px-3 py-2 bg-gray-800 hover:bg-gray-700 disabled:opacity-50 text-gray-200 rounded-lg text-sm"
        title="Завести сотрудников по email/имени реальных авторов worklog из Jira за последние 90 дней"
      >
        <Download size={14} className={mutation.isPending ? 'animate-pulse' : ''} />
        {mutation.isPending ? 'Импорт...' : 'Импортировать из Jira'}
      </button>
      {result && result.skipped !== true && (
        <span className="text-xs text-gray-500">
          найдено {result.found_authors}, добавлено {result.created}, обновлено ФИО {result.updated}, без изменений{' '}
          {result.unchanged}
        </span>
      )}
      {result?.skipped === true && <span className="text-xs text-red-400">Jira-токен не настроен</span>}
    </div>
  )
}

function AutoLinkButton() {
  const queryClient = useQueryClient()
  const mutation = useMutation({
    mutationFn: () => employeesApi.autoLinkJira().then((r) => r.data),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['employees'] }),
  })
  const result = mutation.data
  return (
    <div className="flex items-center gap-2">
      <button
        onClick={() => mutation.mutate()}
        disabled={mutation.isPending}
        className="flex items-center gap-1.5 px-3 py-2 bg-gray-800 hover:bg-gray-700 disabled:opacity-50 text-gray-200 rounded-lg text-sm"
        title="Подобрать карточки Jira («Сотрудник», Developer) по email и ФИО; ручные привязки не трогаются"
      >
        <Link2 size={14} />
        {mutation.isPending ? 'Привязываю...' : 'Привязать к Jira'}
      </button>
      {result && (
        <span className="text-xs text-gray-500">
          привязано {result.linked} из {result.checked}, без карточек {result.unlinked}
        </span>
      )}
    </div>
  )
}

export default function EmployeesPage() {
  const navigate = useNavigate()
  const { role } = useAuthStore()
  const [showInactive, setShowInactive] = usePersistedState('employees.showInactive', false)
  const [showCreate, setShowCreate] = useState(false)
  const [rateFor, setRateFor] = useState(null) // сотрудник, которому назначаем ставку
  const [jiraFor, setJiraFor] = useState(null) // сотрудник, чью привязку к Jira правим
  const [search, setSearch] = usePersistedState('employees.search', '')
  const [rateFilter, setRateFilter] = usePersistedState('employees.rate', 'all') // all | with | without
  const [departmentFilter, setDepartmentFilter] = usePersistedState('employees.department', 'all') // all | none | <название отдела>

  const { data: employees, isLoading } = useQuery({
    queryKey: ['employees', showInactive],
    queryFn: () => employeesApi.list(showInactive).then((r) => r.data),
  })

  const departments = useMemo(() => departmentOptions(employees), [employees])

  const queryClient = useQueryClient()
  const departmentMutation = useMutation({
    mutationFn: ({ id, department }) => employeesApi.update(id, { department }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['employees'] }),
  })

  const filtered = useMemo(() => {
    if (!employees) return employees
    return employees.filter((emp) => {
      if (departmentFilter === 'none' && emp.department) return false
      if (departmentFilter !== 'all' && departmentFilter !== 'none' && emp.department !== departmentFilter) return false
      if (rateFilter === 'with' && !emp.current_employment) return false
      if (rateFilter === 'without' && emp.current_employment) return false
      if (search.trim()) {
        const q = search.trim().toLowerCase()
        if (!`${emp.full_name} ${emp.email || ''}`.toLowerCase().includes(q)) return false
      }
      return true
    })
  }, [employees, search, rateFilter, departmentFilter])

  const { sorted, sortKey, sortDir, toggleSort } = useSort(filtered, {
    current_employment: (row) => row.current_employment?.rate_amount ?? -1,
    is_active: (row) => (row.is_active ? 1 : 0),
  })

  return (
    <div className="p-6">
      <div className="flex items-center justify-between mb-5">
        <h1 className="text-xl font-bold text-white">Сотрудники</h1>
        <div className="flex items-center gap-2">
          {role === 'admin' && <ImportFromJiraButton />}
          <AutoLinkButton />
          <button
            onClick={() => setShowCreate(true)}
            className="flex items-center gap-1.5 px-3 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm"
          >
            <Plus size={15} />
            Добавить
          </button>
        </div>
      </div>

      <div className="flex items-center gap-3 mb-4 flex-wrap">
        <div className="relative">
          <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-500" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Поиск по ФИО/email"
            className="bg-gray-800 border border-gray-700 rounded-lg pl-8 pr-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500 w-56"
          />
        </div>
        <select
          value={rateFilter}
          onChange={(e) => setRateFilter(e.target.value)}
          className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
        >
          <option value="all">Все по ставке</option>
          <option value="with">Со ставкой</option>
          <option value="without">Без ставки</option>
        </select>
        <select
          value={departmentFilter}
          onChange={(e) => setDepartmentFilter(e.target.value)}
          className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
        >
          <option value="all">Все отделы</option>
          {departments.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
          <option value="none">Без отдела</option>
        </select>
        <label className="flex items-center gap-2 text-sm text-gray-400">
          <input
            type="checkbox"
            checked={showInactive}
            onChange={(e) => setShowInactive(e.target.checked)}
            className="accent-blue-600"
          />
          Показывать деактивированных
        </label>
      </div>

      <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-hidden">
        {isLoading ? (
          <div className="p-6 text-sm text-gray-500">Загрузка...</div>
        ) : !employees?.length ? (
          <div className="p-6 text-sm text-gray-500">Пока нет ни одного сотрудника</div>
        ) : !sorted?.length ? (
          <div className="p-6 text-sm text-gray-500">Ничего не найдено по фильтрам</div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-gray-800 text-left text-xs text-gray-500 uppercase tracking-wider">
                <SortableTh label="ФИО" sortKey="full_name" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                <SortableTh label="Email" sortKey="email" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                <SortableTh label="Отдел" sortKey="department" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                <th className="px-4 py-3 font-medium">Jira</th>
                <SortableTh label="Ставка" sortKey="current_employment" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                <SortableTh label="Статус" sortKey="is_active" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                <th className="px-4 py-3"></th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((emp) => (
                <tr
                  key={emp.id}
                  onClick={() => navigate(`/employees/${emp.id}`)}
                  className="border-b border-gray-800/60 last:border-0 hover:bg-gray-800/50 cursor-pointer transition-colors"
                >
                  <td className="px-4 py-3 text-gray-100">{emp.full_name}</td>
                  <td className="px-4 py-3 text-gray-400">{emp.email || '—'}</td>
                  <td className="px-4 py-2" onClick={(e) => e.stopPropagation()}>
                    <DepartmentSelect
                      value={emp.department ?? ''}
                      departments={departments}
                      onSave={(department) => departmentMutation.mutate({ id: emp.id, department })}
                      disabled={departmentMutation.isPending && departmentMutation.variables?.id === emp.id}
                      error={
                        departmentMutation.isError && departmentMutation.variables?.id === emp.id
                          ? departmentMutation.error?.response?.data?.detail || 'Не удалось сохранить отдел'
                          : null
                      }
                    />
                  </td>
                  <td className="px-4 py-2">
                    <JiraLinkSummary employee={emp} compact onEdit={() => setJiraFor(emp)} />
                  </td>
                  <td className="px-4 py-3">
                    <RateBadge current={emp.current_employment} onEdit={() => setRateFor(emp)} />
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`px-2 py-0.5 rounded text-xs ${
                        emp.is_active ? 'bg-green-900/30 text-green-400' : 'bg-gray-800 text-gray-500'
                      }`}
                    >
                      {emp.is_active ? 'Активен' : 'Деактивирован'}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-right text-gray-600">
                    <ChevronRight size={16} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {showCreate && <CreateEmployeeModal onClose={() => setShowCreate(false)} departments={departments} />}
      {jiraFor && <JiraLinkModal employee={jiraFor} onClose={() => setJiraFor(null)} />}

      {rateFor && (
        <PeriodFormModal
          employeeId={rateFor.id}
          period={null}
          defaults={{
            effective_from: new Date().toISOString().slice(0, 10),
            employment_type: rateFor.current_employment?.employment_type,
            rate_type: rateFor.current_employment?.rate_type,
            rate_amount: rateFor.current_employment?.rate_amount,
            rate_currency: rateFor.current_employment?.rate_currency,
          }}
          onClose={() => setRateFor(null)}
        />
      )}
    </div>
  )
}

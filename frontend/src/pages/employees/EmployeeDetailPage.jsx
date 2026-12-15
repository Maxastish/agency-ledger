import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Plus, Pencil, Trash2, Ban, CheckCircle2 } from 'lucide-react'
import { employeesApi, employmentPeriodsApi } from '../../api/client'
import { departmentOptions } from '../../components/DepartmentInput'
import DepartmentSelect from '../../components/DepartmentSelect'
import AbsencesSection from './AbsencesSection'
import JiraLinkModal, { JiraLinkSummary } from './JiraLinkModal'
import JiraDataBlock from './JiraDataBlock'
import PeriodFormModal, { EMPLOYMENT_TYPE_LABELS, RATE_TYPE_LABELS } from '../../components/PeriodFormModal'

function errorText(error) {
  return error?.response?.data?.detail || 'Не удалось сохранить отдел. Попробуйте ещё раз.'
}

export default function EmployeeDetailPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [modalPeriod, setModalPeriod] = useState(undefined) // undefined = closed, null = create, object = edit
  const [jiraLinkOpen, setJiraLinkOpen] = useState(false)
  const [rateDefaults, setRateDefaults] = useState(null) // значения формы ставки, подставленные из Jira

  const { data: employee } = useQuery({
    queryKey: ['employee', id],
    queryFn: () => employeesApi.get(id).then((r) => r.data),
  })

  // список — для подсказок уже заведённых отделов (тот же ключ, что у страницы списка)
  const { data: allEmployees } = useQuery({
    queryKey: ['employees', false],
    queryFn: () => employeesApi.list(false).then((r) => r.data),
  })
  const departments = departmentOptions(allEmployees)

  const departmentMutation = useMutation({
    mutationFn: (department) => employeesApi.update(id, { department: department || null }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['employee', id] })
      queryClient.invalidateQueries({ queryKey: ['employees'] })
    },
  })

  const { data: periods, isLoading } = useQuery({
    queryKey: ['employment-periods', id],
    queryFn: () => employmentPeriodsApi.listByEmployee(id).then((r) => r.data),
  })

  const deleteMutation = useMutation({
    mutationFn: (periodId) => employmentPeriodsApi.remove(periodId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['employment-periods', id] }),
  })

  const toggleActiveMutation = useMutation({
    mutationFn: () => (employee.is_active ? employeesApi.deactivate(id) : employeesApi.activate(id)),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['employee', id] }),
  })

  const sorted = [...(periods || [])].reverse() // от последней версии к первой

  return (
    <div className="p-6">
      <button
        onClick={() => navigate('/employees')}
        className="flex items-center gap-1 text-sm text-gray-500 hover:text-gray-300 mb-4"
      >
        <ArrowLeft size={14} />К сотрудникам
      </button>

      {employee && (
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-xl font-bold text-white flex items-center gap-2">
              {employee.full_name}
              <span
                className={`px-2 py-0.5 rounded text-xs font-normal ${
                  employee.is_active ? 'bg-green-900/30 text-green-400' : 'bg-gray-800 text-gray-500'
                }`}
              >
                {employee.is_active ? 'Активен' : 'Деактивирован'}
              </span>
            </h1>
            <p className="text-sm text-gray-500">{employee.email || 'Email не указан'}</p>
            <div className="flex items-center gap-2 mt-2">
              <span className="text-xs text-gray-500">Отдел</span>
              <DepartmentSelect
                value={employee.department ?? ''}
                departments={departments}
                onSave={(department) => departmentMutation.mutate(department)}
                disabled={departmentMutation.isPending}
                error={departmentMutation.isError ? errorText(departmentMutation.error) : null}
                className="w-56"
              />
            </div>
          </div>
          <button
            onClick={() => {
              if (
                employee.is_active &&
                !window.confirm(`Деактивировать сотрудника «${employee.full_name}»? Он пропадёт из списков, история сохранится.`)
              ) {
                return
              }
              toggleActiveMutation.mutate()
            }}
            disabled={toggleActiveMutation.isPending}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm transition-colors border ${
              employee.is_active
                ? 'border-gray-700 text-gray-300 hover:border-red-700 hover:text-red-400 hover:bg-red-900/20'
                : 'border-green-700/60 text-green-400 hover:bg-green-900/20'
            }`}
          >
            {employee.is_active ? <Ban size={14} /> : <CheckCircle2 size={14} />}
            {employee.is_active ? 'Деактивировать' : 'Активировать'}
          </button>
        </div>
      )}

      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider">История ставки и занятости</h2>
        <button
          onClick={() => setModalPeriod(null)}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm"
        >
          <Plus size={14} />
          Новая версия
        </button>
      </div>

      {isLoading ? (
        <p className="text-sm text-gray-500">Загрузка...</p>
      ) : !sorted.length ? (
        <p className="text-sm text-gray-500">Периодов пока нет</p>
      ) : (
        <div className="space-y-3">
          {sorted.map((p) => (
            <div key={p.id} className="bg-gray-900 rounded-xl border border-gray-800 p-4 flex items-start justify-between">
              <div>
                <div className="text-sm text-gray-200 font-medium">
                  {p.effective_from} — {p.effective_to || 'по настоящее время'}
                </div>
                <div className="text-sm text-gray-400 mt-1">
                  {EMPLOYMENT_TYPE_LABELS[p.employment_type] || p.employment_type} ·{' '}
                  {RATE_TYPE_LABELS[p.rate_type] || p.rate_type} · {p.rate_amount} {p.rate_currency}
                  {p.rate_type === 'hourly' ? '/ч' : '/мес'}
                </div>
              </div>
              <div className="flex gap-1">
                <button
                  onClick={() => setModalPeriod(p)}
                  className="p-1.5 text-gray-500 hover:text-gray-200 hover:bg-gray-800 rounded-lg"
                  title="Изменить"
                >
                  <Pencil size={14} />
                </button>
                <button
                  onClick={() => confirm('Удалить этот период?') && deleteMutation.mutate(p.id)}
                  className="p-1.5 text-gray-500 hover:text-red-400 hover:bg-gray-800 rounded-lg"
                  title="Удалить"
                >
                  <Trash2 size={14} />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {employee && (
        <section className="mt-10">
          <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-3">Данные из Jira</h2>
          <JiraDataBlock
            employee={employee}
            onFillRate={(defaults) => {
              setRateDefaults(defaults)
              setModalPeriod(null)
            }}
          />
          <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wider mt-5 mb-2">Связь с Jira</h3>
          <JiraLinkSummary employee={employee} onEdit={() => setJiraLinkOpen(true)} />
          <p className="text-xs text-gray-600 mt-2">
            Карточки «Сотрудник» (должность, отдел, договор) и Developer (ставка закупки) подбираются по email и ФИО после
            синхронизации «Ставок»; здесь выбор можно исправить — ручной выбор автоматикой не перезаписывается.
          </p>
        </section>
      )}

      <AbsencesSection employeeId={id} />

      {jiraLinkOpen && employee && <JiraLinkModal employee={employee} onClose={() => setJiraLinkOpen(false)} />}

      {modalPeriod !== undefined && (
        <PeriodFormModal
          employeeId={id}
          period={modalPeriod}
          defaults={modalPeriod === null ? rateDefaults : null}
          onClose={() => {
            setModalPeriod(undefined)
            setRateDefaults(null)
          }}
        />
      )}
    </div>
  )
}

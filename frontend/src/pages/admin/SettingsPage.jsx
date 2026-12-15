import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Pencil, Trash2 } from 'lucide-react'
import { jiraSyncApi, taxRulesApi } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { fmtDateTime } from '../../utils/dates'

const EMPLOYMENT_TYPE_LABELS = {
  ip: 'ИП',
  self_employed: 'Самозанятый',
  labor_contract: 'Трудовой договор',
  gph: 'ГПХ',
}

function TaxRuleFormModal({ rule, existingTypes, onClose }) {
  const queryClient = useQueryClient()
  const isEdit = !!rule
  const [form, setForm] = useState({
    employment_type: rule?.employment_type || Object.keys(EMPLOYMENT_TYPE_LABELS).find((t) => !existingTypes.has(t)) || 'ip',
    tax_rate_pct: rule?.tax_rate_pct ?? '',
    description: rule?.description || '',
  })
  const [error, setError] = useState('')

  const mutation = useMutation({
    mutationFn: () => {
      const payload = { tax_rate_pct: Number(form.tax_rate_pct), description: form.description || null }
      if (isEdit) return taxRulesApi.update(rule.id, payload)
      return taxRulesApi.create({ ...payload, employment_type: form.employment_type })
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tax-rules'] })
      onClose()
    },
    onError: (e) => setError(e?.response?.data?.detail || 'Ошибка'),
  })

  const handleSubmit = (e) => {
    e.preventDefault()
    setError('')
    if (form.tax_rate_pct === '') return setError('Укажите ставку')
    mutation.mutate()
  }

  const availableTypes = Object.keys(EMPLOYMENT_TYPE_LABELS).filter((t) => isEdit || !existingTypes.has(t))

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <form onSubmit={handleSubmit} className="bg-gray-900 rounded-xl border border-gray-700 p-6 w-96">
        <h2 className="font-bold text-white mb-4">{isEdit ? 'Изменить ставку' : 'Новая налоговая ставка'}</h2>
        {error && <p className="mb-3 text-xs text-red-400">{error}</p>}

        <div className="space-y-3">
          <div>
            <label className="block text-xs text-gray-500 mb-1">Форма занятости</label>
            <select
              disabled={isEdit}
              value={form.employment_type}
              onChange={(e) => setForm((f) => ({ ...f, employment_type: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500 disabled:opacity-50"
            >
              {availableTypes.map((t) => (
                <option key={t} value={t}>
                  {EMPLOYMENT_TYPE_LABELS[t]}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs text-gray-500 mb-1">Ставка налога, %</label>
            <input
              type="number"
              step="0.01"
              value={form.tax_rate_pct}
              onChange={(e) => setForm((f) => ({ ...f, tax_rate_pct: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
            />
          </div>
          <div>
            <label className="block text-xs text-gray-500 mb-1">Комментарий</label>
            <input
              value={form.description}
              onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))}
              placeholder="например, УСН 6%"
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
            />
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

function TaxRulesSection() {
  const queryClient = useQueryClient()
  const { role } = useAuthStore()
  const canEdit = role === 'admin'
  const [modalRule, setModalRule] = useState(undefined)

  const { data: rules, isLoading } = useQuery({
    queryKey: ['tax-rules'],
    queryFn: () => taxRulesApi.list().then((r) => r.data),
  })

  const deleteMutation = useMutation({
    mutationFn: (id) => taxRulesApi.remove(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['tax-rules'] }),
  })

  const existingTypes = new Set((rules || []).map((r) => r.employment_type))
  const canAddMore = canEdit && existingTypes.size < Object.keys(EMPLOYMENT_TYPE_LABELS).length

  return (
    <section className="mb-8">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider">Налоговые ставки</h2>
        {canAddMore && (
          <button
            onClick={() => setModalRule(null)}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm"
          >
            <Plus size={14} />
            Добавить
          </button>
        )}
      </div>

      <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-hidden">
        {isLoading ? (
          <div className="p-6 text-sm text-gray-500">Загрузка...</div>
        ) : !rules?.length ? (
          <div className="p-6 text-sm text-gray-500">Ставки ещё не заданы — начисления не будут считать net, пока не задана хотя бы одна</div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-gray-800 text-left text-xs text-gray-500 uppercase tracking-wider">
                <th className="px-4 py-3 font-medium">Форма занятости</th>
                <th className="px-4 py-3 font-medium">Ставка</th>
                <th className="px-4 py-3 font-medium">Комментарий</th>
                {canEdit && <th className="px-4 py-3"></th>}
              </tr>
            </thead>
            <tbody>
              {rules.map((rule) => (
                <tr key={rule.id} className="border-b border-gray-800/60 last:border-0">
                  <td className="px-4 py-3 text-gray-100">{EMPLOYMENT_TYPE_LABELS[rule.employment_type] || rule.employment_type}</td>
                  <td className="px-4 py-3 text-gray-300">{rule.tax_rate_pct}%</td>
                  <td className="px-4 py-3 text-gray-500">{rule.description || '—'}</td>
                  {canEdit && (
                    <td className="px-4 py-3">
                      <div className="flex gap-1 justify-end">
                        <button
                          onClick={() => setModalRule(rule)}
                          className="p-1.5 text-gray-500 hover:text-gray-200 hover:bg-gray-800 rounded-lg"
                          title="Изменить"
                        >
                          <Pencil size={14} />
                        </button>
                        <button
                          onClick={() => confirm('Удалить эту ставку?') && deleteMutation.mutate(rule.id)}
                          className="p-1.5 text-gray-500 hover:text-red-400 hover:bg-gray-800 rounded-lg"
                          title="Удалить"
                        >
                          <Trash2 size={14} />
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {canEdit && modalRule !== undefined && (
        <TaxRuleFormModal rule={modalRule} existingTypes={existingTypes} onClose={() => setModalRule(undefined)} />
      )}
    </section>
  )
}

function JiraSyncSection() {
  const { data: status, isLoading } = useQuery({
    queryKey: ['jira-sync-status'],
    queryFn: () => jiraSyncApi.status().then((r) => r.data),
  })

  return (
    <section>
      <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-3">Синхронизация с Jira</h2>
      <div className="bg-gray-900 rounded-xl border border-gray-800 p-4">
        {isLoading ? (
          <p className="text-sm text-gray-500">Загрузка...</p>
        ) : (
          <div className="flex items-center justify-between">
            <div className="text-sm">
              <div className="text-gray-300">
                Токен: {status?.configured ? <span className="text-green-400">настроен</span> : <span className="text-red-400">не настроен</span>}
              </div>
              <div className="text-gray-500 mt-1">
                Последний запуск:{' '}
                {status?.last_run ? fmtDateTime(status.last_run.finished_at) : 'ещё не запускалась'}
              </div>
              <div className="text-gray-500 mt-1">
                Часы в Jira последний раз менялись:{' '}
                {status?.last_synced_at ? fmtDateTime(status.last_synced_at) : '—'}
              </div>
              {status?.last_error && (
                <div className="text-red-400 mt-1">
                  Последняя ошибка ({fmtDateTime(status.last_error.at)}): {status.last_error.message}
                </div>
              )}
              {status?.last_run && (
                <div className="text-gray-500 mt-1">
                  Итог прогона ({fmtDateTime(status.last_run.finished_at)}): часы — {status.last_run.success}{' '}
                  обновлено{status.last_run.errors > 0 && <span className="text-red-400">, {status.last_run.errors} ошибок</span>}
                  ; начисления — создано {status.last_run.payroll_created}, обновлено {status.last_run.payroll_updated},
                  пропущено {status.last_run.payroll_skipped}
                </div>
              )}
            </div>
            <p className="text-xs text-gray-500 max-w-xs text-right">
              Запустить синхронизацию вручную и включить ночную автосинхронизацию можно на странице «Часы из Jira».
            </p>
          </div>
        )}
      </div>
    </section>
  )
}

export default function SettingsPage() {
  const { role } = useAuthStore()

  return (
    <div className="p-6">
      <h1 className="text-xl font-bold text-white mb-6">Настройки</h1>
      <TaxRulesSection />
      {role === 'admin' && <JiraSyncSection />}
    </div>
  )
}

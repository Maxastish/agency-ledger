import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { employmentPeriodsApi } from '../api/client'

export const EMPLOYMENT_TYPE_LABELS = {
  ip: 'ИП',
  self_employed: 'Самозанятый',
  labor_contract: 'Трудовой договор',
  gph: 'ГПХ',
}

export const RATE_TYPE_LABELS = {
  hourly: 'Почасовая',
  monthly: 'Оклад',
}

// Версия ставки/формы занятости: создание (period = null) или правка. `defaults` —
// подстановка для новой версии (например, текущая ставка сотрудника из списка).
export default function PeriodFormModal({ employeeId, period, onClose, defaults = null }) {
  const queryClient = useQueryClient()
  const isEdit = !!period
  const [form, setForm] = useState({
    effective_from: period?.effective_from || defaults?.effective_from || '',
    effective_to: period?.effective_to || '',
    employment_type: period?.employment_type || defaults?.employment_type || 'labor_contract',
    rate_type: period?.rate_type || defaults?.rate_type || 'monthly',
    rate_amount: period?.rate_amount ?? defaults?.rate_amount ?? '',
    rate_currency: period?.rate_currency || defaults?.rate_currency || 'RUB',
  })
  const [error, setError] = useState('')

  const mutation = useMutation({
    mutationFn: () => {
      const payload = {
        ...form,
        rate_amount: Number(form.rate_amount),
        effective_to: form.effective_to || null,
      }
      if (isEdit) {
        delete payload.employee_id
        return employmentPeriodsApi.update(period.id, payload)
      }
      return employmentPeriodsApi.create({ ...payload, employee_id: employeeId })
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['employment-periods', employeeId] })
      queryClient.invalidateQueries({ queryKey: ['employees'] })
      queryClient.invalidateQueries({ queryKey: ['employee', String(employeeId)] })
      onClose()
    },
    onError: (e) => setError(e?.response?.data?.detail || 'Ошибка'),
  })

  const handleSubmit = (e) => {
    e.preventDefault()
    setError('')
    if (!form.effective_from) return setError('Укажите дату начала')
    if (!form.rate_amount) return setError('Укажите сумму ставки')
    mutation.mutate()
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <form onSubmit={handleSubmit} className="bg-gray-900 rounded-xl border border-gray-700 p-6 w-96">
        <h2 className="font-bold text-white mb-4">{isEdit ? 'Изменить период' : 'Новая версия ставки'}</h2>
        {error && <p className="mb-3 text-xs text-red-400">{error}</p>}

        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-xs text-gray-500 mb-1">Действует с</label>
              <input
                type="date"
                value={form.effective_from}
                onChange={(e) => setForm((f) => ({ ...f, effective_from: e.target.value }))}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-2 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
              />
            </div>
            <div>
              <label className="block text-xs text-gray-500 mb-1">По (необязательно)</label>
              <input
                type="date"
                value={form.effective_to}
                onChange={(e) => setForm((f) => ({ ...f, effective_to: e.target.value }))}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-2 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs text-gray-500 mb-1">Форма занятости</label>
            <select
              value={form.employment_type}
              onChange={(e) => setForm((f) => ({ ...f, employment_type: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
            >
              {Object.entries(EMPLOYMENT_TYPE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs text-gray-500 mb-1">Тип ставки</label>
            <select
              value={form.rate_type}
              onChange={(e) => setForm((f) => ({ ...f, rate_type: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
            >
              {Object.entries(RATE_TYPE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-xs text-gray-500 mb-1">
                Ставка {form.rate_type === 'hourly' ? '(в час)' : '(в месяц)'}
              </label>
              <input
                type="number"
                step="0.01"
                value={form.rate_amount}
                onChange={(e) => setForm((f) => ({ ...f, rate_amount: e.target.value }))}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
              />
            </div>
            <div>
              <label className="block text-xs text-gray-500 mb-1">Валюта</label>
              <input
                value={form.rate_currency}
                onChange={(e) => setForm((f) => ({ ...f, rate_currency: e.target.value.toUpperCase() }))}
                maxLength={8}
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
              />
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


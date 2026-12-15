import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Trash2 } from 'lucide-react'
import { absencesApi } from '../../api/client'

export const ABSENCE_KINDS = {
  vacation: 'Отпуск',
  day_off: 'Отгул',
  sick: 'Больничный',
}

const fmtDate = (v) => new Date(v).toLocaleDateString('ru-RU')

// Отсутствия сотрудника: ручной учёт (в Jira даты отсутствий не структурированы, #25).
export default function AbsencesSection({ employeeId }) {
  const queryClient = useQueryClient()
  const [form, setForm] = useState(null) // null = форма закрыта

  const { data: absences, isLoading } = useQuery({
    queryKey: ['absences', employeeId],
    queryFn: () => absencesApi.listByEmployee(employeeId).then((r) => r.data),
  })

  const refresh = () => queryClient.invalidateQueries({ queryKey: ['absences', employeeId] })
  const createMutation = useMutation({
    mutationFn: (body) => absencesApi.create({ employee_id: employeeId, ...body }),
    onSuccess: () => {
      setForm(null)
      refresh()
    },
  })
  const deleteMutation = useMutation({ mutationFn: (id) => absencesApi.remove(id), onSuccess: refresh })

  const valid = form && form.date_from && form.date_to && form.date_to >= form.date_from
  const error = createMutation.isError
    ? createMutation.error?.response?.data?.detail?.[0]?.msg || createMutation.error?.response?.data?.detail || 'Не удалось сохранить'
    : null

  return (
    <section className="mt-10">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider">Отсутствия</h2>
        {!form && (
          <button
            onClick={() => setForm({ kind: 'vacation', date_from: '', date_to: '', comment: '' })}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-gray-800 hover:bg-gray-700 text-gray-200 rounded-lg text-sm"
          >
            <Plus size={14} />
            Добавить
          </button>
        )}
      </div>

      {form && (
        <div className="bg-gray-900 rounded-xl border border-gray-800 p-4 mb-3 flex flex-wrap items-end gap-3">
          <label className="text-xs text-gray-500">
            Тип
            <select
              value={form.kind}
              onChange={(e) => setForm({ ...form, kind: e.target.value })}
              className="block mt-1 bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100"
            >
              {Object.entries(ABSENCE_KINDS).map(([k, label]) => (
                <option key={k} value={k}>{label}</option>
              ))}
            </select>
          </label>
          <label className="text-xs text-gray-500">
            С
            <input
              type="date"
              value={form.date_from}
              onChange={(e) => setForm({ ...form, date_from: e.target.value, date_to: form.date_to || e.target.value })}
              className="block mt-1 bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100"
            />
          </label>
          <label className="text-xs text-gray-500">
            По (включительно)
            <input
              type="date"
              value={form.date_to}
              min={form.date_from || undefined}
              onChange={(e) => setForm({ ...form, date_to: e.target.value })}
              className="block mt-1 bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100"
            />
          </label>
          <label className="text-xs text-gray-500 flex-1 min-w-40">
            Комментарий
            <input
              value={form.comment}
              onChange={(e) => setForm({ ...form, comment: e.target.value })}
              className="block mt-1 w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100"
            />
          </label>
          <div className="flex gap-2">
            <button
              onClick={() => createMutation.mutate({ ...form, comment: form.comment.trim() || null })}
              disabled={!valid || createMutation.isPending}
              className="px-3 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-sm"
            >
              Сохранить
            </button>
            <button onClick={() => setForm(null)} className="px-3 py-2 bg-gray-800 hover:bg-gray-700 text-gray-300 rounded-lg text-sm">
              Отмена
            </button>
          </div>
          {error && <p className="w-full text-xs text-red-400">{String(error)}</p>}
        </div>
      )}

      {isLoading ? (
        <p className="text-sm text-gray-500">Загрузка...</p>
      ) : !absences?.length ? (
        <p className="text-sm text-gray-500">Отсутствий не записано</p>
      ) : (
        <div className="space-y-2">
          {absences.map((a) => (
            <div key={a.id} className="bg-gray-900 rounded-xl border border-gray-800 px-4 py-3 flex items-center justify-between">
              <div className="text-sm">
                <span className="text-gray-100">{ABSENCE_KINDS[a.kind] || a.kind}</span>
                <span className="text-gray-400">
                  {' '}· {fmtDate(a.date_from)}{a.date_to !== a.date_from ? ` – ${fmtDate(a.date_to)}` : ''} ({a.days} дн.)
                </span>
                {a.comment && <span className="text-gray-500"> · {a.comment}</span>}
              </div>
              <button
                onClick={() => window.confirm('Удалить запись об отсутствии?') && deleteMutation.mutate(a.id)}
                className="p-1.5 text-gray-500 hover:text-red-400 hover:bg-gray-800 rounded-lg"
                title="Удалить"
              >
                <Trash2 size={14} />
              </button>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}

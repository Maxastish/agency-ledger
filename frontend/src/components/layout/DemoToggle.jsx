import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { FlaskConical } from 'lucide-react'
import { demoApi } from '../../api/client'
import { writeStored } from '../../utils/persisted'

// Страницы, где есть демо-данные, открываем на демо-месяце (по умолчанию они показывают текущий).
const DEMO_PERIOD_KEYS = ['statements.period', 'payroll.period']

// Переключатель демо-режима (#71): наполняет пустые разделы условными данными. Включает только админ, статус видят все.
export default function DemoToggle({ isAdmin }) {
  const [error, setError] = useState(null)
  const { data: demo, refetch } = useQuery({
    queryKey: ['demo'],
    queryFn: () => demoApi.status().then((r) => r.data),
    staleTime: 60_000,
  })
  const toggle = useMutation({
    mutationFn: () => (demo?.exists ? demoApi.disable() : demoApi.enable()).then((r) => r.data),
    onSuccess: (data) => {
      setError(null)
      if (data.exists) DEMO_PERIOD_KEYS.forEach((k) => writeStored(k, data.period.slice(0, 7)))
      window.location.reload() // страницы держат месяц и данные в памяти — проще всего перечитать всё
    },
    onError: (e) => {
      setError(e?.response?.data?.detail || 'Не удалось переключить демо')
      refetch()
    },
  })
  if (!demo) return null
  const on = demo.exists
  if (!isAdmin && !on) return null
  const hint = on
    ? 'Включены условные данные (сотрудники «… (демо)», три последних месяца) — не вводите при них настоящие. Нажмите, чтобы убрать.'
    : 'Заполнить пустые разделы условными данными, чтобы посмотреть, как всё работает. Настоящие данные не затрагиваются.'
  return (
    <div className="px-2 pb-1">
      <button
        type="button"
        onClick={() => isAdmin && !toggle.isPending && toggle.mutate()}
        disabled={toggle.isPending}
        title={hint}
        className={`flex items-center gap-2 w-full px-3 py-1.5 rounded-lg text-sm transition-colors ${
          on ? 'bg-amber-900/30 text-amber-300' : 'text-gray-400 hover:text-gray-100 hover:bg-gray-800'
        } ${isAdmin ? '' : 'cursor-default'}`}
      >
        <FlaskConical size={14} />
        <span className="flex-1 text-left">Демо-данные</span>
        <span
          className={`relative inline-block w-8 h-4 rounded-full transition-colors ${on ? 'bg-amber-500' : 'bg-gray-700'}`}
          aria-checked={on}
          role="switch"
        >
          <span className={`absolute top-0.5 w-3 h-3 rounded-full bg-white transition-all ${on ? 'left-4' : 'left-0.5'}`} />
        </span>
      </button>
      {toggle.isPending && <div className="px-3 text-xs text-gray-500">{on ? 'Убираю…' : 'Создаю…'}</div>}
      {error && <div className="px-3 pt-1 text-xs text-amber-400">{error}</div>}
    </div>
  )
}

import { useState } from 'react'
import { Check, X } from 'lucide-react'

const CUSTOM = '__custom__'

// Выбор отдела с мгновенным сохранением: список существующих + «Другой отдел…»
// для нового названия. onSave получает строку или null (снять отдел).
export default function DepartmentSelect({ value, departments, onSave, disabled, error, className = 'w-48' }) {
  const [custom, setCustom] = useState(false)
  const [draft, setDraft] = useState('')

  const options = [...(departments ?? [])]
  if (value && !options.includes(value)) options.push(value)

  const submitCustom = () => {
    const name = draft.trim()
    setCustom(false)
    setDraft('')
    if (name && name !== (value ?? '')) onSave(name)
  }

  const base =
    'bg-gray-800 border border-gray-700 rounded-lg px-2 py-1.5 text-sm text-gray-100 focus:outline-none focus:border-blue-500 disabled:opacity-50'

  return (
    <div className="inline-flex flex-col gap-1">
      {custom ? (
        <div className="flex items-center gap-1">
          <input
            autoFocus
            value={draft}
            placeholder="Название отдела"
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') submitCustom()
              if (e.key === 'Escape') setCustom(false)
            }}
            className={`${className} ${base}`}
          />
          <button type="button" onClick={submitCustom} title="Сохранить" className="p-1.5 rounded bg-blue-600 hover:bg-blue-700 text-white">
            <Check size={14} />
          </button>
          <button type="button" onClick={() => setCustom(false)} title="Отмена" className="p-1.5 rounded bg-gray-700 hover:bg-gray-600 text-gray-300">
            <X size={14} />
          </button>
        </div>
      ) : (
        <select
          value={value ?? ''}
          disabled={disabled}
          onChange={(e) => {
            if (e.target.value === CUSTOM) setCustom(true)
            else onSave(e.target.value || null)
          }}
          className={`${className} ${base}`}
        >
          <option value="">Не указан</option>
          {options.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
          <option value={CUSTOM}>Другой отдел…</option>
        </select>
      )}
      {error && <span className="text-xs text-red-400">{error}</span>}
    </div>
  )
}

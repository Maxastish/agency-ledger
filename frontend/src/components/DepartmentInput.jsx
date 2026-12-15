import { useId, useState } from 'react'
import { DEPARTMENTS } from '../utils/departments'

// Отделы для подсказок и фильтра: стандартные (как в P&L) + любые другие, уже
// вписанные сотрудникам. Новый отдел появляется, как только его вписали первому.
export function departmentOptions(employees) {
  const standard = DEPARTMENTS.map((d) => d.name)
  const extra = new Set()
  for (const e of employees ?? []) if (e.department && !standard.includes(e.department)) extra.add(e.department)
  return [...standard, ...[...extra].sort((a, b) => a.localeCompare(b, 'ru'))]
}

// Выбор отдела из уже существующих или ввод нового. Два режима:
//  - onChange — управляемое поле (форма создания);
//  - onCommit — сохранение по уходу фокуса/Enter (карточка сотрудника).
export default function DepartmentInput({ value, onChange, onCommit, departments, disabled, className = 'w-full' }) {
  const listId = useId()
  const [draft, setDraft] = useState(value ?? '')
  const current = onChange ? value : draft

  return (
    <>
      <input
        list={listId}
        value={current}
        disabled={disabled}
        placeholder="Не указан"
        onChange={(e) => (onChange ? onChange(e.target.value) : setDraft(e.target.value))}
        onBlur={() => onCommit?.(draft.trim())}
        onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
        className={`${className} bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500 disabled:opacity-50`}
      />
      <datalist id={listId}>
        {departments?.map((d) => (
          <option key={d} value={d} />
        ))}
      </datalist>
    </>
  )
}

import { useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { MONTH_SHORT, currentMonth, monthLabel, monthValue, shiftMonth, yearOf } from '../utils/months'

// Выбор месяца: «‹ Январь 2026 ›» — стрелки листают месяцы, клик по названию открывает сетку месяцев с годом.
// value — 'YYYY-MM' (или '' при allowEmpty).
export default function MonthPicker({ value, onChange, allowEmpty = false, emptyLabel = 'Все месяцы', className = '' }) {
  const [open, setOpen] = useState(false)
  const [year, setYear] = useState(() => yearOf(value))
  const ref = useRef(null)
  const today = currentMonth()

  useEffect(() => {
    if (!open) return undefined
    const onDown = (e) => ref.current && !ref.current.contains(e.target) && setOpen(false)
    const onKey = (e) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const toggle = () => {
    if (!open) setYear(yearOf(value))
    setOpen(!open)
  }
  const pick = (v) => {
    onChange(v)
    setOpen(false)
  }
  const arrow = 'p-2 text-gray-400 hover:text-white hover:bg-gray-700 rounded-lg'

  return (
    <div ref={ref} className={`relative inline-block ${className}`}>
      <div className="inline-flex items-center gap-0.5 bg-gray-800 border border-gray-700 rounded-lg p-0.5">
        <button type="button" className={arrow} title="Предыдущий месяц" onClick={() => onChange(shiftMonth(value, -1))}>
          <ChevronLeft size={16} />
        </button>
        <button
          type="button"
          onClick={toggle}
          className="min-w-[8.5rem] px-2 py-1.5 text-sm text-gray-100 hover:bg-gray-700 rounded-lg"
          title="Выбрать месяц"
        >
          {monthLabel(value) || emptyLabel}
        </button>
        <button type="button" className={arrow} title="Следующий месяц" onClick={() => onChange(shiftMonth(value, 1))}>
          <ChevronRight size={16} />
        </button>
      </div>

      {open && (
        <div className="absolute right-0 z-30 mt-1.5 p-3 bg-gray-900 border border-gray-700 rounded-xl shadow-xl w-64">
          <div className="flex items-center justify-between mb-2">
            <button type="button" className={arrow} onClick={() => setYear(year - 1)} title="Предыдущий год">
              <ChevronLeft size={16} />
            </button>
            <span className="text-sm font-medium text-gray-100">{year}</span>
            <button type="button" className={arrow} onClick={() => setYear(year + 1)} title="Следующий год">
              <ChevronRight size={16} />
            </button>
          </div>
          <div className="grid grid-cols-4 gap-1.5">
            {MONTH_SHORT.map((name, i) => {
              const v = monthValue(year, i)
              const selected = v === value
              const cls = selected
                ? 'bg-blue-600 text-white'
                : v > today
                  ? 'bg-transparent text-gray-600 hover:bg-gray-800'
                  : 'bg-gray-800 text-gray-200 hover:bg-gray-700'
              return (
                <button
                  key={v}
                  type="button"
                  onClick={() => pick(v)}
                  className={`py-2 text-sm rounded-lg ${cls} ${v === today && !selected ? 'ring-1 ring-blue-500' : ''}`}
                >
                  {name}
                </button>
              )
            })}
          </div>
          {allowEmpty && (
            <button
              type="button"
              onClick={() => pick('')}
              className={`mt-2 w-full py-1.5 text-sm rounded-lg ${value === '' ? 'bg-blue-600 text-white' : 'text-gray-400 hover:bg-gray-800'}`}
            >
              {emptyLabel}
            </button>
          )}
        </div>
      )}
    </div>
  )
}

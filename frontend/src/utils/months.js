// Месяцы в виде 'YYYY-MM' — выбор месяца (MonthPicker) и сдвиг стрелками.

export const MONTH_NAMES = [
  'Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь',
  'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь',
]

export function currentMonth(now = new Date()) {
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
}

// Сдвиг на delta месяцев: shiftMonth('2026-01', -1) → '2025-12'
export function shiftMonth(value, delta) {
  const [y, m] = (value || currentMonth()).split('-').map(Number)
  const index = y * 12 + (m - 1) + delta
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, '0')}`
}

export function monthLabel(value) {
  if (!/^\d{4}-\d{2}$/.test(value || '')) return ''
  const [y, m] = value.split('-').map(Number)
  return `${MONTH_NAMES[m - 1]} ${y}`
}

export const MONTH_SHORT = ['Янв', 'Фев', 'Мар', 'Апр', 'Май', 'Июн', 'Июл', 'Авг', 'Сен', 'Окт', 'Ноя', 'Дек']

export function monthValue(year, monthIndex) {
  return `${year}-${String(monthIndex + 1).padStart(2, '0')}`
}

export function yearOf(value, fallback = new Date().getFullYear()) {
  return /^\d{4}-\d{2}$/.test(value || '') ? Number(value.slice(0, 4)) : fallback
}

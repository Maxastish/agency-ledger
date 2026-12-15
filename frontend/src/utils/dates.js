import { format } from 'date-fns'
import { ru } from 'date-fns/locale'

/**
 * Бэкенд отдаёт datetime как наивный UTC ("2026-09-09T03:00:01" без "Z").
 * new Date() без таймзоны трактует такую строку как ЛОКАЛЬНОЕ время — сдвиг
 * на часовой пояс пользователя. Добавляем "Z", чтобы браузер сконвертировал
 * из UTC в локальное правильно.
 */
export function parseDate(str) {
  if (!str) return null
  if (str.endsWith('Z') || str.includes('+')) return new Date(str)
  return new Date(str + 'Z')
}

/** "09.09.2026 06:00" — datetime в локальном TZ пользователя */
export function fmtDateTime(str) {
  const d = parseDate(str)
  return d ? format(d, 'dd.MM.yyyy HH:mm', { locale: ru }) : '—'
}

/** "15.08.2026" — дата без времени (бэкенд отдаёт YYYY-MM-DD, TZ не важен) */
export function fmtDate(str) {
  if (!str) return '—'
  const [y, m, d] = String(str).slice(0, 10).split('-')
  return d ? `${d}.${m}.${y}` : String(str)
}

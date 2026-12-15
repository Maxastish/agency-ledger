// Часы в виде «часы:минуты», как в Jira (5:30), а не десятичной дробью (5,5).
// В базе часы хранятся десятичным числом; это только показ и ввод.

export function fmtHours(value) {
  if (value === null || value === undefined || value === '') return '—'
  const n = Number(value)
  if (!Number.isFinite(n)) return '—'
  const total = Math.round(Math.abs(n) * 60)
  const h = Math.floor(total / 60)
  const m = total % 60
  return `${n < 0 && total > 0 ? '-' : ''}${h}:${String(m).padStart(2, '0')}`
}

// Ввод: «5:30», «5ч 30м», «5h 30m», «5.5», «5,5». Пусто -> null, не разобрали -> undefined.
export function parseHours(text) {
  const t = String(text ?? '').trim().toLowerCase()
  if (t === '') return null
  let m = t.match(/^(\d+):(\d{1,2})$/)
  if (m) return Number(m[1]) + Number(m[2]) / 60
  m = t.match(/^(?:(\d+(?:[.,]\d+)?)\s*(?:ч|h))?\s*(?:(\d+)\s*(?:м|m))?$/)
  if (m && (m[1] || m[2])) return Number((m[1] || '0').replace(',', '.')) + Number(m[2] || 0) / 60
  const n = Number(t.replace(/\s/g, '').replace(',', '.'))
  return Number.isFinite(n) ? n : undefined
}

// Совпадение с точностью до минуты: «1:20» — это 1,3333…, а в старых данных может лежать 1,33
export function sameHours(a, b) {
  if (a === null || a === undefined || b === null || b === undefined) return (a ?? null) === (b ?? null)
  return Math.round(Number(a) * 60) === Math.round(Number(b) * 60)
}

import { jiraSyncApi, statementsApi } from '../../api/client'

export const STATUS_TONE = {
  draft: 'bg-gray-800 text-gray-300',
  approved: 'bg-blue-900/30 text-blue-300',
  paid: 'bg-emerald-900/30 text-emerald-300',
}

export const KINDS = [
  ['month', 'Месяц целиком'],
  ['advance', 'Аванс'],
  ['salary', 'Зарплата (остаток после аванса)'],
]

export const FORMS = [
  ['ip', 'ИП'],
  ['self_employed', 'Самозанятые'],
  ['labor_contract', 'Трудовой договор'],
  ['gph', 'ГПХ'],
]

export const FORM_LABELS = Object.fromEntries(FORMS)

// Имя файла из Content-Disposition (если сервер его отдал)
export function filenameFromHeaders(headers, fallback) {
  const m = /filename="?([^";]+)"?/i.exec(headers?.['content-disposition'] || '')
  return m ? decodeURIComponent(m[1]) : fallback
}

// Скачать blob как файл
export function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

// Выгрузка сотрудника в Excel: табель «проекты × дни» (по умолчанию) или список «дата — задача — часы» (kind = 'tasks').
// Ошибку сервера (blob) разбираем в понятный текст.
export async function downloadEmployeeTimesheet(employeeId, month, kind = 'timesheet') {
  try {
    const request = kind === 'tasks' ? jiraSyncApi.hoursLogExport : statementsApi.employeeTimesheet
    const res = await request(employeeId, `${month}-01`)
    saveBlob(res.data, filenameFromHeaders(res.headers, `chasy_${month}.xlsx`))
  } catch (err) {
    let message = 'Не удалось сформировать файл'
    try {
      const body = JSON.parse(await err.response.data.text())
      if (typeof body.detail === 'string') message = body.detail
    } catch {
      // оставляем общий текст
    }
    window.alert(message)
  }
}

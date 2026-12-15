import { ExternalLink } from 'lucide-react'
import { fmt } from '../outstaff-revenue/format'

const RATE_UNITS = { hour: '₽/ч', month: '₽/мес' }
const fmtDate = (v) => (v ? new Date(v).toLocaleDateString('ru-RU') : '—')

// «Формат договорных отношений» из Jira -> тип занятости платформы
export function employmentTypeFromJira(format) {
  const t = (format || '').toLowerCase()
  if (t.startsWith('ип')) return 'ip'
  if (t.startsWith('сз')) return 'self_employed'
  if (t.startsWith('гпх')) return 'gph'
  if (t.startsWith('тк')) return 'labor_contract'
  return undefined
}

// Значения для формы ставки из карточки «Сотрудник»: человек проверяет и сохраняет сам
export function rateDefaultsFromStaff(staff, today = new Date()) {
  if (!staff || staff.rate_amount === null || staff.rate_amount === undefined) return null
  return {
    effective_from: today.toISOString().slice(0, 10),
    employment_type: employmentTypeFromJira(staff.contract_format),
    rate_type: staff.rate_unit === 'hour' ? 'hourly' : 'monthly',
    rate_amount: staff.rate_amount,
    rate_currency: 'RUB',
  }
}

function Field({ label, children }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1 border-b border-gray-800/60 last:border-0">
      <dt className="text-xs text-gray-500">{label}</dt>
      <dd className="text-sm text-gray-100 text-right">{children || <span className="text-gray-600">—</span>}</dd>
    </div>
  )
}

// Данные сотрудника из Jira целиком: карточка «Сотрудник» и карточки Developer (по проектам).
export default function JiraDataBlock({ employee, onFillRate }) {
  const staff = employee.jira_staff
  const devs = employee.jira_developers ?? []
  if (!staff && !devs.length) {
    return <p className="text-sm text-gray-500">Карточек Jira у сотрудника нет — привяжите их кнопкой ниже.</p>
  }
  const defaults = rateDefaultsFromStaff(staff)
  return (
    <div className="space-y-4">
      {staff && (
        <div className="bg-gray-900 rounded-xl border border-gray-800 p-4">
          <div className="flex items-center justify-between gap-3 mb-2">
            <h3 className="text-sm font-semibold text-gray-200">Карточка «Сотрудник» · {staff.issue_key}</h3>
            <a href={staff.url} target="_blank" rel="noreferrer" className="flex items-center gap-1 text-xs text-gray-400 hover:text-gray-200">
              Открыть в Jira <ExternalLink size={12} />
            </a>
          </div>
          <dl>
            <Field label="Должность">{staff.position}</Field>
            <Field label="Отдел">{staff.department}</Field>
            <Field label="Формат договора">{staff.contract_format}</Field>
            <Field label="Ставка">
              {staff.rate_raw ? `${staff.rate_raw}${staff.rate_unit ? ` ${RATE_UNITS[staff.rate_unit]}` : ''}` : null}
            </Field>
            <Field label="Дата расчёта">{staff.payment_date}</Field>
            <Field label="Руководитель">{staff.manager_name}</Field>
            <Field label="Статус в Jira">{staff.status}</Field>
          </dl>
          {staff.rate_raw && (
            <p className="text-[11px] text-gray-600 mt-2">
              В Jira у ставки нет единиц: до 10 000 считаем ₽/ч, больше — ₽/мес. Проверьте, прежде чем вносить.
            </p>
          )}
          {defaults && onFillRate && (
            <button
              onClick={() => onFillRate(defaults)}
              className="mt-3 px-3 py-1.5 bg-gray-800 hover:bg-gray-700 text-gray-200 rounded-lg text-sm"
              title="Откроет форму новой версии ставки с подставленными значениями — сохранить нужно самому"
            >
              Внести ставку из Jira
            </button>
          )}
        </div>
      )}

      {devs.length > 0 && (
        <div className="bg-gray-900 rounded-xl border border-gray-800 p-4 overflow-x-auto">
          <h3 className="text-sm font-semibold text-gray-200 mb-2">Карточки Developer — по проектам</h3>
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-gray-500 uppercase tracking-wider">
                <th className="py-1 pr-3 font-medium">Проект</th>
                <th className="py-1 pr-3 font-medium">Роль</th>
                <th className="py-1 pr-3 font-medium text-right">Ставка</th>
                <th className="py-1 pr-3 font-medium">Период</th>
                <th className="py-1 pr-3 font-medium">Статус</th>
                <th className="py-1" />
              </tr>
            </thead>
            <tbody>
              {devs.map((d) => (
                <tr key={d.issue_key} className="border-t border-gray-800/60">
                  <td className="py-1.5 pr-3 text-gray-100">{d.project_name || <span className="text-gray-600">без проекта</span>}</td>
                  <td className="py-1.5 pr-3 text-gray-300">{d.role || '—'}</td>
                  <td className="py-1.5 pr-3 text-right text-gray-100 whitespace-nowrap">
                    {d.cost_by_contract === null ? <span className="text-gray-600">не указана</span> : `${fmt(d.cost_by_contract)} ₽/ч`}
                  </td>
                  <td className="py-1.5 pr-3 text-gray-400 whitespace-nowrap">
                    {d.period_start || d.period_end ? `${fmtDate(d.period_start)} – ${fmtDate(d.period_end)}` : '—'}
                  </td>
                  <td className="py-1.5 pr-3 text-gray-400">{d.status}</td>
                  <td className="py-1.5">
                    <a href={d.url} target="_blank" rel="noreferrer" title={`Открыть ${d.issue_key} в Jira`} className="text-gray-500 hover:text-gray-200">
                      <ExternalLink size={13} />
                    </a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

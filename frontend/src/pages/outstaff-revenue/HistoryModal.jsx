import { useQuery } from '@tanstack/react-query'
import { AlertTriangle } from 'lucide-react'
import { sheetsSyncApi } from '../../api/client'
import { fmtDateTime } from '../../utils/dates'
import { fmt, fmtPct, describeWarning } from './format'
import { fmtHours } from '../../utils/hours'

// ── История изменений строки (открывается кликом по строке) ──────────────

export const OUTSTAFF_HISTORY_FIELDS = [
  ['manager_name', 'Менеджер', 'text'],
  ['client_name', 'Заказчик', 'text'],
  ['purchase_rate', 'Покупка', 'money'],
  ['sale_rate', 'Продажа', 'money'],
  ['bmp_hours', 'БМП: часы', 'hours'],
  ['bmp_revenue', 'БМП: доход', 'money'],
  ['bmp_extra_costs', 'БМП: доп. затраты', 'money'],
  ['bmp_expense', 'БМП: расход', 'money'],
  ['bmp_margin', 'БМП: маржа', 'money'],
  ['bmp_margin_pct', 'БМП: маржинальность', 'pct'],
  ['op_hours', 'ОП: часы', 'hours'],
  ['op_revenue', 'ОП: доход', 'money'],
  ['op_extra_costs', 'ОП: доп. затраты', 'money'],
  ['op_expense', 'ОП: расход', 'money'],
  ['op_margin', 'ОП: маржа', 'money'],
  ['op_margin_pct', 'ОП: маржинальность', 'pct'],
  ['fact_hours', 'Факт: часы', 'hours'],
  ['fact_revenue', 'Факт: доход', 'money'],
  ['fact_extra_costs', 'Факт: доп. затраты', 'money'],
  ['fact_expense', 'Факт: расход', 'money'],
  ['fact_margin', 'Факт: маржа', 'money'],
  ['fact_margin_pct', 'Факт: маржинальность', 'pct'],
]

export const BUDGET_HISTORY_FIELDS = [
  ['date_start', 'Дата начала', 'date'],
  ['date_end', 'Дата конца', 'date'],
  ['bmp_income', 'БМП доход', 'money'],
  ['bmp_expense', 'БМП расход', 'money'],
  ['op_income', 'ОП доход', 'money'],
  ['op_expense', 'ОП расход', 'money'],
  ['fact_income', 'Факт доход', 'money'],
  ['fact_expense', 'Факт расход', 'money'],
  ['fact_income_agreed', 'Факт согласовано', 'money'],
  ['bmp_margin', 'БМП маржа', 'money'],
  ['bmp_margin_pct', 'БМП маржинальность', 'pct'],
  ['op_margin', 'ОП маржа', 'money'],
  ['op_margin_pct', 'ОП маржинальность', 'pct'],
  ['fact_margin', 'Факт маржа', 'money'],
  ['fact_margin_pct', 'Факт маржинальность', 'pct'],
]

export const COMPANY_PNL_HISTORY_FIELDS = [
  ['bmp', 'БМП', 'money'],
  ['opp', 'ОПП', 'money'],
  ['fact', 'Факт', 'money'],
]

export function formatHistoryValue(value, type) {
  if (value === null || value === undefined || value === '') return '—'
  if (type === 'money') return fmt(value)
  if (type === 'hours') return fmtHours(value)
  if (type === 'pct') return fmtPct(value)
  return String(value)
}

const HISTORY_QUERY_FNS = {
  outstaff: sheetsSyncApi.outstaffPnlHistory,
  budget: sheetsSyncApi.outsourceBudgetHistory,
  company: sheetsSyncApi.companyPnlHistory,
}

const HISTORY_FIELDS = {
  outstaff: OUTSTAFF_HISTORY_FIELDS,
  budget: BUDGET_HISTORY_FIELDS,
  company: COMPANY_PNL_HISTORY_FIELDS,
}

export default function HistoryModal({ kind, params, title, onClose }) {
  const { data, isLoading } = useQuery({
    queryKey: ['sheets-history', kind, params],
    queryFn: () => HISTORY_QUERY_FNS[kind](params).then((r) => r.data),
  })

  const fields = HISTORY_FIELDS[kind]

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50" onClick={onClose}>
      <div
        className="bg-gray-900 rounded-xl border border-gray-700 p-6 w-[34rem] max-h-[80vh] overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 className="font-bold text-white mb-1">История изменений</h2>
        <p className="text-xs text-gray-500 mb-4">{title}</p>

        {isLoading ? (
          <p className="text-sm text-gray-500">Загрузка...</p>
        ) : !data?.length ? (
          <p className="text-sm text-gray-500">Истории пока нет</p>
        ) : (
          <div className="space-y-3">
            {data.map((v) => (
              <div key={v.id} className="border border-gray-800 rounded-lg p-3">
                <div className="flex items-center justify-between text-xs text-gray-500 mb-2">
                  <span>
                    действовало с {fmtDateTime(v.valid_from)}
                    {v.valid_to ? ` по ${fmtDateTime(v.valid_to)}` : ''}
                  </span>
                  {!v.valid_to && <span className="text-green-400">текущая версия</span>}
                </div>
                {v.parse_warnings?.length > 0 && (
                  <div className="flex items-start gap-1.5 text-xs text-amber-400 mb-2">
                    <AlertTriangle size={13} className="mt-0.5 flex-shrink-0" />
                    <span>
                      {v.parse_warnings.map(describeWarning).join('; ')}
                    </span>
                  </div>
                )}
                <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
                  {fields.map(([key, label, type]) => (
                    <div key={key} className="flex items-center justify-between gap-2">
                      <span className="text-gray-500">{label}</span>
                      <span className="text-gray-200">{formatHistoryValue(v[key], type)}</span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}

        <button onClick={onClose} className="w-full mt-4 py-2 bg-gray-700 text-gray-300 rounded-lg text-sm">
          Закрыть
        </button>
      </div>
    </div>
  )
}


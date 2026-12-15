import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ExternalLink } from 'lucide-react'
import { statementsApi } from '../../api/client'
import { fmt } from '../outstaff-revenue/format'

const PAID_TONE = {
  Оплачено: 'bg-emerald-900/30 text-emerald-300',
  Неоплачено: 'bg-red-900/30 text-red-300',
}

const selectCls =
  'bg-gray-800 border border-gray-700 rounded-md px-1.5 py-1 text-xs text-gray-100 disabled:opacity-60 focus:outline-none focus:border-blue-500'
const inputCls =
  'w-full bg-gray-800 border border-gray-700 rounded-md px-2 py-1 text-xs text-gray-100 disabled:opacity-60 focus:outline-none focus:border-blue-500'

// Выпадающий список значений реестра. emptyLabel — подпись пустого значения («не выбрано»).
function Pick({ value, options, onChange, disabled, emptyLabel, title }) {
  return (
    <select value={value || ''} onChange={(e) => onChange(e.target.value)} disabled={disabled} className={selectCls} title={title}>
      {emptyLabel !== undefined && <option value="" className="bg-gray-900">{emptyLabel}</option>}
      {options.map((o) => (
        <option key={o} value={o} className="bg-gray-900">{o}</option>
      ))}
    </select>
  )
}

// Текстовое поле: сохраняется, когда ушли из поля и значение изменилось.
function TextCell({ value, onSave, disabled, placeholder }) {
  return (
    <input
      key={value}
      defaultValue={value || ''}
      disabled={disabled}
      placeholder={placeholder}
      className={inputCls}
      onBlur={(e) => e.target.value.trim() !== (value || '') && onSave(e.target.value)}
      onKeyDown={(e) => e.key === 'Enter' && e.target.blur()}
    />
  )
}

// Реестр платежей по шаблону бухгалтера: ФИО, отдел, сумма, юр. лицо, источник, факт оплаты, платформа СЗ,
// дата, вид оплаты, вид сотрудничества, период расчёта, комментарий, ссылка. Поля меняют до оплаты ведомости.
export default function RegisterTable({ st, onMessage }) {
  const queryClient = useQueryClient()
  const options = st.register_options
  const locked = st.status === 'paid'
  const rows = st.lines.map((l) => ({ id: l.id, fullName: l.full_name, email: l.email, ...l.register }))
  const total = rows.reduce((sum, r) => sum + r.amount, 0)
  const totalLlc = rows.filter((r) => r.legal_entity === 'ООО').reduce((sum, r) => sum + r.amount, 0)

  const done = () => {
    queryClient.invalidateQueries({ queryKey: ['statement', st.id] })
    queryClient.invalidateQueries({ queryKey: ['statements'] })
  }
  const fail = (e) => onMessage({ ok: false, text: e?.response?.data?.detail || 'Не удалось сохранить' })
  const saveLine = useMutation({
    mutationFn: ({ lineId, data }) => statementsApi.updateLine(st.id, lineId, data),
    onSuccess: done,
    onError: fail,
  })
  const saveAll = useMutation({
    mutationFn: (data) => statementsApi.updateAllLines(st.id, data),
    onSuccess: (r) => {
      done()
      onMessage({ ok: true, text: `Применено ко всем строкам: ${r.data.updated}` })
    },
    onError: fail,
  })
  const set = (lineId, field) => (value) => saveLine.mutate({ lineId, data: { [field]: value || null } })
  const all = (field) => (value) => value && saveAll.mutate({ [field]: value })

  const th = 'px-2 py-2 text-xs font-medium text-gray-500 uppercase tracking-wider text-center align-middle'
  const td = 'px-2 py-1.5 align-middle'
  return (
    <div className="mb-4">
      <div className="flex items-center gap-3 flex-wrap mb-3 text-sm text-gray-400">
        <span className="text-gray-500">Для всех строк:</span>
        <Pick value="" options={options.legal_entity} onChange={all('legal_entity')} disabled={locked} emptyLabel="Юр лицо…" title="Юр лицо во всех строках" />
        <Pick value="" options={options.source} onChange={all('source')} disabled={locked} emptyLabel="Источник…" title="Источник во всех строках" />
        <Pick value="" options={options.payment_type} onChange={all('payment_type')} disabled={locked} emptyLabel="Вид оплаты…" title="Вид оплаты во всех строках" />
        <Pick value="" options={options.platform} onChange={all('platform')} disabled={locked} emptyLabel="Платформа СЗ…" title="Платформа во всех строках" />
        {locked && <span className="text-xs text-gray-500">Ведомость оплачена — поля закрыты</span>}
      </div>

      <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-800">
              <th className={th}>ФИО</th>
              <th className={th}>Отдел</th>
              <th className={`${th} text-right`}>Сумма, руб.</th>
              <th className={th}>Юр лицо</th>
              <th className={th} title="Собственные средства (СС) / кредитные (ВКЛ)">Источник</th>
              <th className={th}>Факт оплаты</th>
              <th className={th}>Платформа СЗ</th>
              <th className={th}>Дата исполнения</th>
              <th className={th}>Вид оплаты</th>
              <th className={th}>Вид сотрудничества</th>
              <th className={th}>Период расчёта</th>
              <th className={`${th} min-w-[11rem]`}>Комментарии</th>
              <th className={`${th} min-w-[11rem]`}>Ссылка на документы</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr><td colSpan={13} className="px-4 py-6 text-center text-gray-500">В ведомости нет строк</td></tr>
            )}
            {rows.map((r) => (
              <tr key={r.id} className="border-b border-gray-800/60">
                <td className={`${td} text-gray-100 whitespace-nowrap`} title={`${r.fullName}${r.email ? ` · ${r.email}` : ''}`}>{r.name}</td>
                <td className={`${td} text-center text-gray-400`}>{r.department}</td>
                <td className={`${td} text-right tabular-nums text-gray-100 font-medium whitespace-nowrap`}>{fmt(r.amount)}</td>
                <td className={`${td} text-center`}>
                  <Pick value={r.legal_entity} options={options.legal_entity} onChange={set(r.id, 'legal_entity')} disabled={locked} />
                </td>
                <td className={`${td} text-center`}>
                  <Pick value={r.source} options={options.source} onChange={set(r.id, 'source')} disabled={locked} emptyLabel="—" />
                </td>
                <td className={`${td} text-center`}>
                  <span className={`px-2 py-0.5 rounded text-xs whitespace-nowrap ${PAID_TONE[r.paid]}`}>{r.paid}</span>
                </td>
                <td className={`${td} text-center`}>
                  <Pick value={r.platform} options={options.platform} onChange={set(r.id, 'platform')} disabled={locked} />
                </td>
                <td className={`${td} text-center text-gray-400 whitespace-nowrap`}>
                  {r.paid_date ? new Date(r.paid_date).toLocaleDateString('ru-RU') : '—'}
                </td>
                <td className={`${td} text-center`}>
                  <Pick value={r.payment_type} options={options.payment_type} onChange={set(r.id, 'payment_type')} disabled={locked} />
                </td>
                <td className={`${td} text-center`}>
                  <Pick value={r.cooperation_type} options={options.cooperation_type} onChange={set(r.id, 'cooperation_type')} disabled={locked} emptyLabel="—" />
                </td>
                <td className={`${td} text-center text-gray-400`}>{r.period}</td>
                <td className={td}>
                  <TextCell value={r.comment} onSave={set(r.id, 'comment')} disabled={locked} />
                </td>
                <td className={td}>
                  <div className="flex items-center gap-1">
                    <TextCell value={r.docs_url} onSave={set(r.id, 'docs_url')} disabled={locked} placeholder="https://…" />
                    {r.docs_url && (
                      <a href={r.docs_url} target="_blank" rel="noreferrer" className="text-blue-400 hover:text-blue-300 flex-shrink-0" title="Открыть документ">
                        <ExternalLink size={14} />
                      </a>
                    )}
                  </div>
                </td>
              </tr>
            ))}
            <tr className="bg-gray-800/50 font-semibold">
              <td className="px-2 py-3 text-gray-100">Итого · {rows.length}</td>
              <td />
              <td className="px-2 py-3 text-right tabular-nums text-white whitespace-nowrap">{fmt(total)}</td>
              <td colSpan={10} />
            </tr>
          </tbody>
        </table>
      </div>
      <div className="mt-3 text-sm text-gray-400 flex gap-6 flex-wrap">
        <span>Общая сумма реестра: <b className="text-gray-100">{fmt(total)} ₽</b></span>
        <span>Общая сумма реестра ООО: <b className="text-gray-100">{fmt(totalLlc)} ₽</b></span>
      </div>
    </div>
  )
}

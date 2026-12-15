import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import MonthPicker from '../../components/MonthPicker'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, FilePlus, Layers } from 'lucide-react'
import { statementsApi } from '../../api/client'
import { fmt } from '../outstaff-revenue/format'
import { fmtDateTime } from '../../utils/dates'
import { usePersistedState } from '../../utils/persisted'
import { STATUS_TONE, KINDS, FORMS } from './common'
import StatementsTabs from './StatementsTabs'

function currentMonth() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

// Ведомости на выплату за месяц: месяц целиком / аванс / остаток, по всем формам занятости и по каждой.
export default function StatementsPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [period, setPeriod] = usePersistedState('statements.period', currentMonth())
  const [status, setStatus] = usePersistedState('statements.status', '')
  const [kind, setKind] = useState('month')
  const [form, setForm] = useState('')
  const [message, setMessage] = useState(null) // { ok, text }

  const { data: statements, isLoading } = useQuery({
    queryKey: ['statements', period, status],
    queryFn: () => statementsApi.list({ period: `${period}-01`, ...(status ? { status } : {}) }).then((r) => r.data),
    enabled: !!period,
  })

  const reload = () => queryClient.invalidateQueries({ queryKey: ['statements'] })
  const generate = useMutation({
    mutationFn: () => statementsApi.generateAll(`${period}-01`).then((r) => r.data),
    onSuccess: (data) => {
      reload()
      setMessage({
        ok: data.created > 0,
        text: data.created
          ? `Сформировано ведомостей: ${data.created}. Ненужные черновики можно удалить.`
          : 'Новых ведомостей нет: всё уже сформировано или нет подтверждённых начислений.',
      })
    },
    onError: () => setMessage({ ok: false, text: 'Не удалось сформировать ведомости' }),
  })
  const create = useMutation({
    mutationFn: () => statementsApi.create({ period: `${period}-01`, kind, employment_type: form || null }).then((r) => r.data),
    onSuccess: (st) => {
      reload()
      navigate(`/statements/${st.id}`)
    },
    onError: (e) => setMessage({ ok: false, text: e?.response?.data?.detail || 'Не удалось создать ведомость' }),
  })

  const selectCls = 'bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100'
  const optCls = 'bg-gray-900 text-gray-100'
  return (
    <div className="p-6">
      <div className="flex items-start justify-between gap-4 flex-wrap mb-5">
        <div>
          <h1 className="text-2xl font-bold text-white">Ведомости</h1>
          <p className="text-sm text-gray-500 mt-1">
            Выплаты за месяц по подтверждённым начислениям: черновик → утверждена директором → оплачена.
          </p>
        </div>
        <MonthPicker value={period} onChange={setPeriod} />
      </div>

      <div className="mb-4">
        <StatementsTabs />
      </div>

      <div className="flex items-center gap-2 flex-wrap mb-4">
        <button
          onClick={() => generate.mutate()}
          disabled={generate.isPending || !period}
          className="flex items-center gap-1.5 px-3 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-sm"
          title="Сформирует все виды: месяц целиком, аванс, остаток — по всем формам занятости и по каждой, где есть что платить"
        >
          <Layers size={14} />
          {generate.isPending ? 'Формирую…' : 'Сформировать все виды'}
        </button>
        <span className="text-gray-600 text-sm">или одна:</span>
        <select value={kind} onChange={(e) => setKind(e.target.value)} className={selectCls}>
          {KINDS.map(([k, label]) => (
            <option key={k} value={k} className={optCls}>{label}</option>
          ))}
        </select>
        <select value={form} onChange={(e) => setForm(e.target.value)} className={selectCls}>
          <option value="" className={optCls}>Все формы занятости</option>
          {FORMS.map(([k, label]) => (
            <option key={k} value={k} className={optCls}>{label}</option>
          ))}
        </select>
        <button
          onClick={() => create.mutate()}
          disabled={create.isPending || !period}
          className="flex items-center gap-1.5 px-3 py-2 bg-gray-800 hover:bg-gray-700 disabled:opacity-50 text-gray-200 rounded-lg text-sm"
        >
          <FilePlus size={14} />
          Создать
        </button>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className={`${selectCls} ml-auto`}>
          <option value="" className={optCls}>Все статусы</option>
          <option value="draft" className={optCls}>Черновики</option>
          <option value="approved" className={optCls}>Утверждённые</option>
          <option value="paid" className={optCls}>Оплаченные</option>
        </select>
      </div>

      {message && (
        <div className={`mb-4 p-3 rounded-xl text-sm border ${message.ok ? 'bg-emerald-900/20 border-emerald-700/40 text-emerald-300' : 'bg-amber-900/20 border-amber-700/40 text-amber-300'}`}>
          {message.text}
        </div>
      )}

      <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-hidden">
        {isLoading ? (
          <p className="p-5 text-sm text-gray-500">Загрузка...</p>
        ) : !statements?.length ? (
          <p className="p-5 text-sm text-gray-500">
            За этот месяц ведомостей нет. Подтвердите начисления на странице «Начисления» и нажмите «Сформировать все виды». Хотите посмотреть, как это выглядит, — включите «Демо-данные» в левой панели.
          </p>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-gray-800 text-left text-xs text-gray-500 uppercase tracking-wider">
                <th className="px-4 py-3 font-medium">Ведомость</th>
                <th className="px-4 py-3 font-medium">Статус</th>
                <th className="px-4 py-3 font-medium text-right">Строк</th>
                <th className="px-4 py-3 font-medium text-right">К выплате, ₽</th>
                <th className="px-4 py-3 font-medium">Создана</th>
                <th className="px-4 py-3 w-10" />
              </tr>
            </thead>
            <tbody>
              {statements.map((st) => (
                <tr
                  key={st.id}
                  onClick={() => navigate(`/statements/${st.id}`)}
                  className="border-b border-gray-800/60 last:border-0 cursor-pointer hover:bg-gray-800/40"
                >
                  <td className="px-4 py-3">
                    <div className="text-gray-100 font-medium">{st.kind_label}</div>
                    <div className="text-xs text-gray-500">{st.form_label}</div>
                  </td>
                  <td className="px-4 py-3">
                    <span className={`px-2 py-0.5 rounded text-xs ${STATUS_TONE[st.status]}`}>{st.status_label}</span>
                    {st.paid_date && <span className="ml-2 text-xs text-gray-500">{new Date(st.paid_date).toLocaleDateString('ru-RU')}</span>}
                  </td>
                  <td className="px-4 py-3 text-right text-gray-400">{st.totals.count}</td>
                  <td className="px-4 py-3 text-right text-gray-100 font-medium">{fmt(st.totals.to_pay)}</td>
                  <td className="px-4 py-3 text-gray-500 whitespace-nowrap">{fmtDateTime(st.created_at)}</td>
                  <td className="px-4 py-3 text-gray-600"><ChevronRight size={16} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

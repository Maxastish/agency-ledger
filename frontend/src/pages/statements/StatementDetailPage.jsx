import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ArrowLeft, Download, RefreshCw, Trash2 } from 'lucide-react'
import { statementsApi } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { fmt } from '../outstaff-revenue/format'
import { fmtHours } from '../../utils/hours'
import { fmtDateTime } from '../../utils/dates'
import { FORM_LABELS, STATUS_TONE, filenameFromHeaders, saveBlob } from './common'
import RegisterTable from './RegisterTable'

const num = (v) => (v === null || v === undefined ? '—' : fmt(v))

// Одна ведомость: строки, итоги, действия по статусу, выгрузка CSV / Excel / PDF.
export default function StatementDetailPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { role } = useAuthStore()
  const isAdmin = role === 'admin'
  const [message, setMessage] = useState(null)
  const [comment, setComment] = useState('')
  const [view, setView] = useState('register') // register — реестр платежей по шаблону, calc — расчёт суммы

  const { data: st, isLoading, isError } = useQuery({
    queryKey: ['statement', id],
    queryFn: () => statementsApi.get(id).then((r) => r.data),
    retry: false,
  })
  useEffect(() => {
    if (st) setComment(st.comment ?? '')
  }, [st?.comment, st?.id])

  const reload = () => {
    queryClient.invalidateQueries({ queryKey: ['statement', id] })
    queryClient.invalidateQueries({ queryKey: ['statements'] })
  }
  const fail = (e) => setMessage({ ok: false, text: e?.response?.data?.detail || 'Не удалось выполнить действие' })
  const action = (fn, okText) =>
    useMutation({
      mutationFn: fn,
      onSuccess: (r) => {
        reload()
        setMessage(okText ? { ok: true, text: typeof okText === 'function' ? okText(r?.data) : okText } : null)
      },
      onError: fail,
    })
  const refresh = action(() => statementsApi.refresh(id), (d) => `Обновлено из начислений: строк ${d.lines}`)
  const approve = action(() => statementsApi.approve(id), 'Ведомость утверждена, суммы заморожены')
  const reopen = action(() => statementsApi.reopen(id), 'Возвращена в черновик')
  const unpay = action(() => statementsApi.unpay(id), 'Оплата отменена')
  const pay = action((date) => statementsApi.pay(id, date), 'Отмечена оплаченной')
  const remove = useMutation({
    mutationFn: () => statementsApi.remove(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['statements'] })
      navigate('/statements')
    },
    onError: fail,
  })
  const saveComment = useMutation({ mutationFn: () => statementsApi.setComment(id, comment), onSuccess: reload, onError: fail })

  const download = async (format) => {
    try {
      const res = await statementsApi.exportFile(id, format)
      saveBlob(res.data, filenameFromHeaders(res.headers, `vedomost.${format}`))
    } catch {
      setMessage({ ok: false, text: 'Не удалось скачать файл' })
    }
  }

  if (isLoading) return <div className="p-6 text-sm text-gray-500">Загрузка...</div>
  if (isError || !st) return <div className="p-6 text-sm text-red-400">Ведомость не найдена.</div>

  const t = st.totals
  const busy = refresh.isPending || approve.isPending || reopen.isPending || unpay.isPending || pay.isPending || remove.isPending
  const btn = 'flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm disabled:opacity-50'
  const grey = `${btn} bg-gray-800 hover:bg-gray-700 text-gray-200`
  const cell = 'px-3 py-2 text-right tabular-nums whitespace-nowrap'

  return (
    <div className="p-6">
      <button onClick={() => navigate('/statements')} className="flex items-center gap-1 text-sm text-gray-500 hover:text-gray-300 mb-4">
        <ArrowLeft size={14} />К ведомостям
      </button>

      <div className="flex items-start justify-between gap-4 flex-wrap mb-4">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-3 flex-wrap">
            {st.kind_label} · {new Date(st.period).toLocaleDateString('ru-RU', { month: 'long', year: 'numeric' })}
            <span className={`px-2 py-0.5 rounded text-xs font-normal ${STATUS_TONE[st.status]}`}>{st.status_label}</span>
          </h1>
          {st.register_title && <p className="text-sm text-gray-300 mt-1">{st.register_title}</p>}
          <p className="text-sm text-gray-500 mt-1">
            {st.form_label} · создана {fmtDateTime(st.created_at)}
            {st.created_by ? ` (${st.created_by})` : ''}
            {st.approved_at ? ` · утверждена ${fmtDateTime(st.approved_at)}${st.approved_by ? ` (${st.approved_by})` : ''}` : ''}
            {st.paid_date ? ` · оплачена ${new Date(st.paid_date).toLocaleDateString('ru-RU')}` : ''}
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {[['xlsx', 'Excel'], ['pdf', 'PDF'], ['csv', 'CSV']].map(([f, label]) => (
            <button key={f} onClick={() => download(f)} className={grey} title={`Скачать ведомость: ${label}`}>
              <Download size={14} />
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="flex items-center gap-2 flex-wrap mb-4">
        {st.status === 'draft' && (
          <>
            <button onClick={() => refresh.mutate()} disabled={busy} className={grey} title="Пересобрать строки из текущих подтверждённых начислений">
              <RefreshCw size={14} className={refresh.isPending ? 'animate-spin' : ''} />
              Обновить из начислений
            </button>
            {isAdmin ? (
              <button onClick={() => window.confirm('Утвердить ведомость? Суммы будут заморожены.') && approve.mutate()} disabled={busy} className={`${btn} bg-blue-600 hover:bg-blue-700 text-white`}>
                Утвердить
              </button>
            ) : (
              <span className="text-xs text-gray-500">Утверждает директор</span>
            )}
            <button onClick={() => window.confirm('Удалить черновик ведомости?') && remove.mutate()} disabled={busy} className={`${grey} hover:text-red-400`}>
              <Trash2 size={14} />
              Удалить
            </button>
          </>
        )}
        {st.status === 'approved' && (
          <>
            <button
              onClick={() => {
                const date = window.prompt('Дата выплаты (ГГГГ-ММ-ДД):', new Date().toISOString().slice(0, 10))
                if (date !== null) pay.mutate(/^\d{4}-\d{2}-\d{2}$/.test(date) ? date : undefined)
              }}
              disabled={busy}
              className={`${btn} bg-emerald-600 hover:bg-emerald-700 text-white`}
            >
              Отметить оплаченной
            </button>
            {isAdmin && (
              <button onClick={() => window.confirm('Вернуть в черновик? Суммы снова можно будет обновлять.') && reopen.mutate()} disabled={busy} className={grey}>
                Вернуть в черновик
              </button>
            )}
          </>
        )}
        {st.status === 'paid' && isAdmin && (
          <button onClick={() => window.confirm('Отменить отметку об оплате?') && unpay.mutate()} disabled={busy} className={grey}>
            Отменить оплату
          </button>
        )}
      </div>

      {st.status === 'draft' && st.unconfirmed_entries > 0 && (
        <div className="mb-4 p-3 rounded-xl bg-amber-900/20 border border-amber-700/40 text-sm text-amber-300 flex items-start gap-2">
          <AlertTriangle size={15} className="mt-0.5 flex-shrink-0" />
          За месяц есть неподтверждённые начисления ({st.unconfirmed_entries}) — в ведомость они не попадают. Подтвердите их на
          странице «Начисления» и нажмите «Обновить из начислений».
        </div>
      )}
      {message && (
        <div className={`mb-4 p-3 rounded-xl text-sm border ${message.ok ? 'bg-emerald-900/20 border-emerald-700/40 text-emerald-300' : 'bg-red-900/20 border-red-700/40 text-red-300'}`}>
          {message.text}
        </div>
      )}

      <div className="flex gap-1 mb-3">
        {[['register', 'Реестр платежей'], ['calc', 'Расчёт суммы']].map(([key, label]) => (
          <button
            key={key}
            onClick={() => setView(key)}
            className={`px-3 py-1.5 rounded-lg text-sm ${view === key ? 'bg-gray-700 text-white' : 'text-gray-400 hover:text-gray-200 hover:bg-gray-800'}`}
          >
            {label}
          </button>
        ))}
      </div>

      {view === 'register' && st.register_options && <RegisterTable st={st} onMessage={setMessage} />}

      {view === 'calc' && (
      <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-x-auto mb-4">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-800 text-xs text-gray-500 uppercase tracking-wider">
              <th className="px-3 py-3 text-left font-medium">№</th>
              <th className="px-3 py-3 text-left font-medium">ФИО</th>
              <th className="px-3 py-3 text-left font-medium">Форма</th>
              <th className="px-3 py-3 text-right font-medium">Часы</th>
              <th className="px-3 py-3 text-right font-medium">База</th>
              <th className="px-3 py-3 text-right font-medium">Премия</th>
              <th className="px-3 py-3 text-right font-medium">Депрем.</th>
              <th className="px-3 py-3 text-right font-medium">Gross</th>
              <th className="px-3 py-3 text-right font-medium">Net</th>
              <th className="px-3 py-3 text-right font-medium">Аванс</th>
              <th className="px-3 py-3 text-right font-medium">К выплате</th>
            </tr>
          </thead>
          <tbody>
            {st.lines.length === 0 && (
              <tr><td colSpan={11} className="px-4 py-6 text-center text-gray-500">В ведомости нет строк</td></tr>
            )}
            {st.lines.map((l, i) => (
              <tr key={l.id} className="border-b border-gray-800/60">
                <td className="px-3 py-2 text-gray-500">{i + 1}</td>
                <td className="px-3 py-2 text-gray-100">
                  {l.full_name}
                  {l.email && <div className="text-xs text-gray-500">{l.email}</div>}
                </td>
                <td className="px-3 py-2 text-gray-400">{FORM_LABELS[l.employment_type] || '— не задана'}</td>
                <td className={`${cell} text-gray-400`}>{l.hours === null ? '—' : fmtHours(l.hours)}</td>
                <td className={cell}>{num(l.base_amount)}</td>
                <td className={cell}>{num(l.bonus_amount)}</td>
                <td className={cell}>{num(l.penalty_amount)}</td>
                <td className={cell}>{num(l.gross_amount)}</td>
                <td className={cell}>{num(l.net_amount)}</td>
                <td className={cell}>{num(l.advance_amount)}</td>
                <td className={`${cell} text-gray-100 font-medium`}>{num(l.to_pay)}</td>
              </tr>
            ))}
            <tr className="bg-gray-800/50 font-semibold">
              <td className="px-3 py-3" />
              <td className="px-3 py-3 text-gray-100">Итого · {t.count}</td>
              <td className="px-3 py-3" />
              <td className="px-3 py-3" />
              <td className={cell}>{num(t.base)}</td>
              <td className={cell}>{num(t.bonus)}</td>
              <td className={cell}>{num(t.penalty)}</td>
              <td className={cell}>{num(t.gross)}</td>
              <td className={cell}>{num(t.net)}</td>
              <td className={cell}>{num(t.advance)}</td>
              <td className={`${cell} text-white`}>{num(t.to_pay)}</td>
            </tr>
          </tbody>
        </table>
      </div>
      )}

      <label className="block text-xs text-gray-500 mb-1">Комментарий к ведомости</label>
      <textarea
        value={comment}
        onChange={(e) => setComment(e.target.value)}
        onBlur={() => comment !== (st.comment ?? '') && saveComment.mutate()}
        rows={2}
        className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
      />
    </div>
  )
}

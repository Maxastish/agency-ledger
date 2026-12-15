import { usePersistedState } from '../../utils/persisted'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ExternalLink, RefreshCw, Search, X } from 'lucide-react'
import { invoicesApi } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { fmtDateTime } from '../../utils/dates'
import { useSort } from '../../utils/sort'
import SortableTh from '../../components/SortableTh'
import AutoSyncToggle from '../../components/AutoSyncToggle'
import RevenueTabs from './RevenueTabs'
import { fmt } from './format'

// Счета и дебиторка из Jira: задачи типа Invoice. «Ожидает оплаты» — дебиторка,
// возраст считается со дня перехода в этот статус; «Оплачен» включает Done.

const GROUP_TONE = {
  waiting: 'bg-amber-900/30 text-amber-300',
  ready: 'bg-blue-900/30 text-blue-300',
  draft: 'bg-gray-800 text-gray-300',
  paid: 'bg-emerald-900/30 text-emerald-300',
  declined: 'bg-red-900/30 text-red-300',
  other: 'bg-gray-800 text-gray-400',
}
const AGING = [
  ['aging_0-30', '0–30 дн.'],
  ['aging_31-60', '31–60'],
  ['aging_61-90', '61–90'],
  ['aging_90+', 'старше 90'],
]
const fmtDate = (v) => (v ? new Date(v).toLocaleDateString('ru-RU') : '—')

function Metric({ label, value, sub, tone = 'text-white' }) {
  return (
    <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
      <div className="text-xs text-gray-500 mb-1">{label}</div>
      <div className={`text-xl font-bold ${tone}`}>{value}</div>
      {sub && <div className="text-xs text-gray-500 mt-1">{sub}</div>}
    </div>
  )
}

function InvoiceModal({ inv, onClose }) {
  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4" onClick={onClose}>
      <div
        className="bg-gray-900 rounded-xl border border-gray-700 w-full max-w-lg max-h-[85vh] overflow-y-auto p-5"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 mb-4">
          <div className="min-w-0">
            <h2 className="font-bold text-white">{inv.issue_key}</h2>
            <p className="text-sm text-gray-400 break-words">{inv.summary}</p>
          </div>
          <button onClick={onClose} className="p-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-300">
            <X size={14} />
          </button>
        </div>
        <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm mb-4">
          <dt className="text-gray-500">Клиент</dt>
          <dd className="text-gray-100">
            {inv.client_name || '—'}
            {inv.client_source === 'contract_title' && <span className="text-xs text-gray-500"> (из договора)</span>}
          </dd>
          <dt className="text-gray-500">Сумма</dt>
          <dd className="text-gray-100">{inv.amount_rub === null ? '—' : `${fmt(inv.amount_rub)} ₽`}</dd>
          <dt className="text-gray-500">Статус</dt>
          <dd className="text-gray-100">{inv.status}</dd>
          <dt className="text-gray-500">Тип договора</dt>
          <dd className="text-gray-100">{inv.contract_type || '—'}</dd>
          <dt className="text-gray-500">Оригиналы</dt>
          <dd className="text-gray-100">{inv.document_management || '—'}</dd>
          <dt className="text-gray-500">Создан</dt>
          <dd className="text-gray-100">{fmtDate(inv.created_jira)}</dd>
          {inv.paid_at && (
            <>
              <dt className="text-gray-500">Оплачен</dt>
              <dd className="text-gray-100">{fmtDate(inv.paid_at)}</dd>
            </>
          )}
        </dl>
        {inv.amount_mismatch && (
          <p className="flex items-start gap-1.5 text-xs text-amber-400 mb-4">
            <AlertTriangle size={13} className="mt-0.5 flex-shrink-0" />
            «Invoice Amount» и «Sum of invoice» в Jira различаются — проверьте счёт.
          </p>
        )}
        <h3 className="text-xs uppercase tracking-wider text-gray-500 mb-2">История статусов</h3>
        {inv.status_history?.length ? (
          <ul className="space-y-1.5 mb-4">
            {inv.status_history.map((h, i) => (
              <li key={i} className="text-sm text-gray-300">
                <span className="text-gray-500">{fmtDate(h.at)}</span> · {h.from || '—'} → {h.to}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-gray-500 mb-4">Переходов статуса нет.</p>
        )}
        <a
          href={inv.url}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1.5 px-3 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm"
        >
          <ExternalLink size={14} />
          Открыть в Jira
        </a>
      </div>
    </div>
  )
}

export default function InvoicesPage() {
  const { role } = useAuthStore()
  const isAdmin = role === 'admin'
  const queryClient = useQueryClient()
  const [group, setGroup] = usePersistedState('invoices.group', 'waiting')
  const [client, setClient] = usePersistedState('invoices.client', '')
  const [search, setSearch] = usePersistedState('invoices.search', '')
  const [selected, setSelected] = useState(null)

  const { data: status } = useQuery({ queryKey: ['invoices-status'], queryFn: () => invoicesApi.status().then((r) => r.data) })
  const { data: summary } = useQuery({ queryKey: ['invoices-summary'], queryFn: () => invoicesApi.summary().then((r) => r.data) })
  const { data: invoices, isLoading } = useQuery({
    queryKey: ['invoices', group, client, search],
    queryFn: () =>
      invoicesApi
        .list({ ...(group ? { status_group: group } : {}), ...(client ? { client } : {}), ...(search.trim() ? { q: search.trim() } : {}) })
        .then((r) => r.data),
  })

  const syncMutation = useMutation({
    mutationFn: (full) => invoicesApi.sync(full).then((r) => r.data),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ['invoices'] })
      queryClient.invalidateQueries({ queryKey: ['invoices-summary'] })
      queryClient.invalidateQueries({ queryKey: ['invoices-status'] })
    },
  })

  const groups = summary?.groups ?? []
  const byGroup = Object.fromEntries(groups.map((g) => [g.group, g]))
  const receivables = summary?.receivables ?? []
  const totalWaiting = byGroup.waiting?.amount ?? 0
  const overdue90 = receivables.reduce((s, r) => s + (r['aging_90+'] || 0), 0)
  const clients = summary?.clients ?? []

  const sortState = useSort(invoices ?? [])
  const syncError = syncMutation.isError
    ? syncMutation.error?.response?.data?.detail || 'Не удалось связаться с сервером'
    : null

  return (
    <div className="p-6">
      <div className="flex items-start justify-between gap-4 flex-wrap mb-6">
        <div>
          <h1 className="text-2xl font-bold text-white">Выручка · Счета</h1>
          <p className="text-sm text-gray-500 mt-1">
            Счета из Jira (задачи типа Invoice): статусы оплаты и дебиторка по клиентам.
          </p>
        </div>
        {isAdmin && (
          <div className="flex flex-col items-end gap-2">
            <AutoSyncToggle module="invoices" canEdit />
            <div className="flex items-center gap-2">
              <button
                onClick={() => syncMutation.mutate(true)}
                disabled={syncMutation.isPending}
                title="Перечитать все счета вместе с историей статусов"
                className="px-3 py-2.5 bg-gray-800 hover:bg-gray-700 disabled:opacity-50 text-gray-200 rounded-xl text-sm"
              >
                Полный пересчёт
              </button>
              <button
                onClick={() => syncMutation.mutate(false)}
                disabled={syncMutation.isPending || status?.configured === false}
                className="flex items-center gap-2 px-4 py-2.5 bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white rounded-xl text-sm font-medium shadow"
              >
                <RefreshCw size={15} className={syncMutation.isPending ? 'animate-spin' : ''} />
                {syncMutation.isPending ? 'Синхронизирую...' : 'Синхронизировать'}
              </button>
            </div>
            <span className="text-xs text-gray-600">
              {status?.last_synced_at ? `Обновлено: ${fmtDateTime(status.last_synced_at)}` : 'Ещё не синхронизировались'}
            </span>
          </div>
        )}
      </div>

      <div className="mb-4">
        <RevenueTabs />
      </div>

      {syncError && (
        <div className="mb-4 p-3 rounded-xl bg-red-900/20 border border-red-700/40 text-sm text-red-300">{syncError}</div>
      )}
      {syncMutation.isSuccess && (
        <div className="mb-4 p-3 rounded-xl bg-emerald-900/20 border border-emerald-700/40 text-sm text-emerald-300">
          Готово: получено счетов {syncMutation.data.fetched} (новых {syncMutation.data.inserted}, обновлено{' '}
          {syncMutation.data.updated}).
        </div>
      )}

      {summary?.freshness?.stale && status?.total > 0 && (
        <div className="mb-4 p-4 rounded-xl bg-amber-900/20 border border-amber-700/40 text-sm text-amber-200">
          <div className="flex items-start gap-2">
            <AlertTriangle size={16} className="mt-0.5 flex-shrink-0" />
            <div>
              <p className="font-medium">Статусы оплаты в Jira давно не обновлялись</p>
              <p className="text-amber-300/90 mt-1">
                Последнее движение счёта в «Ожидает оплаты» или «Оплачен» —{' '}
                {summary.freshness.last_event_at ? fmtDate(summary.freshness.last_event_at) : 'нет данных'}
                {summary.freshness.days_since_event != null ? ` (${summary.freshness.days_since_event} дн. назад)` : ''}.
                {summary.freshness.stuck_after_event.count > 0 &&
                  ` После этой даты создано счетов, не сдвинувшихся с места: ${summary.freshness.stuck_after_event.count} на ${fmt(summary.freshness.stuck_after_event.amount)} ₽.`}{' '}
                Дебиторка ниже может быть неактуальной: часть счетов, вероятно, уже оплачена.
              </p>
            </div>
          </div>
        </div>
      )}

      {status && status.total === 0 ? (
        <div className="p-6 rounded-xl bg-gray-900 border border-gray-800 text-sm text-gray-400">
          Счета ещё не загружены.{' '}
          {isAdmin ? 'Нажмите «Синхронизировать», чтобы загрузить их из Jira.' : 'Попросите администратора синхронизировать.'}
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
            <Metric
              label="Ожидает оплаты"
              value={`${fmt(totalWaiting)} ₽`}
              sub={`${byGroup.waiting?.count ?? 0} счетов`}
              tone="text-amber-300"
            />
            <Metric
              label="Старше 90 дней"
              value={`${fmt(overdue90)} ₽`}
              sub="из ожидающих оплаты"
              tone={overdue90 > 0 ? 'text-red-300' : 'text-white'}
            />
            <Metric label="Готов к отправке" value={`${fmt(byGroup.ready?.amount ?? 0)} ₽`} sub={`${byGroup.ready?.count ?? 0} счетов`} />
            <Metric label="Оплачено всего" value={`${fmt(byGroup.paid?.amount ?? 0)} ₽`} sub={`${byGroup.paid?.count ?? 0} счетов`} tone="text-emerald-300" />
          </div>

          <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-2">Дебиторка по клиентам</h2>
          <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-hidden mb-8">
            {receivables.length === 0 ? (
              <p className="p-5 text-sm text-gray-500">Неоплаченных счетов нет.</p>
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-gray-800 text-left text-xs text-gray-500 uppercase tracking-wider">
                    <th className="px-4 py-3 font-medium">Клиент</th>
                    <th className="px-4 py-3 font-medium text-right">Счетов</th>
                    <th className="px-4 py-3 font-medium text-right">Сумма</th>
                    {AGING.map(([, label]) => (
                      <th key={label} className="px-4 py-3 font-medium text-right">{label}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {receivables.map((r) => (
                    <tr
                      key={r.client}
                      className="border-b border-gray-800/60 last:border-0 cursor-pointer hover:bg-gray-800/40"
                      onClick={() => {
                        setGroup('waiting')
                        setClient(r.client === 'Клиент не определён' ? '__none__' : r.client)
                      }}
                      title="Показать счета клиента"
                    >
                      <td className="px-4 py-3 text-gray-100">{r.client}</td>
                      <td className="px-4 py-3 text-right text-gray-400">{r.count}</td>
                      <td className="px-4 py-3 text-right text-gray-100 font-medium">{fmt(r.amount)}</td>
                      {AGING.map(([key]) => (
                        <td
                          key={key}
                          className={`px-4 py-3 text-right ${key === 'aging_90+' && r[key] > 0 ? 'text-red-300' : 'text-gray-400'}`}
                        >
                          {r[key] ? fmt(r[key]) : '—'}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          <div className="flex items-center gap-3 flex-wrap mb-3">
            <div className="inline-flex p-1 bg-gray-900 border border-gray-800 rounded-xl">
              {[['', 'Все'], ...groups.map((g) => [g.group, `${g.label} (${g.count})`])].map(([key, label]) => (
                <button
                  key={key || 'all'}
                  onClick={() => setGroup(key)}
                  className={`px-3 py-1.5 rounded-lg text-sm ${
                    group === key ? 'bg-blue-600 text-white' : 'text-gray-400 hover:text-gray-200'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            <select
              value={client}
              onChange={(e) => setClient(e.target.value)}
              className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100"
            >
              <option value="">Все клиенты</option>
              <option value="__none__">Клиент не определён</option>
              {[...new Set(clients)].sort().map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
            <div className="relative">
              <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Ключ, название, клиент"
                className="pl-8 pr-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-gray-100 w-64"
              />
            </div>
          </div>

          <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-hidden">
            {isLoading ? (
              <p className="p-5 text-sm text-gray-500">Загрузка...</p>
            ) : !sortState.sorted.length ? (
              <p className="p-5 text-sm text-gray-500">Нет счетов по выбранным фильтрам.</p>
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-gray-800 text-left text-xs text-gray-500 uppercase tracking-wider">
                    <SortableTh label="Счёт" sortKey="issue_key" currentKey={sortState.sortKey} currentDir={sortState.sortDir} onSort={sortState.toggleSort} />
                    <SortableTh label="Клиент" sortKey="client_name" currentKey={sortState.sortKey} currentDir={sortState.sortDir} onSort={sortState.toggleSort} />
                    <SortableTh label="Статус" sortKey="status_group" currentKey={sortState.sortKey} currentDir={sortState.sortDir} onSort={sortState.toggleSort} />
                    <SortableTh label="Сумма" sortKey="amount_rub" currentKey={sortState.sortKey} currentDir={sortState.sortDir} onSort={sortState.toggleSort} />
                    <SortableTh label="Создан" sortKey="created_jira" currentKey={sortState.sortKey} currentDir={sortState.sortDir} onSort={sortState.toggleSort} />
                    <SortableTh label="Ждёт, дн." sortKey="days_waiting" currentKey={sortState.sortKey} currentDir={sortState.sortDir} onSort={sortState.toggleSort} />
                  </tr>
                </thead>
                <tbody>
                  {sortState.sorted.map((inv) => (
                    <tr
                      key={inv.issue_key}
                      onClick={() => setSelected(inv)}
                      className="border-b border-gray-800/60 last:border-0 cursor-pointer hover:bg-gray-800/40"
                    >
                      <td className="px-4 py-3">
                        <div className="text-gray-100 font-medium">{inv.issue_key}</div>
                        <div className="text-xs text-gray-500 truncate max-w-xs">{inv.summary}</div>
                      </td>
                      <td className="px-4 py-3 text-gray-300">{inv.client_name || <span className="text-gray-600">—</span>}</td>
                      <td className="px-4 py-3">
                        <span className={`px-2 py-0.5 rounded text-xs ${GROUP_TONE[inv.status_group] || GROUP_TONE.other}`}>
                          {inv.group_label}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-gray-100">
                        {inv.amount_rub === null ? '—' : fmt(inv.amount_rub)}
                        {inv.amount_mismatch && <AlertTriangle size={12} className="inline ml-1 text-amber-400" />}
                      </td>
                      <td className="px-4 py-3 text-gray-400">{fmtDate(inv.created_jira)}</td>
                      <td className={`px-4 py-3 ${inv.days_waiting > 90 ? 'text-red-300' : 'text-gray-400'}`}>
                        {inv.days_waiting ?? '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}

      {selected && <InvoiceModal inv={selected} onClose={() => setSelected(null)} />}
    </div>
  )
}

import { usePersistedState } from '../../utils/persisted'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ExternalLink, RefreshCw, Search } from 'lucide-react'
import { jiraDevelopersApi } from '../../api/client'
import { useAuthStore } from '../../store/auth'
import { fmtDateTime } from '../../utils/dates'
import { useSort } from '../../utils/sort'
import SortableTh from '../../components/SortableTh'
import AutoSyncToggle from '../../components/AutoSyncToggle'
import RevenueTabs from './RevenueTabs'
import { fmt } from './format'

// Ставки закупки из Jira: карточки разработчиков (задачи типа Developer), поле
// «Cost By Contract». Источник правды по людям и ставкам; в таблицах проектов
// из них строятся подсказки под ячейкой «Себес».

const fmtDate = (v) => (v ? new Date(v).toLocaleDateString('ru-RU') : '—')

const GROUPS = [
  ['active', 'Активные'],
  ['', 'Все'],
  ['done', 'Завершённые'],
]

const STAFF_GROUPS = [
  ['working', 'Работают'],
  ['', 'Все'],
  ['dismissed', 'Уволены'],
]
const RATE_UNITS = { hour: '₽/ч', month: '₽/мес' }

// Штат из Jira (карточки «Сотрудник», проект STAFF): должность, отдел, формат договора, ставка.
// Единицы ставки в Jira не указаны — час/месяц определяется по величине (до 10 000 — час).
function StaffTable({ group, search }) {
  const { data, isLoading } = useQuery({
    queryKey: ['jira-staff', group, search],
    queryFn: () =>
      jiraDevelopersApi
        .staff({ ...(group ? { status_group: group } : {}), ...(search.trim() ? { q: search.trim() } : {}) })
        .then((r) => r.data),
  })
  const sortState = useSort(data?.items ?? [])
  if (isLoading) return <p className="p-5 text-sm text-gray-500">Загрузка...</p>
  if (data && data.total === 0) {
    return <p className="p-5 text-sm text-gray-400">Штат ещё не загружен — нажмите «Синхронизировать».</p>
  }
  if (!sortState.sorted.length) return <p className="p-5 text-sm text-gray-500">Нет сотрудников по выбранным фильтрам.</p>
  const th = (label, key) => (
    <SortableTh label={label} sortKey={key} currentKey={sortState.sortKey} currentDir={sortState.sortDir} onSort={sortState.toggleSort} />
  )
  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="border-b border-gray-800 text-left text-xs text-gray-500 uppercase tracking-wider">
          {th('Сотрудник', 'full_name')}
          {th('Должность', 'position')}
          {th('Отдел', 'department')}
          {th('Договор', 'contract_format')}
          {th('Ставка', 'rate_amount')}
          {th('Статус', 'status')}
          <th className="px-4 py-3" />
        </tr>
      </thead>
      <tbody>
        {sortState.sorted.map((d) => (
          <tr key={d.issue_key} className="border-b border-gray-800/60 last:border-0 hover:bg-gray-800/40">
            <td className="px-4 py-3">
              <div className="text-gray-100">{d.full_name}</div>
              {d.email && <div className="text-xs text-gray-500">{d.email}</div>}
            </td>
            <td className="px-4 py-3 text-gray-300">{d.position || '—'}</td>
            <td className="px-4 py-3 text-gray-300">{d.department || '—'}</td>
            <td className="px-4 py-3 text-gray-300">{d.contract_format || '—'}</td>
            <td className="px-4 py-3 text-gray-100 font-medium whitespace-nowrap">
              {d.rate_amount === null ? (
                <span className="text-gray-600 font-normal">{d.rate_raw || 'не указана'}</span>
              ) : (
                <>
                  {fmt(d.rate_amount)} <span className="text-xs text-gray-500 font-normal">{RATE_UNITS[d.rate_unit]}</span>
                </>
              )}
            </td>
            <td className="px-4 py-3 text-gray-400">{d.status}</td>
            <td className="px-4 py-3">
              <a href={d.url} target="_blank" rel="noreferrer" title={`Открыть ${d.issue_key} в Jira`} className="text-gray-500 hover:text-gray-200">
                <ExternalLink size={14} />
              </a>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export default function RatesPage() {
  const { role } = useAuthStore()
  const isAdmin = role === 'admin'
  const queryClient = useQueryClient()
  const [kind, setKind] = usePersistedState('rates.kind', 'developers') // developers | staff
  const [group, setGroup] = usePersistedState('rates.group', 'active')
  const [staffGroup, setStaffGroup] = usePersistedState('rates.staffGroup', 'working')
  const [search, setSearch] = usePersistedState('rates.search', '')
  const [onlyWithRate, setOnlyWithRate] = usePersistedState('rates.onlyWithRate', false)

  const { data, isLoading } = useQuery({
    queryKey: ['jira-developers', group, search, onlyWithRate],
    queryFn: () =>
      jiraDevelopersApi
        .list({
          ...(group ? { status_group: group } : {}),
          ...(search.trim() ? { q: search.trim() } : {}),
          ...(onlyWithRate ? { only_with_rate: true } : {}),
        })
        .then((r) => r.data),
  })

  const syncMutation = useMutation({
    mutationFn: () => jiraDevelopersApi.sync().then((r) => r.data),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ['jira-developers'] })
      queryClient.invalidateQueries({ queryKey: ['jira-staff'] })
    },
  })

  const items = (data?.items ?? []).map((d) => ({ ...d, project: d.project_name || '' }))
  const sortState = useSort(items)
  const unit = data?.rate_unit || '₽/ч'
  const syncError = syncMutation.isError
    ? syncMutation.error?.response?.data?.detail || 'Не удалось связаться с сервером'
    : null

  return (
    <div className="p-6">
      <div className="flex items-start justify-between gap-4 flex-wrap mb-6">
        <div>
          <h1 className="text-2xl font-bold text-white">Выручка · Ставки</h1>
          <p className="text-sm text-gray-500 mt-1">
            Ставки из Jira: разработчики аутстаффа (карточки Developer, «Cost By Contract») и штат (карточки «Сотрудник»). Единицы в Jira не указаны — для разработчиков принято {unit}.
          </p>
        </div>
        {isAdmin && (
          <div className="flex flex-col items-end gap-2">
            <AutoSyncToggle module="jira_developers" canEdit />
            <button
              onClick={() => syncMutation.mutate()}
              disabled={syncMutation.isPending}
              className="flex items-center gap-2 px-4 py-2.5 bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white rounded-xl text-sm font-medium shadow"
            >
              <RefreshCw size={15} className={syncMutation.isPending ? 'animate-spin' : ''} />
              {syncMutation.isPending ? 'Синхронизирую...' : 'Синхронизировать'}
            </button>
            <span className="text-xs text-gray-600">
              {data?.last_synced_at ? `Обновлено: ${fmtDateTime(data.last_synced_at)}` : 'Ещё не синхронизировались'}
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
          Готово: получено разработчиков {syncMutation.data.fetched} (новых {syncMutation.data.inserted}, обновлено{' '}
          {syncMutation.data.updated}), со ставкой — {syncMutation.data.with_rate}. Штат: {syncMutation.data.staff?.fetched ?? 0}.
        </div>
      )}

      <div className="mb-3 inline-flex p-1 bg-gray-900 border border-gray-800 rounded-xl">
        {[['developers', 'Разработчики (аутстафф)'], ['staff', 'Штат']].map(([key, label]) => (
          <button
            key={key}
            onClick={() => setKind(key)}
            className={`px-3 py-1.5 rounded-lg text-sm ${kind === key ? 'bg-blue-600 text-white' : 'text-gray-400 hover:text-gray-200'}`}
          >
            {label}
          </button>
        ))}
      </div>

      {kind === 'staff' ? (
        <>
          <div className="flex items-center gap-3 flex-wrap mb-3">
            <div className="inline-flex p-1 bg-gray-900 border border-gray-800 rounded-xl">
              {STAFF_GROUPS.map(([key, label]) => (
                <button
                  key={key || 'all'}
                  onClick={() => setStaffGroup(key)}
                  className={`px-3 py-1.5 rounded-lg text-sm ${staffGroup === key ? 'bg-blue-600 text-white' : 'text-gray-400 hover:text-gray-200'}`}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="relative">
              <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="ФИО, должность, отдел"
                className="pl-8 pr-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-gray-100 w-64"
              />
            </div>
          </div>
          <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-hidden">
            <StaffTable group={staffGroup} search={search} />
          </div>
        </>
      ) : data && data.total === 0 ? (
        <div className="p-6 rounded-xl bg-gray-900 border border-gray-800 text-sm text-gray-400">
          Разработчики ещё не загружены.{' '}
          {isAdmin ? 'Нажмите «Синхронизировать», чтобы загрузить их из Jira.' : 'Попросите администратора синхронизировать.'}
        </div>
      ) : (
        <>
          <div className="flex items-center gap-3 flex-wrap mb-3">
            <div className="inline-flex p-1 bg-gray-900 border border-gray-800 rounded-xl">
              {GROUPS.map(([key, label]) => (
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
            <div className="relative">
              <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="ФИО, email, проект"
                className="pl-8 pr-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-gray-100 w-64"
              />
            </div>
            <label className="inline-flex items-center gap-2 text-sm text-gray-300 cursor-pointer">
              <input
                type="checkbox"
                checked={onlyWithRate}
                onChange={(e) => setOnlyWithRate(e.target.checked)}
                className="accent-blue-600"
              />
              Только со ставкой
            </label>
            {data && (
              <span className="text-xs text-gray-500">
                Всего в Jira: {data.total}, со ставкой: {data.with_rate}
              </span>
            )}
          </div>

          <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-hidden">
            {isLoading ? (
              <p className="p-5 text-sm text-gray-500">Загрузка...</p>
            ) : !sortState.sorted.length ? (
              <p className="p-5 text-sm text-gray-500">Нет разработчиков по выбранным фильтрам.</p>
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-gray-800 text-left text-xs text-gray-500 uppercase tracking-wider">
                    <SortableTh label="Разработчик" sortKey="full_name" currentKey={sortState.sortKey} currentDir={sortState.sortDir} onSort={sortState.toggleSort} />
                    <SortableTh label="Роль" sortKey="role" currentKey={sortState.sortKey} currentDir={sortState.sortDir} onSort={sortState.toggleSort} />
                    <SortableTh label="Проект" sortKey="project" currentKey={sortState.sortKey} currentDir={sortState.sortDir} onSort={sortState.toggleSort} />
                    <SortableTh label={`Ставка, ${unit}`} sortKey="cost_by_contract" currentKey={sortState.sortKey} currentDir={sortState.sortDir} onSort={sortState.toggleSort} />
                    <SortableTh label="Период" sortKey="period_start" currentKey={sortState.sortKey} currentDir={sortState.sortDir} onSort={sortState.toggleSort} />
                    <SortableTh label="Статус" sortKey="status" currentKey={sortState.sortKey} currentDir={sortState.sortDir} onSort={sortState.toggleSort} />
                    <th className="px-4 py-3" />
                  </tr>
                </thead>
                <tbody>
                  {sortState.sorted.map((d) => (
                    <tr key={d.issue_key} className="border-b border-gray-800/60 last:border-0 hover:bg-gray-800/40">
                      <td className="px-4 py-3">
                        <div className="text-gray-100">{d.full_name}</div>
                        {d.email && <div className="text-xs text-gray-500">{d.email}</div>}
                      </td>
                      <td className="px-4 py-3 text-gray-300">{d.role || '—'}</td>
                      <td className="px-4 py-3 text-gray-300">{d.project_name || <span className="text-gray-600">—</span>}</td>
                      <td className="px-4 py-3 text-gray-100 font-medium">
                        {d.cost_by_contract === null ? (
                          <span className="text-gray-600 font-normal">не указана</span>
                        ) : (
                          fmt(d.cost_by_contract)
                        )}
                        {d.currency && d.currency !== 'RUB' && (
                          <span className="ml-1 text-xs text-amber-400" title="Валюта в Jira не рубли — сумма не пересчитывалась">
                            {d.currency}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-gray-400 whitespace-nowrap">
                        {d.period_start || d.period_end ? `${fmtDate(d.period_start)} – ${fmtDate(d.period_end)}` : '—'}
                      </td>
                      <td className="px-4 py-3 text-gray-400">{d.status}</td>
                      <td className="px-4 py-3">
                        <a
                          href={d.url}
                          target="_blank"
                          rel="noreferrer"
                          title={`Открыть ${d.issue_key} в Jira`}
                          className="text-gray-500 hover:text-gray-200"
                        >
                          <ExternalLink size={14} />
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}
    </div>
  )
}

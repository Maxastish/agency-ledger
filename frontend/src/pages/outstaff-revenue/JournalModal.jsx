import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Search, X } from 'lucide-react'
import { outsourceProjectsApi, sheetsSyncApi } from '../../api/client'
import { fmtDateTime } from '../../utils/dates'
import {
  BUDGET_HISTORY_FIELDS,
  COMPANY_PNL_HISTORY_FIELDS,
  OUTSTAFF_HISTORY_FIELDS,
  formatHistoryValue,
} from './HistoryModal'

// Журнал изменений по всей странице раздела «Выручка»: что менялось между синхронизациями
// (таблицы бухгалтера) и в таблицах проектов (правки, Jira). В отличие от истории строки.

const PROJECT_FIELD_LABELS = { person_name: 'ФИО', role: 'Роль', client_rate: 'Ставка клиента', cost_rate: 'Себес' }

const SNAPSHOT_FIELDS = {
  outstaff: Object.fromEntries(OUTSTAFF_HISTORY_FIELDS.map(([k, label, type]) => [k, [label, type]])),
  outsource: Object.fromEntries(BUDGET_HISTORY_FIELDS.map(([k, label, type]) => [k, [label, type]])),
  company: Object.fromEntries(COMPANY_PNL_HISTORY_FIELDS.map(([k, label, type]) => [k, [label, type]])),
}

const SOURCE_TITLES = {
  outstaff: 'Аутстафф',
  outsource: 'Аутсорс — бюджет клиентов',
  company: 'P&L компании',
}

function whoLabel(by) {
  if (by === 'sync') return 'синк таблицы'
  if (by === 'jira') return 'Jira'
  return by
}

function periodText(value) {
  return new Date(value).toLocaleDateString('ru-RU', { month: 'long', year: 'numeric' })
}

function ProjectJournal({ search }) {
  const { data, isLoading } = useQuery({
    queryKey: ['outsource-journal'],
    queryFn: () => outsourceProjectsApi.journal({ limit: 500 }).then((r) => r.data),
  })
  const needle = search.trim().toLowerCase()
  const items = (data ?? []).filter(
    (i) => !needle || `${i.tab_title} ${i.person_name ?? ''} ${i.period_label}`.toLowerCase().includes(needle),
  )
  if (isLoading) return <p className="text-sm text-gray-500">Загрузка...</p>
  if (!items.length) return <p className="text-sm text-gray-500">Изменений пока нет</p>
  return (
    <ul className="space-y-2">
      {items.map((i, idx) => (
        <li key={idx} className="border border-gray-800 rounded-lg px-3 py-2 text-sm">
          <div className="flex items-center justify-between gap-2 text-xs text-gray-500 mb-1">
            <span>
              {i.tab_title} · {i.period_label || 'без периода'} · {i.person_name || 'без ФИО'}
            </span>
            <span className="whitespace-nowrap">
              {fmtDateTime(i.changed_at)} · {whoLabel(i.changed_by)}
            </span>
          </div>
          <div className="text-gray-200">
            <span className="text-gray-500">{PROJECT_FIELD_LABELS[i.field] || i.field}:</span> {i.old_value ?? '—'}{' '}
            <span className="text-gray-500">→</span> {i.new_value ?? '—'}
          </div>
        </li>
      ))}
    </ul>
  )
}

function SnapshotJournal({ source, search }) {
  const { data, isLoading } = useQuery({
    queryKey: ['sheets-journal', source],
    queryFn: () => sheetsSyncApi.journal(source).then((r) => r.data),
  })
  const fields = SNAPSHOT_FIELDS[source]
  const needle = search.trim().toLowerCase()
  const items = (data ?? []).filter((i) => !needle || i.label.toLowerCase().includes(needle))
  if (isLoading) return <p className="text-sm text-gray-500">Загрузка...</p>
  if (!items.length) {
    return <p className="text-sm text-gray-500">Изменений между синхронизациями пока нет</p>
  }
  return (
    <ul className="space-y-2">
      {items.map((i, idx) => {
        const [label, type] = fields[i.field] || [i.field, 'text']
        return (
          <li key={idx} className="border border-gray-800 rounded-lg px-3 py-2 text-sm">
            <div className="flex items-center justify-between gap-2 text-xs text-gray-500 mb-1">
              <span>
                {i.label} · {periodText(i.period)}
              </span>
              <span className="whitespace-nowrap">{fmtDateTime(i.at)}</span>
            </div>
            {i.kind === 'removed' ? (
              <div className="text-amber-300">Строка пропала из таблицы</div>
            ) : (
              <div className="text-gray-200">
                <span className="text-gray-500">{label}:</span>{' '}
                {formatHistoryValue(i.old_value === null ? null : type === 'text' || type === 'date' ? i.old_value : Number(i.old_value), type)}{' '}
                <span className="text-gray-500">→</span>{' '}
                {formatHistoryValue(i.new_value === null ? null : type === 'text' || type === 'date' ? i.new_value : Number(i.new_value), type)}
              </div>
            )}
          </li>
        )
      })}
    </ul>
  )
}

// section: specialists | clients | company; у «Аутсорс» два журнала — проекты и бюджет клиентов
export default function JournalModal({ section, onClose }) {
  const kinds =
    section === 'clients'
      ? [['projects', 'Таблицы проектов'], ['outsource', 'Бюджет клиентов']]
      : [[section === 'company' ? 'company' : 'outstaff', SOURCE_TITLES[section === 'company' ? 'company' : 'outstaff']]]
  const [kind, setKind] = useState(kinds[0][0])
  const [search, setSearch] = useState('')

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4" onClick={onClose}>
      <div
        className="bg-gray-900 rounded-xl border border-gray-700 w-full max-w-2xl max-h-[85vh] flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 p-5 pb-3">
          <div>
            <h2 className="font-bold text-white">Журнал изменений</h2>
            <p className="text-xs text-gray-500">По всей странице: что менялось, когда и кем</p>
          </div>
          <button onClick={onClose} className="p-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-300">
            <X size={14} />
          </button>
        </div>
        <div className="px-5 pb-3 flex items-center gap-3 flex-wrap">
          {kinds.length > 1 && (
            <div className="inline-flex p-1 bg-gray-800 rounded-xl">
              {kinds.map(([key, label]) => (
                <button
                  key={key}
                  onClick={() => setKind(key)}
                  className={`px-3 py-1.5 rounded-lg text-sm ${kind === key ? 'bg-blue-600 text-white' : 'text-gray-400 hover:text-gray-200'}`}
                >
                  {label}
                </button>
              ))}
            </div>
          )}
          <div className="relative">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Проект, ФИО, строка"
              className="pl-8 pr-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-gray-100 w-56"
            />
          </div>
        </div>
        <div className="px-5 pb-5 overflow-y-auto">
          {kind === 'projects' ? <ProjectJournal search={search} /> : <SnapshotJournal source={kind} search={search} />}
        </div>
      </div>
    </div>
  )
}

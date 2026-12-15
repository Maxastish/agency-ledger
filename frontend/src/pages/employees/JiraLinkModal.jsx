import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link2, Search, X } from 'lucide-react'
import { employeesApi, jiraDevelopersApi } from '../../api/client'
import { fmt } from '../outstaff-revenue/format'

const RATE_UNITS = { hour: '₽/ч', month: '₽/мес' }

// Краткая сводка привязки сотрудника к карточкам Jira — для списка и карточки сотрудника.
// У человека одна карточка «Сотрудник» и несколько карточек Developer — по одной на проект.
export function JiraLinkSummary({ employee, onEdit, compact = false }) {
  const staff = employee.jira_staff
  const devs = employee.jira_developers ?? (employee.jira_developer ? [employee.jira_developer] : [])
  const linked = staff || devs.length > 0
  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation()
        onEdit()
      }}
      title={
        linked
          ? `Привязка к Jira: ${employee.jira_link_source === 'manual' ? 'вручную' : 'автоматически'}. Нажмите, чтобы изменить`
          : 'Карточек Jira не найдено. Нажмите, чтобы привязать вручную'
      }
      className={`text-left rounded-lg px-2 py-1 border ${
        linked ? 'border-gray-700 hover:border-gray-500 text-gray-200' : 'border-dashed border-gray-700 text-gray-500 hover:text-gray-300'
      }`}
    >
      {linked ? (
        <span className="block text-xs leading-snug">
          {staff && (
            <span className="block">
              {staff.position || 'Сотрудник'}
              {staff.department ? ` · ${staff.department}` : ''}
              {!compact && staff.contract_format ? ` · ${staff.contract_format}` : ''}
              {staff.rate_raw ? ` · ${staff.rate_raw} ${RATE_UNITS[staff.rate_unit] || ''}` : ''}
            </span>
          )}
          {devs.map((dev) => (
            <span key={dev.issue_key} className="block text-gray-400">
              Developer{dev.project_name ? ` · ${dev.project_name}` : ''}
              {dev.cost_by_contract !== null ? ` · ${fmt(dev.cost_by_contract)} ₽/ч` : ' · без ставки'}
            </span>
          ))}
          <span className="block text-[10px] text-gray-500">{employee.jira_link_source === 'manual' ? 'вручную' : 'авто'}</span>
        </span>
      ) : (
        <span className="flex items-center gap-1 text-xs">
          <Link2 size={12} />
          {employee.jira_link_source === 'manual' ? 'не привязан (вручную)' : 'привязать'}
        </span>
      )}
    </button>
  )
}

const optionClass = 'bg-gray-900 text-gray-100'

function SearchBox({ value, onChange }) {
  return (
    <div className="relative mb-1.5">
      <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-500" />
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="Поиск по ФИО, проекту, должности"
        className="w-full pl-8 pr-3 py-1.5 bg-gray-800 border border-gray-700 rounded-lg text-sm text-gray-100"
      />
    </div>
  )
}

// Выбранная карточка всегда в списке (иначе при длинном списке она «пропадала» и поле казалось пустым)
function pickShown(options, selectedKeys, needle, limit = 80) {
  const selected = options.filter((o) => selectedKeys.includes(o.key))
  const rest = options.filter((o) => !selectedKeys.includes(o.key) && (!needle || o.text.toLowerCase().includes(needle)))
  return { selected, rest: rest.slice(0, limit), more: rest.length - Math.min(rest.length, limit) }
}

function StaffPicker({ value, onChange, options }) {
  const [search, setSearch] = useState('')
  const { selected, rest, more } = pickShown(options, value ? [value] : [], search.trim().toLowerCase())
  return (
    <div>
      <label className="text-xs text-gray-500 block mb-1">Карточка «Сотрудник» (должность, отдел, договор)</label>
      <SearchBox value={search} onChange={setSearch} />
      <select
        value={value ?? ''}
        onChange={(e) => onChange(e.target.value || null)}
        className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100"
      >
        <option value="" className={optionClass}>— не привязывать</option>
        {selected.map((o) => (
          <option key={o.key} value={o.key} className={optionClass}>{o.text}</option>
        ))}
        {rest.map((o) => (
          <option key={o.key} value={o.key} className={optionClass}>{o.text}</option>
        ))}
      </select>
      {more > 0 && <p className="text-[11px] text-gray-600 mt-1">Ещё {more} — уточните поиск</p>}
    </div>
  )
}

function DeveloperPicker({ value, onChange, options }) {
  const [search, setSearch] = useState('')
  const { selected, rest, more } = pickShown(options, value, search.trim().toLowerCase(), 40)
  const toggle = (key) => onChange(value.includes(key) ? value.filter((k) => k !== key) : [...value, key])
  const row = (o) => (
    <label key={o.key} className="flex items-start gap-2 px-2 py-1.5 text-sm text-gray-200 hover:bg-gray-800/60 cursor-pointer">
      <input type="checkbox" checked={value.includes(o.key)} onChange={() => toggle(o.key)} className="mt-1 accent-blue-600" />
      <span>{o.text}</span>
    </label>
  )
  return (
    <div>
      <label className="text-xs text-gray-500 block mb-1">
        Карточки Developer (ставка закупки) — по одной на проект; можно отметить несколько
      </label>
      <SearchBox value={search} onChange={setSearch} />
      <div className="max-h-56 overflow-y-auto border border-gray-700 rounded-lg bg-gray-800/40">
        {selected.map(row)}
        {selected.length > 0 && rest.length > 0 && <div className="border-t border-gray-700" />}
        {rest.map(row)}
        {!selected.length && !rest.length && <p className="px-3 py-2 text-sm text-gray-500">Ничего не найдено</p>}
      </div>
      {more > 0 && <p className="text-[11px] text-gray-600 mt-1">Ещё {more} — уточните поиск</p>}
    </div>
  )
}

// Ручная привязка сотрудника к карточкам Jira: «Сотрудник» (STAFF) — одна, Developer — несколько (по проектам).
export default function JiraLinkModal({ employee, onClose }) {
  const queryClient = useQueryClient()
  const [staffKey, setStaffKey] = useState(employee.jira_staff_key ?? null)
  const [devKeys, setDevKeys] = useState(
    employee.jira_developer_keys ?? (employee.jira_developer_key ? [employee.jira_developer_key] : []),
  )

  const { data: staff } = useQuery({
    queryKey: ['jira-staff-all'],
    queryFn: () => jiraDevelopersApi.staff({}).then((r) => r.data.items),
    staleTime: 5 * 60 * 1000,
  })
  const { data: developers } = useQuery({
    queryKey: ['jira-developers-all'],
    queryFn: () => jiraDevelopersApi.list({}).then((r) => r.data.items),
    staleTime: 5 * 60 * 1000,
  })

  const staffOptions = useMemo(
    () => (staff ?? []).map((c) => ({ key: c.issue_key, text: `${c.full_name} · ${c.position || 'без должности'} · ${c.status}` })),
    [staff],
  )
  const devOptions = useMemo(
    () =>
      (developers ?? []).map((c) => ({
        key: c.issue_key,
        text: `${c.full_name} · ${c.project_name || 'без проекта'} · ${c.cost_by_contract === null ? 'без ставки' : `${fmt(c.cost_by_contract)} ₽/ч`} · ${c.status}`,
      })),
    [developers],
  )

  const done = () => {
    queryClient.invalidateQueries({ queryKey: ['employees'] })
    queryClient.invalidateQueries({ queryKey: ['employee', employee.id] })
    queryClient.invalidateQueries({ queryKey: ['project-table'] })
    onClose()
  }
  const save = useMutation({
    mutationFn: () => employeesApi.setJiraLink(employee.id, { jira_staff_key: staffKey, jira_developer_keys: devKeys }),
    onSuccess: done,
  })
  const auto = useMutation({ mutationFn: () => employeesApi.setJiraLink(employee.id, { auto: true }), onSuccess: done })
  const error = save.error?.response?.data?.detail || auto.error?.response?.data?.detail

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4" onClick={onClose}>
      <div className="bg-gray-900 rounded-xl border border-gray-700 w-full max-w-lg max-h-[90vh] overflow-y-auto p-5" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3 mb-4">
          <div>
            <h2 className="font-bold text-white">Связь с Jira</h2>
            <p className="text-xs text-gray-500">{employee.full_name}</p>
          </div>
          <button onClick={onClose} className="p-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-300">
            <X size={14} />
          </button>
        </div>
        <div className="space-y-4">
          <StaffPicker value={staffKey} onChange={setStaffKey} options={staffOptions} />
          <DeveloperPicker value={devKeys} onChange={setDevKeys} options={devOptions} />
        </div>
        {error && <p className="text-xs text-red-400 mt-3">{String(error)}</p>}
        <div className="flex items-center justify-between gap-2 mt-5 flex-wrap">
          <button
            onClick={() => auto.mutate()}
            disabled={auto.isPending || save.isPending}
            className="px-3 py-2 bg-gray-800 hover:bg-gray-700 disabled:opacity-50 text-gray-200 rounded-lg text-sm"
            title="Сбросить ручной выбор и подобрать карточки по email и ФИО"
          >
            Подобрать автоматически
          </button>
          <div className="flex gap-2">
            <button onClick={onClose} className="px-3 py-2 bg-gray-800 hover:bg-gray-700 text-gray-300 rounded-lg text-sm">Отмена</button>
            <button
              onClick={() => save.mutate()}
              disabled={save.isPending || auto.isPending}
              className="px-3 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-sm"
            >
              Сохранить
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

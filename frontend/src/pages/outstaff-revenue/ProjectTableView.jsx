import { Fragment, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ArrowLeft, ExternalLink, FileUp, History, RefreshCw } from 'lucide-react'
import { employeesApi, outsourceProjectsApi } from '../../api/client'
import { fmtDateTime } from '../../utils/dates'
import { fmt } from './format'
import AcceptAllButtons from './AcceptAllButtons'
import CellContextMenu from './CellContextMenu'
import ImportTableModal from './ImportTableModal'
import { fmtHours, parseHours, sameHours } from '../../utils/hours'

// Таблица проекта у нас: тот же вид, что вкладка клиента (пять левых полей, затем
// БМП / ОП / ФАКТ, прочие расходы, «согласовано» и строка «Итого»), но с правкой.
// Часы, ставки, ФИО и роль правятся; рубли и результат считаются сами, как формулы.

const GROUPS = [
  {
    key: 'bmp', title: 'БМП',
    cols: [
      { k: 'bmp_income_hours', label: 'Доход (ч)', input: true },
      { k: 'bmp_income_rub', label: 'Доход (руб.)' },
      { k: 'bmp_expense_hours', label: 'Расход (ч)', input: true },
      { k: 'bmp_expense_rub', label: 'Расход (руб.)' },
      { k: 'bmp_result_rub', label: 'Выручка (руб.)', result: true },
    ],
  },
  {
    key: 'op', title: 'ОП',
    cols: [
      { k: 'op_income_hours', label: 'Доход (ч)', input: true },
      { k: 'op_income_rub', label: 'Доход (руб.)' },
      { k: 'op_expense_hours', label: 'Расход (ч)', input: true },
      { k: 'op_expense_rub', label: 'Расход (руб.)' },
      { k: 'op_result_rub', label: 'Выручка (руб.)', result: true },
    ],
  },
  {
    key: 'fact', title: 'ФАКТ за период',
    cols: [
      { k: 'fact_income_hours', label: 'Доход (ч)', input: true },
      { k: 'fact_income_rub', label: 'Доход без НДС' },
      { k: 'fact_expense_hours', label: 'Расход (ч)', input: true },
      { k: 'fact_expense_rub', label: 'Расход без НДС' },
      { k: 'fact_result_rub', label: 'Маржа без НДС', result: true },
    ],
  },
  { key: 'other', title: 'Прочие расходы, руб.', cols: [{ k: 'other_expenses', label: '', input: true }] },
  {
    key: 'agreed', title: 'Согласовано с заказчиком',
    cols: [
      { k: 'agreed_income_hours', label: 'Доход (ч)', input: true },
      { k: 'agreed_income_rub', label: 'Доход без НДС', input: true },
    ],
  },
]

const FIELD_LABELS = {
  person_name: 'ФИО', role: 'Роль', client_rate: 'Ставка клиента', cost_rate: 'Себес',
}

const cellBase = 'px-2 py-1.5 border-b border-gray-800/70 whitespace-nowrap text-sm'
const headCell = 'px-2 py-2 bg-gray-800 text-gray-300 text-xs font-semibold border-b border-gray-700 text-center whitespace-nowrap'

// сумма «по источнику» отличается от «Итого»: часы — с точностью до минуты, рубли — до копейки
function totalsDiffer(key, a, b) {
  if (a === undefined || a === null || b === undefined || b === null) return false
  return key.endsWith('_hours') ? Math.round(a * 60) !== Math.round(b * 60) : Math.abs(a - b) >= 0.01
}

// есть ли хоть одна колонка, где сумма «по источнику» не равна «Итого»: если нет — строку не показываем
function hasTotalsDiff(alt, totals) {
  return GROUPS.some((g) => g.cols.some((c) => totalsDiffer(c.k, alt[c.k], totals[c.k])))
}

function parseInput(text) {
  const t = text.replace(/\s/g, '').replace(',', '.')
  if (t === '') return null
  const n = Number(t)
  return Number.isFinite(n) ? n : undefined
}

// Редактируемая ячейка (число или текст). Сохраняет по уходу фокуса / Enter.
function EditCell({ value, type = 'number', edited, discrepancy, onCommit, onResolve, onContextMenu, align = 'right', width = 'w-24' }) {
  const [draft, setDraft] = useState(null)
  const shown = draft ?? (value === null || value === undefined ? '' : type === 'hours' ? fmtHours(value) : String(value))

  const commit = () => {
    if (draft === null) return
    const next = type === 'hours' ? parseHours(draft) : type === 'number' ? parseInput(draft) : draft.trim() || null
    setDraft(null)
    if (next === undefined) return // не число — не сохраняем
    const same = type === 'hours' ? sameHours(value, next) : (value ?? null) === next
    if (!same) onCommit(next)
  }

  const tone = discrepancy
    ? 'bg-amber-500/15 border-amber-500/60'
    : edited
      ? 'bg-blue-500/10 border-blue-500/40'
      : 'bg-transparent border-transparent hover:border-gray-700'

  return (
    <div className="relative" onContextMenu={onContextMenu}>
      <input
        value={shown}
        inputMode={type === 'number' ? 'decimal' : 'text'}
        placeholder={type === 'hours' ? 'ч:мм' : undefined}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === 'Enter') e.currentTarget.blur()
          if (e.key === 'Escape') setDraft(null)
        }}
        title={
          discrepancy
            ? `В таблице другое значение: ${discrepancy.sheet ?? '—'}`
            : edited
              ? 'Изменено у нас, таблицей не перезаписывается'
              : undefined
        }
        className={`${width} px-1.5 py-1 rounded border text-sm text-gray-100 focus:outline-none focus:border-blue-500 ${
          align === 'right' ? 'text-right' : 'text-left'
        } ${tone}`}
      />
      {discrepancy && (
        <button
          type="button"
          onClick={onResolve}
          title="Расхождение с таблицей — разобрать"
          className="absolute -top-1 -right-1 text-amber-400 bg-gray-900 rounded-full"
        >
          <AlertTriangle size={12} />
        </button>
      )}
    </div>
  )
}

// Привязка строки к сотруднику: его часы из Jira по проекту идут в «Факт → Расход (ч)».
function EmployeeSelect({ row, employees, onChange }) {
  const linked = row.employee_id ?? ''
  return (
    <select
      value={linked}
      onChange={(e) => onChange(e.target.value || null)}
      title={
        row.employee_id
          ? row.employee_link_source === 'auto'
            ? 'Привязан автоматически по ФИО'
            : 'Привязан вручную'
          : 'Не привязан: часы из Jira не подставляются'
      }
      className={`w-48 bg-transparent border rounded px-1 py-1 text-xs focus:outline-none focus:border-blue-500 ${
        row.employee_id ? 'border-gray-700 text-gray-200' : 'border-amber-600/50 text-amber-300'
      }`}
    >
      {/* у select прозрачный фон и цвет текста строки: без явных цветов список раскрывается светлым с жёлтыми буквами */}
      <option value="" className="bg-gray-900 text-gray-100">— не привязан к сотруднику</option>
      {employees.map((e) => (
        <option key={e.id} value={e.id} className="bg-gray-900 text-gray-100">
          {e.full_name}{e.is_active ? '' : ' (неактивен)'}
        </option>
      ))}
    </select>
  )
}

// Подсказка про часы из Jira под ячейкой «Расход (ч)»: заполнить / совпало / принять.
function JiraHint({ row, onAccept }) {
  const s = row.jira_suggestion
  if (!s) return null
  if (s.kind === 'same') {
    return <div className="text-[10px] leading-tight text-emerald-500/80 text-right">= Jira</div>
  }
  return (
    <button
      type="button"
      onClick={() => onAccept(s.value)}
      title={s.kind === 'fill' ? 'Подставить часы из Jira' : 'Заменить значение часами из Jira'}
      className="block w-full text-right text-[10px] leading-tight text-sky-400 hover:text-sky-300 whitespace-nowrap"
    >
      Jira: {fmtHours(s.value)} {s.kind === 'fill' ? '· подставить' : '· принять'}
    </button>
  )
}

// Подсказка про ставку закупки из карточки разработчика в Jira под ячейкой «Себес».
function RateHint({ row, onAccept }) {
  const s = row.jira_rate_suggestion
  if (!s && row.jira_rate_info) {
    return (
      <div
        className="text-[10px] leading-tight text-gray-500 text-right whitespace-nowrap"
        title={`В карточке «Сотрудник» ${row.jira_rate_info.issue_key} ставка месячная; в ₽/ч она не пересчитывается (не известна норма часов)`}
      >
        Jira: {fmt(row.jira_rate_info.amount)} ₽/мес
      </div>
    )
  }
  if (!s) return null
  if (s.kind === 'same') {
    return <div className="text-[10px] leading-tight text-emerald-500/80 text-right">= Jira</div>
  }
  return (
    <button
      type="button"
      onClick={() => onAccept(s.value)}
      title={`Ставка из карточки разработчика ${row.jira_rate_issue || ''} (Cost By Contract)`}
      className="block w-full text-right text-[10px] leading-tight text-sky-400 hover:text-sky-300 whitespace-nowrap"
    >
      Jira: {fmt(s.value)} {s.kind === 'fill' ? '· подставить' : '· принять'}
    </button>
  )
}

function ResolveCard({ row, field, discrepancy, onClose }) {
  const queryClient = useQueryClient()
  const mutation = useMutation({
    mutationFn: ({ keepMine }) => outsourceProjectsApi.resolve(row.id, field, keepMine).then((r) => r.data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['project-table'] })
      onClose()
    },
  })
  const label = FIELD_LABELS[field] || field
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50" onClick={onClose}>
      <div className="bg-gray-900 border border-gray-700 rounded-xl p-5 w-[24rem]" onClick={(e) => e.stopPropagation()}>
        <h3 className="font-semibold text-white mb-1">Расхождение с таблицей</h3>
        <p className="text-xs text-gray-500 mb-4">
          {row.person_name || 'Без ФИО'} · {label}
        </p>
        <div className="grid grid-cols-2 gap-3 mb-4 text-sm">
          <div className="p-3 rounded-lg bg-blue-500/10 border border-blue-500/30">
            <div className="text-xs text-gray-400">У нас</div>
            <div className="text-gray-100 font-medium">{discrepancy.mine ?? '—'}</div>
          </div>
          <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/30">
            <div className="text-xs text-gray-400">В таблице</div>
            <div className="text-gray-100 font-medium">{discrepancy.sheet ?? '—'}</div>
          </div>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => mutation.mutate({ keepMine: false })}
            disabled={mutation.isPending}
            className="flex-1 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-sm"
          >
            Принять из таблицы
          </button>
          <button
            onClick={() => mutation.mutate({ keepMine: true })}
            disabled={mutation.isPending}
            className="flex-1 py-2 bg-gray-700 hover:bg-gray-600 disabled:opacity-50 text-gray-200 rounded-lg text-sm"
          >
            Оставить моё
          </button>
        </div>
        {mutation.isError && <p className="mt-3 text-xs text-red-400">Не удалось сохранить, попробуйте ещё раз.</p>}
      </div>
    </div>
  )
}

function RowHistoryModal({ row, onClose }) {
  const { data, isLoading } = useQuery({
    queryKey: ['project-row-history', row.id],
    queryFn: () => outsourceProjectsApi.history(row.id).then((r) => r.data),
  })
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50" onClick={onClose}>
      <div className="bg-gray-900 border border-gray-700 rounded-xl p-5 w-[30rem] max-h-[70vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <h3 className="font-semibold text-white mb-1">История левых колонок</h3>
        <p className="text-xs text-gray-500 mb-4">{row.person_name || 'Без ФИО'} · {row.period_label || 'без периода'}</p>
        {isLoading ? (
          <p className="text-sm text-gray-500">Загрузка...</p>
        ) : !data?.length ? (
          <p className="text-sm text-gray-500">Изменений ФИО, роли и ставок пока нет.</p>
        ) : (
          <ul className="space-y-2">
            {data.map((h, i) => (
              <li key={i} className="p-3 rounded-lg border border-gray-800 text-sm">
                <div className="flex items-center justify-between text-xs text-gray-500 mb-1">
                  <span>{fmtDateTime(h.changed_at)}</span>
                  <span>{h.changed_by === 'sync' ? 'синхронизация' : h.changed_by}</span>
                </div>
                <span className="text-gray-400">{FIELD_LABELS[h.field] || h.field}: </span>
                <span className="text-gray-500 line-through">{h.old_value ?? '—'}</span>
                <span className="text-gray-300"> → {h.new_value ?? '—'}</span>
              </li>
            ))}
          </ul>
        )}
        <button onClick={onClose} className="w-full mt-4 py-2 bg-gray-700 text-gray-300 rounded-lg text-sm">
          Закрыть
        </button>
      </div>
    </div>
  )
}

// Таблица проекта — отдельная страница (раньше всплывающее окно): /revenue/outsource/:gid
export default function ProjectTableView({ tab, openUrl, onClose, initialLabel = null, initialMonth = null }) {
  const queryClient = useQueryClient()
  const [periodLabel, setPeriodLabel] = useState(initialLabel)
  const [resolving, setResolving] = useState(null) // { row, field }
  const [historyRow, setHistoryRow] = useState(null)
  const [importOpen, setImportOpen] = useState(false)
  const [menu, setMenu] = useState(null) // контекстное меню ячейки: { x, y, row, field }

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['project-table', tab.gid, periodLabel, periodLabel === null ? initialMonth : null],
    queryFn: () => outsourceProjectsApi.table(tab.gid, periodLabel, periodLabel === null ? initialMonth : null).then((r) => r.data),
    retry: false,
  })

  const { data: employees } = useQuery({
    queryKey: ['employees', 'with-inactive'],
    queryFn: () => employeesApi.list(true).then((r) => r.data),
    staleTime: 5 * 60 * 1000,
  })

  const link = useMutation({
    mutationFn: ({ id, employeeId }) => outsourceProjectsApi.setEmployee(id, employeeId).then((r) => r.data),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['project-table', tab.gid] }),
  })

  const applyJira = useMutation({
    mutationFn: () => outsourceProjectsApi.applyJiraHours(tab.gid).then((r) => r.data),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['project-table', tab.gid] }),
  })

  const patch = useMutation({
    mutationFn: ({ id, changes }) => outsourceProjectsApi.patchRow(id, changes).then((r) => r.data),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['project-table', tab.gid] }),
  })

  const takeSheet = useMutation({
    mutationFn: ({ id, field }) => outsourceProjectsApi.resolve(id, field, false).then((r) => r.data),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['project-table', tab.gid] }),
  })
  const openMenu = (e, row, field) => {
    e.preventDefault()
    setMenu({ x: e.clientX, y: e.clientY, row, field })
  }

  const notSynced = isError && error?.response?.status === 404
  const rows = data?.rows ?? []
  const save = (row, field, value) => patch.mutate({ id: row.id, changes: { [field]: value } })

  return (
    <div className="p-6">
      <button onClick={onClose} className="flex items-center gap-1 text-sm text-gray-500 hover:text-gray-300 mb-4">
        <ArrowLeft size={14} />К аутсорсу
      </button>
      <div className="bg-gray-900 rounded-xl border border-gray-800 w-full flex flex-col">
        <div className="flex items-center justify-between gap-4 px-5 py-4 border-b border-gray-800">
          <div className="min-w-0">
            <h2 className="font-bold text-white truncate">{tab.title}</h2>
            <p className="text-xs text-gray-500">
              Таблица проекта
              {data?.last_synced_at ? ` · из таблицы ${fmtDateTime(data.last_synced_at)}` : ''}
              {patch.isPending ? ' · сохраняю…' : ''}
            </p>
            {data?.jira && (
              <p className="text-xs text-sky-400 mt-0.5">
                Часы в Jira ({data.jira.project_keys.join(', ')}) за{' '}
                {data.jira.period ? new Date(data.jira.period).toLocaleDateString('ru-RU', { month: 'long', year: 'numeric' }) : 'период не определён'}:{' '}
                {data.jira.total_hours === null ? 'нет данных' : fmtHours(data.jira.total_hours)}
              </p>
            )}
          </div>
          <div className="flex items-center gap-2 flex-shrink-0">
            {data?.jira && (
              <button
                onClick={() => applyJira.mutate()}
                disabled={applyJira.isPending}
                title="Подтянуть из Jira часы и ставки в пустые ячейки, добавить месяцы и людей, которых нет в таблице, обновить часы строк из Jira"
                className="flex items-center gap-1.5 px-3 py-2 bg-gray-800 hover:bg-gray-700 disabled:opacity-50 text-gray-200 rounded-lg text-sm"
              >
                <RefreshCw size={14} className={applyJira.isPending ? 'animate-spin' : ''} />
                Обновить из Jira
              </button>
            )}
            {data?.period_labels?.length > 0 && (
              <select
                value={data.period_label ?? ''}
                onChange={(e) => setPeriodLabel(e.target.value)}
                className="bg-gray-800 border border-gray-700 rounded-lg px-2 py-2 text-sm text-gray-100"
                title="Период (блок месяца в таблице)"
              >
                {data.period_labels.map((l) => (
                  <option key={l} value={l}>{l || 'Без периода'}</option>
                ))}
              </select>
            )}
            <button
              onClick={() => setImportOpen(true)}
              title="Загрузить таблицу проекта из Google Таблицы по ссылке или из файла .xlsx / .csv"
              className="flex items-center gap-1.5 px-3 py-2 bg-gray-800 hover:bg-gray-700 text-gray-200 rounded-lg text-sm"
            >
              <FileUp size={14} />
              Импорт из таблицы
            </button>
            <a
              href={openUrl}
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-1.5 px-3 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm"
            >
              <ExternalLink size={14} />
              Показать в таблице
            </a>
          </div>
        </div>

        {data && data.month_found === false && periodLabel === null && (
          <div className="px-5 py-2 border-b border-amber-700/40 bg-amber-900/20 text-sm text-amber-300">
            За выбранный месяц в этом проекте данных нет — показан блок «{data.period_label || 'без периода'}». Месяц можно выбрать справа.
          </div>
        )}
        <div className="px-5 py-3 border-b border-gray-800">
          <AcceptAllButtons tabGid={tab.gid} periodLabel={data?.period_label ?? null} />
        </div>

        <div className="overflow-auto max-h-[calc(100vh-15rem)]">
          {isLoading ? (
            <p className="p-6 text-sm text-gray-500">Загрузка...</p>
          ) : notSynced ? (
            <div className="p-6 text-sm text-gray-400 space-y-2">
              <p>Таблица этого проекта ещё не синхронизирована.</p>
              <p className="text-gray-500">
                Нажмите «Синхронизировать» в разделе «Аутсорс», затем откройте проект снова.
              </p>
            </div>
          ) : isError ? (
            <p className="p-6 text-sm text-red-400">
              {error?.response?.data?.detail || 'Не удалось загрузить таблицу проекта.'}
            </p>
          ) : (
            <table className="border-collapse text-sm">
              <thead className="sticky top-0 z-10">
                <tr>
                  <th rowSpan={2} className={`${headCell} min-w-[13rem] sticky left-0 z-20`} title="Сотрудник платформы: его часы и ставка идут из Jira">Сотрудник</th>
                  <th rowSpan={2} className={`${headCell} min-w-[7rem]`}>Роль</th>
                  <th colSpan={2} className={headCell}>Ставки, руб.</th>
                  {GROUPS.map((g) => (
                    <th key={g.key} colSpan={g.cols.length} className={`${headCell} border-l border-gray-700`}>
                      {g.title}
                    </th>
                  ))}
                  <th rowSpan={2} className={headCell}></th>
                </tr>
                <tr>
                  <th className={headCell}>Клиент без НДС</th>
                  <th className={headCell}>Себес без НДС</th>
                  {GROUPS.map((g) =>
                    g.cols.map((c, i) => (
                      <th key={c.k} className={`${headCell} ${i === 0 ? 'border-l border-gray-700' : ''}`}>
                        {c.label || ' '}
                      </th>
                    )),
                  )}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const d = row.discrepancies || {}
                  const edited = new Set(row.edited_fields)
                  const textCell = (field, width) => (
                    <EditCell
                      type="text"
                      align="left"
                      width={width}
                      value={row[field]}
                      edited={edited.has(field)}
                      discrepancy={d[field]}
                      onCommit={(v) => save(row, field, v)}
                      onResolve={() => setResolving({ row, field, discrepancy: d[field] })}
                      onContextMenu={(e) => openMenu(e, row, field)}
                    />
                  )
                  const numCell = (field) => (
                    <EditCell
                      type={field.endsWith('_hours') ? 'hours' : 'number'}
                      value={row.values[field]}
                      edited={edited.has(field)}
                      discrepancy={d[field]}
                      onCommit={(v) => save(row, field, v)}
                      onResolve={() => setResolving({ row, field, discrepancy: d[field] })}
                      onContextMenu={(e) => openMenu(e, row, field)}
                    />
                  )
                  return (
                    <tr key={row.id} className={`hover:bg-gray-800/40 ${row.missing_in_sheet ? 'opacity-60' : ''}`}>
                      <td className={`${cellBase} sticky left-0 bg-gray-900`}>
                        {!row.employee_id && textCell('person_name', 'w-48')}
                        <EmployeeSelect
                          row={row}
                          employees={employees ?? []}
                          onChange={(employeeId) => link.mutate({ id: row.id, employeeId })}
                        />
                        {row.source === 'import' && (
                          <span className="block text-[10px] leading-none text-violet-300" title="Строка загружена импортом из файла или по ссылке; обычная синхронизация её не трогает">
                            импорт
                          </span>
                        )}
                        {row.source === 'jira' && (
                          <span className="block text-[10px] leading-none text-sky-400" title="Строка создана из Jira: в таблице бухгалтера её нет, часы обновляются из Jira">
                            из Jira
                          </span>
                        )}
                        {row.employee_id && row.person_name && row.person_name !== row.employee_name && (
                          <span className="block text-[10px] leading-tight text-gray-500" title="Так человек записан в таблице бухгалтера">
                            в таблице: {row.person_name}
                          </span>
                        )}
                      </td>
                      <td className={cellBase}>{textCell('role', 'w-28')}</td>
                      <td className={cellBase}>{numCell('client_rate')}</td>
                      <td className={cellBase}>
                        {numCell('cost_rate')}
                        <RateHint row={row} onAccept={(v) => save(row, 'cost_rate', v)} />
                      </td>
                      {GROUPS.map((g) => (
                        <Fragment key={g.key}>
                          {g.cols.map((c, i) => (
                            <td
                              key={c.k}
                              className={`${cellBase} text-right ${i === 0 ? 'border-l border-gray-800' : ''}`}
                            >
                              {c.input ? (
                                c.k === 'fact_expense_hours' ? (
                                  <div>
                                    {numCell(c.k)}
                                    <JiraHint row={row} onAccept={(v) => save(row, c.k, v)} />
                                  </div>
                                ) : (
                                  numCell(c.k)
                                )
                              ) : (
                                <span
                                  className={`${c.result ? 'font-medium' : 'text-gray-400'} ${
                                    c.result && row.computed[c.k] < 0 ? 'text-red-400' : c.result ? 'text-gray-100' : ''
                                  }`}
                                >
                                  {row.computed[c.k] === null || row.computed[c.k] === undefined ? '—' : fmt(row.computed[c.k])}
                                </span>
                              )}
                            </td>
                          ))}
                        </Fragment>
                      ))}
                      <td className={cellBase}>
                        <button
                          onClick={() => setHistoryRow(row)}
                          title="История ФИО, роли и ставок"
                          className="p-1 rounded text-gray-500 hover:text-gray-200 hover:bg-gray-800"
                        >
                          <History size={14} />
                        </button>
                      </td>
                    </tr>
                  )
                })}
                {data && (
                  <tr className="bg-gray-800/60 font-semibold">
                    <td className={`${cellBase} sticky left-0 bg-gray-800`}>Итого</td>
                    <td className={cellBase}></td>
                    <td className={cellBase}></td>
                    <td className={cellBase}></td>
                    {GROUPS.map((g) =>
                      g.cols.map((c, i) => (
                        <td key={c.k} className={`${cellBase} text-right ${i === 0 ? 'border-l border-gray-800' : ''}`}>
                          <span className={c.result && data.totals[c.k] < 0 ? 'text-red-400' : 'text-gray-100'}>
                            {c.k.endsWith('_hours') ? fmtHours(data.totals[c.k]) : fmt(data.totals[c.k])}
                          </span>
                        </td>
                      )),
                    )}
                    <td className={cellBase}></td>
                  </tr>
                )}
                {data && [['sheet_totals', 'если из таблицы'], ['jira_totals', 'если из Jira']].map(([key, label]) =>
                  data[key] && hasTotalsDiff(data[key], data.totals) ? (
                    <tr key={key} className="bg-gray-800/30 text-xs">
                      <td className={`${cellBase} sticky left-0 bg-gray-800/90 text-gray-400`} title="Итого, если принять значения этого источника: сверка таблицы в целом">
                        Итого {label}
                      </td>
                      <td className={cellBase}></td>
                      <td className={cellBase}></td>
                      <td className={cellBase}></td>
                      {GROUPS.map((g) =>
                        g.cols.map((c, i) => {
                          const value = data[key][c.k]
                          const diff = totalsDiffer(c.k, value, data.totals[c.k])
                          return (
                            <td key={c.k} className={`${cellBase} text-right ${i === 0 ? 'border-l border-gray-800' : ''}`}>
                              <span
                                className={diff ? 'px-1 rounded bg-amber-500/20 text-amber-300' : 'text-gray-500'}
                                title={diff ? `Отличается от «Итого»: ${c.k.endsWith('_hours') ? fmtHours(data.totals[c.k]) : fmt(data.totals[c.k])}` : undefined}
                              >
                                {c.k.endsWith('_hours') ? fmtHours(value) : fmt(value)}
                              </span>
                            </td>
                          )
                        }),
                      )}
                      <td className={cellBase}></td>
                    </tr>
                  ) : null,
                )}
              </tbody>
            </table>
          )}
        </div>

        {data && (
          <p className="px-5 py-2 border-t border-gray-800 text-xs text-gray-500">
            Рубли и результат считаются сами: доход = часы × ставка клиента, расход = часы × себес. Правая кнопка мыши на ячейке — взять значение из таблицы или Jira, обнулить, открыть источник. Синим отмечено
            изменённое у нас; строки «Итого если из таблицы / из Jira» появляются, только если сумма при значениях источника где-то не равна «Итого» (янтарным — где именно): синхронизация такие значения не перезаписывает, а показывает расхождение. «Расход (ч)» —
            то, что реально отработано в Jira; «Доход (ч)» — сколько продано, его ведёт менеджер.
          </p>
        )}
      </div>

      {resolving && (
        <ResolveCard
          row={resolving.row}
          field={resolving.field}
          discrepancy={resolving.discrepancy}
          onClose={() => setResolving(null)}
        />
      )}
      {historyRow && <RowHistoryModal row={historyRow} onClose={() => setHistoryRow(null)} />}
      {importOpen && <ImportTableModal tabGid={tab.gid} tabTitle={tab.title} onClose={() => setImportOpen(false)} />}
      {menu && (
        <CellContextMenu
          menu={menu}
          jira={data?.jira}
          employeeEmail={(employees ?? []).find((e) => e.id === menu.row.employee_id)?.email}
          openUrl={openUrl}
          onClose={() => setMenu(null)}
          onTakeSheet={(row, field) => takeSheet.mutate({ id: row.id, field })}
          onTakeJira={(row, field, value) => save(row, field, value)}
          onZero={(row, field, isText) => save(row, field, isText ? null : 0)}
        />
      )}
    </div>
  )
}

import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { FileUp, Link2, X } from 'lucide-react'
import { outsourceProjectsApi } from '../../api/client'

// Импорт таблицы проекта по ссылке на Google Таблицу или из файла (.xlsx / .csv): сначала «Проверить»
// (ничего не записывается), затем «Загрузить». Загруженные строки помечены «импорт» и обычным синком не трогаются.
export default function ImportTableModal({ tabGid, tabTitle, onClose }) {
  const queryClient = useQueryClient()
  const [mode, setMode] = useState('url') // url | file
  const [url, setUrl] = useState('')
  const [file, setFile] = useState(null)
  const [sheet, setSheet] = useState('')
  const [preview, setPreview] = useState(null)

  const build = (dryRun) => {
    const form = new FormData()
    if (mode === 'url') form.append('url', url.trim())
    else if (file) form.append('file', file)
    if (sheet.trim()) form.append('sheet', sheet.trim())
    form.append('dry_run', dryRun ? 'true' : 'false')
    return form
  }
  const run = useMutation({
    mutationFn: (dryRun) => outsourceProjectsApi.importTable(tabGid, build(dryRun)).then((r) => r.data),
    onSuccess: (data) => {
      setPreview(data)
      if (!data.dry_run) {
        queryClient.invalidateQueries({ queryKey: ['project-table'] })
        queryClient.invalidateQueries({ queryKey: ['outsource-journal'] })
        queryClient.invalidateQueries({ queryKey: ['outsource-project-summary'] })
        queryClient.invalidateQueries({ queryKey: ['outsource-project-months'] })
      }
    },
  })
  const error = run.isError ? run.error?.response?.data?.detail || 'Не удалось выполнить импорт' : null
  const ready = mode === 'url' ? url.trim().length > 0 : !!file
  const changeSource = (fn) => (v) => {
    fn(v)
    setPreview(null)
    run.reset()
  }

  const tab = (key, label, Icon) => (
    <button
      onClick={() => changeSource(setMode)(key)}
      className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm ${mode === key ? 'bg-blue-600 text-white' : 'text-gray-400 hover:text-gray-200'}`}
    >
      <Icon size={14} />
      {label}
    </button>
  )
  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4" onClick={onClose}>
      <div className="bg-gray-900 rounded-xl border border-gray-700 w-full max-w-lg max-h-[90vh] overflow-y-auto p-5" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3 mb-4">
          <div>
            <h2 className="font-bold text-white">Импорт таблицы</h2>
            <p className="text-xs text-gray-500">В проект «{tabTitle}»</p>
          </div>
          <button onClick={onClose} className="p-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-300">
            <X size={14} />
          </button>
        </div>

        <div className="inline-flex p-1 bg-gray-800 rounded-xl mb-3">
          {tab('url', 'Ссылка Google Таблицы', Link2)}
          {tab('file', 'Файл .xlsx / .csv', FileUp)}
        </div>

        {mode === 'url' ? (
          <div>
            <input
              value={url}
              onChange={(e) => changeSource(setUrl)(e.target.value)}
              placeholder="https://docs.google.com/spreadsheets/d/…"
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100"
            />
            <p className="text-xs text-gray-500 mt-1.5">
              Таблица должна быть открыта на чтение для сервисного аккаунта Google (из настроек синхронизации).
              Если в ссылке есть вкладка (gid), берётся она.
            </p>
          </div>
        ) : (
          <div>
            <input
              type="file"
              accept=".xlsx,.xlsm,.csv,.txt"
              onChange={(e) => changeSource(setFile)(e.target.files?.[0] ?? null)}
              className="block w-full text-sm text-gray-300 file:mr-3 file:px-3 file:py-2 file:rounded-lg file:border-0 file:bg-gray-700 file:text-gray-100 hover:file:bg-gray-600"
            />
            <p className="text-xs text-gray-500 mt-1.5">До 5 МБ. CSV — с разделителем «;» или «,».</p>
          </div>
        )}

        <label className="block text-xs text-gray-500 mt-3 mb-1">Вкладка (если в файле их несколько) — необязательно</label>
        <input
          value={sheet}
          onChange={(e) => changeSource(setSheet)(e.target.value)}
          className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100"
        />

        <p className="text-xs text-gray-500 mt-3">
          Формат — как вкладка клиента в «Бюджете Аутсорса»: шапка с «ФИО» и блоками БМП / ОП / ФАКТ. Остальные строки проекта
          не меняются; ваши правки не затираются, а показываются как расхождения.
        </p>

        {error && <p className="text-sm text-red-400 mt-3">{String(error)}</p>}
        {preview && (
          <div className={`mt-3 p-3 rounded-lg text-sm border ${preview.dry_run ? 'bg-sky-900/20 border-sky-700/40 text-sky-200' : 'bg-emerald-900/20 border-emerald-700/40 text-emerald-200'}`}>
            <div className="font-medium">
              {preview.dry_run ? 'Проверка:' : 'Загружено:'} вкладка «{preview.sheet}», строк {preview.rows}
              {preview.periods?.length ? ` · месяцы: ${preview.periods.join(', ')}` : ''}
            </div>
            <div className="text-xs mt-1">
              новых {preview.inserted} · обновится {preview.updated} · без изменений {preview.unchanged}
              {preview.conflicts ? ` · расхождений с вашими правками ${preview.conflicts}` : ''}
            </div>
          </div>
        )}

        <div className="flex items-center justify-end gap-2 mt-5">
          <button onClick={onClose} className="px-3 py-2 bg-gray-800 hover:bg-gray-700 text-gray-300 rounded-lg text-sm">
            {preview && !preview.dry_run ? 'Закрыть' : 'Отмена'}
          </button>
          <button
            onClick={() => run.mutate(true)}
            disabled={!ready || run.isPending}
            className="px-3 py-2 bg-gray-700 hover:bg-gray-600 disabled:opacity-50 text-gray-100 rounded-lg text-sm"
          >
            Проверить
          </button>
          <button
            onClick={() => run.mutate(false)}
            disabled={!ready || run.isPending || !preview?.dry_run}
            title={preview?.dry_run ? undefined : 'Сначала нажмите «Проверить»'}
            className="px-3 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-sm"
          >
            Загрузить
          </button>
        </div>
      </div>
    </div>
  )
}

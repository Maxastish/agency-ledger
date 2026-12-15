import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { CheckCheck } from 'lucide-react'
import { outsourceProjectsApi } from '../../api/client'

// «Принять все расхождения»: перезаписать значения из таблицы бухгалтера или из Jira. Если в одном
// месте пусто — берётся из того, где не пусто. Перед применением показываем, сколько ячеек изменится.
export default function AcceptAllButtons({ tabGid = null, periodLabel = null }) {
  const queryClient = useQueryClient()
  const [message, setMessage] = useState(null)

  const run = useMutation({
    mutationFn: async (prefer) => {
      const scope = { prefer, tab_gid: tabGid, period_label: periodLabel }
      const preview = (await outsourceProjectsApi.acceptAll({ ...scope, dry_run: true })).data
      if (!preview.cells) return { preview, applied: null }
      const where = tabGid !== null ? 'в этой таблице' : 'во всех проектах'
      const text =
        `Принять расхождения ${where}: ${preview.cells} яч. в ${preview.rows} строках ` +
        `(из таблицы: ${preview.from_sheet}, из Jira: ${preview.from_jira}).\n` +
        `Значения заменятся на данные ${prefer === 'sheet' ? 'таблицы' : 'Jira'}; где там пусто — возьмутся из другого источника.`
      if (!window.confirm(text)) return { preview, applied: false }
      return { preview, applied: (await outsourceProjectsApi.acceptAll(scope)).data }
    },
    onSuccess: ({ preview, applied }) => {
      if (!preview.cells) setMessage('Расхождений нет')
      else if (applied) setMessage(`Принято: ${applied.cells} яч. (таблица ${applied.from_sheet}, Jira ${applied.from_jira})`)
      else setMessage(null)
      queryClient.invalidateQueries({ queryKey: ['project-table'] })
      queryClient.invalidateQueries({ queryKey: ['outsource-journal'] })
      queryClient.invalidateQueries({ queryKey: ['outsource-project-summary'] })
    },
    onError: () => setMessage('Не удалось принять расхождения'),
  })

  const btn =
    'flex items-center gap-1.5 px-3 py-2 bg-gray-800 hover:bg-gray-700 disabled:opacity-50 text-gray-200 rounded-lg text-sm'
  return (
    <div className="flex items-center gap-2 flex-wrap">
      <button
        onClick={() => run.mutate('sheet')}
        disabled={run.isPending}
        className={btn}
        title="Перезаписать расхождения значениями из таблицы бухгалтера; где в таблице пусто — взять из Jira"
      >
        <CheckCheck size={14} />
        Принять всё из таблицы
      </button>
      <button
        onClick={() => run.mutate('jira')}
        disabled={run.isPending}
        className={btn}
        title="Перезаписать часы и себес значениями из Jira; где в Jira пусто — взять из таблицы"
      >
        <CheckCheck size={14} />
        Принять всё из Jira
      </button>
      {message && <span className="text-xs text-gray-400">{message}</span>}
    </div>
  )
}

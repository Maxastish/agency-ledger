import { useQuery } from '@tanstack/react-query'
import { Download, FileSpreadsheet } from 'lucide-react'
import { statementsApi } from '../../api/client'
import { fmtHours } from '../../utils/hours'
import { usePersistedState } from '../../utils/persisted'
import MonthPicker from '../../components/MonthPicker'
import StatementsTabs from './StatementsTabs'
import { downloadEmployeeTimesheet, filenameFromHeaders, saveBlob } from './common'

function currentMonth() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

// Ведомость часов: сотрудники × проекты Jira за месяц. Строится на лету — часы в Jira могут меняться до закрытия месяца.
export default function HoursStatementPage() {
  const [period, setPeriod] = usePersistedState('statements.period', currentMonth())
  const { data, isLoading } = useQuery({
    queryKey: ['statement-hours', period],
    queryFn: () => statementsApi.hours(`${period}-01`).then((r) => r.data),
    enabled: !!period,
  })

  const download = async (format) => {
    const res = await statementsApi.hoursExport(`${period}-01`, format)
    saveBlob(res.data, filenameFromHeaders(res.headers, `vedomost_chasov.${format}`))
  }
  const cell = 'px-3 py-2 text-right tabular-nums whitespace-nowrap'
  const hours = (v) => (v ? fmtHours(v) : <span className="text-gray-700">—</span>)

  return (
    <div className="p-6">
      <div className="flex items-start justify-between gap-4 flex-wrap mb-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Ведомости</h1>
          <p className="text-sm text-gray-500 mt-1">Часы сотрудников по проектам Jira за месяц — для сверки и закрывающих документов.</p>
        </div>
        <MonthPicker value={period} onChange={setPeriod} />
      </div>
      <div className="flex items-center justify-between gap-3 flex-wrap mb-4">
        <StatementsTabs />
        <div className="flex items-center gap-2">
          {[['xlsx', 'Excel'], ['pdf', 'PDF'], ['csv', 'CSV']].map(([f, label]) => (
            <button
              key={f}
              onClick={() => download(f)}
              className="flex items-center gap-1.5 px-3 py-2 bg-gray-800 hover:bg-gray-700 text-gray-200 rounded-lg text-sm"
            >
              <Download size={14} />
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-x-auto">
        {isLoading ? (
          <p className="p-5 text-sm text-gray-500">Загрузка...</p>
        ) : !data?.rows.length ? (
          <p className="p-5 text-sm text-gray-500">За этот месяц часов из Jira нет.</p>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-gray-800 text-xs text-gray-500 uppercase tracking-wider">
                <th className="px-3 py-3 text-left font-medium">Сотрудник</th>
                {data.projects.map((p) => (
                  <th key={p.key} className="px-3 py-3 text-right font-medium" title={p.name || undefined}>
                    {p.key}
                    {p.name && <div className="normal-case tracking-normal text-[10px] text-gray-600">{p.name}</div>}
                  </th>
                ))}
                <th className="px-3 py-3 text-right font-medium">Всего</th>
                <th className="px-3 py-3 w-10"></th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map((r) => (
                <tr key={r.employee_id} className="border-b border-gray-800/60">
                  <td className="px-3 py-2 text-gray-100">{r.full_name}</td>
                  {data.projects.map((p) => (
                    <td key={p.key} className={`${cell} text-gray-300`}>{hours(r.projects[p.key])}</td>
                  ))}
                  <td className={`${cell} text-gray-100 font-medium`}>{fmtHours(r.total_hours)}</td>
                  <td className="px-2 py-2">
                    <button
                      onClick={() => downloadEmployeeTimesheet(r.employee_id, period)}
                      className="p-1.5 text-gray-500 hover:text-gray-200 hover:bg-gray-800 rounded-lg"
                      title="Скачать табель по проектам и дням (Excel)"
                    >
                      <FileSpreadsheet size={14} />
                    </button>
                  </td>
                </tr>
              ))}
              <tr className="bg-gray-800/50 font-semibold">
                <td className="px-3 py-3 text-gray-100">Итого · {data.rows.length}</td>
                {data.projects.map((p) => (
                  <td key={p.key} className={cell}>{fmtHours(p.total_hours)}</td>
                ))}
                <td className={`${cell} text-white`}>{fmtHours(data.total_hours)}</td>
                <td></td>
              </tr>
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

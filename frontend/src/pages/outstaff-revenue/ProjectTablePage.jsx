import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { outsourceProjectsApi, sheetsSyncApi } from '../../api/client'
import ProjectTableView from './ProjectTableView'

const SHEET_URL = import.meta.env.VITE_OUTSOURCE_SHEET_URL || 'https://docs.google.com/spreadsheets'

// Страница проекта: /revenue/outsource/:gid?label=<блок месяца> — таблица клиента с правкой.
export default function ProjectTablePage() {
  const { gid } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()

  const { data: tabs } = useQuery({
    queryKey: ['outsource-project-tabs'],
    queryFn: () => outsourceProjectsApi.tabs().then((r) => r.data),
  })
  const { data: sheetTabs } = useQuery({
    queryKey: ['outsource-budget-tabs'],
    queryFn: () => sheetsSyncApi.outsourceBudgetTabs().then((r) => r.data.tabs),
    staleTime: 10 * 60 * 1000,
  })

  const tab = tabs?.find((t) => String(t.tab_gid) === gid)
  const title = tab?.tab_title ?? sheetTabs?.find((t) => String(t.gid) === gid)?.title ?? 'Проект'
  if (!tabs) return <div className="p-6 text-sm text-gray-500">Загрузка...</div>

  return (
    <ProjectTableView
      tab={{ gid: Number(gid), title }}
      openUrl={`${SHEET_URL}/edit?gid=${gid}#gid=${gid}`}
      initialLabel={params.get('label')}
      initialMonth={params.get('month')}
      onClose={() => navigate('/revenue/outsource')}
    />
  )
}

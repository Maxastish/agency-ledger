import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, X } from 'lucide-react'
import { alertsApi } from '../api/client'
import { fmtDateTime } from '../utils/dates'

// Сбои ночной синхронизации — на любой странице у администратора, пока не исчезнут
// (следующий успешный прогон закрывает сам) или пока их не скрыли.
export default function AlertsBanner() {
  const queryClient = useQueryClient()
  const { data } = useQuery({
    queryKey: ['sync-alerts'],
    queryFn: () => alertsApi.list().then((r) => r.data),
    refetchInterval: 60 * 1000,
    staleTime: 30 * 1000,
  })
  const dismiss = useMutation({
    mutationFn: (id) => alertsApi.dismiss(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['sync-alerts'] }),
  })

  const alerts = data?.alerts ?? []
  if (!alerts.length) return null

  return (
    <div className="px-6 pt-4 space-y-2">
      {alerts.map((a) => (
        <div
          key={a.id}
          className="flex items-start gap-3 p-3 rounded-xl bg-red-900/20 border border-red-700/40 text-sm text-red-200"
        >
          <AlertTriangle size={16} className="mt-0.5 flex-shrink-0 text-red-400" />
          <div className="min-w-0 flex-1">
            <div className="font-medium">Сбой синхронизации — {a.module_label}</div>
            <div className="text-red-300/90 break-words">{a.message}</div>
            <div className="text-xs text-red-300/60 mt-1">
              с {fmtDateTime(a.first_seen_at)}, последний раз {fmtDateTime(a.last_seen_at)}
              {a.occurrences > 1 ? `, подряд: ${a.occurrences}` : ''}
              {data?.email_configured ? ' · письмо отправлено администратору' : ' · письма не настроены (SMTP)'}
            </div>
          </div>
          <button
            onClick={() => dismiss.mutate(a.id)}
            disabled={dismiss.isPending}
            title="Скрыть (вернётся при новом сбое)"
            className="p-1 rounded hover:bg-red-900/40 text-red-300"
          >
            <X size={14} />
          </button>
        </div>
      ))}
    </div>
  )
}

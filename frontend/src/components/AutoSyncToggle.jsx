import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { syncSettingsApi } from '../api/client'

// Переключатель ночной автосинхронизации модуля. По умолчанию выключен.
// Включать/выключать может только admin; остальным — показ состояния.
export default function AutoSyncToggle({ module, canEdit }) {
  const queryClient = useQueryClient()

  const { data: settings } = useQuery({
    queryKey: ['sync-settings'],
    queryFn: () => syncSettingsApi.list().then((r) => r.data),
    staleTime: 60 * 1000,
  })
  const current = settings?.find((s) => s.module === module)
  const enabled = !!current?.auto_enabled

  const mutation = useMutation({
    mutationFn: (value) => syncSettingsApi.update(module, value).then((r) => r.data),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['sync-settings'] }),
  })

  const disabled = !canEdit || mutation.isPending || !current

  return (
    <label
      className={`inline-flex items-center gap-2 text-sm ${disabled ? 'text-gray-500' : 'text-gray-300 cursor-pointer'}`}
      title={canEdit ? 'Каждую ночь обновлять модуль автоматически' : 'Включить автосинхронизацию может администратор'}
    >
      <input
        type="checkbox"
        role="switch"
        checked={enabled}
        disabled={disabled}
        onChange={(e) => mutation.mutate(e.target.checked)}
        className="accent-blue-600"
      />
      Автоматически (ночью)
      {mutation.isError && <span className="text-xs text-red-400">не удалось сохранить</span>}
    </label>
  )
}

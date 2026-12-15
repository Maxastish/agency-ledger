import { usePersistedState } from '../../utils/persisted'
import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, KeyRound, Ban, CheckCircle2, Pencil } from 'lucide-react'
import { usersApi } from '../../api/client'
import { useSort } from '../../utils/sort'
import SortableTh from '../../components/SortableTh'

const ROLE_LABELS = { admin: 'Администратор', accountant: 'Бухгалтер' }

function CreateUserModal({ onClose }) {
  const queryClient = useQueryClient()
  const [form, setForm] = useState({ email: '', full_name: '', role: 'accountant', password: '' })
  const [error, setError] = useState('')

  const mutation = useMutation({
    mutationFn: () => usersApi.create(form),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users'] })
      onClose()
    },
    onError: (e) => setError(e?.response?.data?.detail || 'Ошибка'),
  })

  const handleSubmit = (e) => {
    e.preventDefault()
    setError('')
    if (!form.email || !form.full_name) return setError('Заполните email и ФИО')
    if (form.password.length < 6) return setError('Пароль — минимум 6 символов')
    mutation.mutate()
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <form onSubmit={handleSubmit} className="bg-gray-900 rounded-xl border border-gray-700 p-6 w-96">
        <h2 className="font-bold text-white mb-4">Новый пользователь</h2>
        {error && <p className="mb-3 text-xs text-red-400">{error}</p>}

        <div className="space-y-3">
          <div>
            <label className="block text-xs text-gray-500 mb-1">Email</label>
            <input
              type="email"
              autoFocus
              value={form.email}
              onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
            />
          </div>
          <div>
            <label className="block text-xs text-gray-500 mb-1">ФИО</label>
            <input
              value={form.full_name}
              onChange={(e) => setForm((f) => ({ ...f, full_name: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
            />
          </div>
          <div>
            <label className="block text-xs text-gray-500 mb-1">Роль</label>
            <select
              value={form.role}
              onChange={(e) => setForm((f) => ({ ...f, role: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
            >
              {Object.entries(ROLE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs text-gray-500 mb-1">Пароль</label>
            <input
              type="password"
              value={form.password}
              onChange={(e) => setForm((f) => ({ ...f, password: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
            />
          </div>
        </div>

        <div className="flex gap-2 mt-5">
          <button
            type="submit"
            disabled={mutation.isPending}
            className="flex-1 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-sm"
          >
            {mutation.isPending ? '...' : 'Создать'}
          </button>
          <button type="button" onClick={onClose} className="flex-1 py-2 bg-gray-700 text-gray-300 rounded-lg text-sm">
            Отмена
          </button>
        </div>
      </form>
    </div>
  )
}

function EditUserModal({ user, onClose }) {
  const queryClient = useQueryClient()
  const [form, setForm] = useState({ full_name: user.full_name, email: user.email, role: user.role })
  const [error, setError] = useState('')

  const mutation = useMutation({
    mutationFn: () => usersApi.update(user.id, form),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users'] })
      onClose()
    },
    onError: (e) => setError(e?.response?.data?.detail || 'Ошибка'),
  })

  const handleSubmit = (e) => {
    e.preventDefault()
    setError('')
    if (!form.email || !form.full_name) return setError('Заполните email и ФИО')
    mutation.mutate()
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <form onSubmit={handleSubmit} className="bg-gray-900 rounded-xl border border-gray-700 p-6 w-96">
        <h2 className="font-bold text-white mb-4">Изменить пользователя</h2>
        {error && <p className="mb-3 text-xs text-red-400">{error}</p>}

        <div className="space-y-3">
          <div>
            <label className="block text-xs text-gray-500 mb-1">Email</label>
            <input
              type="email"
              autoFocus
              value={form.email}
              onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
            />
          </div>
          <div>
            <label className="block text-xs text-gray-500 mb-1">ФИО</label>
            <input
              value={form.full_name}
              onChange={(e) => setForm((f) => ({ ...f, full_name: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
            />
          </div>
          <div>
            <label className="block text-xs text-gray-500 mb-1">Роль</label>
            <select
              value={form.role}
              onChange={(e) => setForm((f) => ({ ...f, role: e.target.value }))}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
            >
              {Object.entries(ROLE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex gap-2 mt-5">
          <button
            type="submit"
            disabled={mutation.isPending}
            className="flex-1 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-sm"
          >
            {mutation.isPending ? '...' : 'Сохранить'}
          </button>
          <button type="button" onClick={onClose} className="flex-1 py-2 bg-gray-700 text-gray-300 rounded-lg text-sm">
            Отмена
          </button>
        </div>
      </form>
    </div>
  )
}

function ResetPasswordModal({ user, onClose }) {
  const queryClient = useQueryClient()
  const [mode, setMode] = useState('manual') // 'manual' | 'generate'
  const [password, setPassword] = useState('')
  const [temp, setTemp] = useState('')
  const [error, setError] = useState('')

  const manualMutation = useMutation({
    mutationFn: () => usersApi.update(user.id, { password }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users'] })
      onClose()
    },
    onError: (e) => setError(e?.response?.data?.detail || 'Ошибка'),
  })

  const generateMutation = useMutation({
    mutationFn: () => usersApi.resetPassword(user.id),
    onSuccess: (r) => {
      queryClient.invalidateQueries({ queryKey: ['users'] })
      setTemp(r.data.temp_password)
    },
    onError: (e) => setError(e?.response?.data?.detail || 'Ошибка'),
  })

  const submitManual = (e) => {
    e.preventDefault()
    setError('')
    if (password.length < 6) return setError('Пароль — минимум 6 символов')
    manualMutation.mutate()
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <div className="bg-gray-900 rounded-xl border border-gray-700 p-6 w-80">
        <h2 className="font-bold text-white mb-1">Сброс пароля</h2>
        <p className="text-xs text-gray-500 mb-4">{user.email}</p>

        {temp ? (
          <>
            <p className="text-xs text-gray-400 mb-2">
              Временный пароль. Передайте пользователю — пусть сменит через «Сменить пароль».
            </p>
            <div className="flex items-center gap-2 bg-gray-800 border border-gray-700 rounded-lg px-3 py-2">
              <code className="flex-1 text-sm text-green-400 break-all">{temp}</code>
              <button
                onClick={() => navigator.clipboard?.writeText(temp)}
                className="text-xs text-gray-400 hover:text-gray-100"
              >
                копировать
              </button>
            </div>
            <button
              onClick={onClose}
              className="w-full mt-4 py-2 bg-gray-700 text-gray-300 rounded-lg text-sm"
            >
              Готово
            </button>
          </>
        ) : (
          <>
            <div className="flex gap-1 mb-3 text-xs">
              {[['manual', 'Задать вручную'], ['generate', 'Сгенерировать']].map(([m, label]) => (
                <button
                  key={m}
                  onClick={() => { setMode(m); setError('') }}
                  className={`flex-1 py-1.5 rounded-lg ${
                    mode === m ? 'bg-blue-600 text-white' : 'bg-gray-800 text-gray-400'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            {error && <p className="mb-3 text-xs text-red-400">{error}</p>}

            {mode === 'manual' ? (
              <form onSubmit={submitManual}>
                <input
                  type="password"
                  autoFocus
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Новый пароль (минимум 6)"
                  className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
                />
                <div className="flex gap-2 mt-4">
                  <button
                    type="submit"
                    disabled={manualMutation.isPending}
                    className="flex-1 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-sm"
                  >
                    {manualMutation.isPending ? '...' : 'Сохранить'}
                  </button>
                  <button type="button" onClick={onClose} className="flex-1 py-2 bg-gray-700 text-gray-300 rounded-lg text-sm">
                    Отмена
                  </button>
                </div>
              </form>
            ) : (
              <div className="flex gap-2">
                <button
                  onClick={() => { setError(''); generateMutation.mutate() }}
                  disabled={generateMutation.isPending}
                  className="flex-1 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-sm"
                >
                  {generateMutation.isPending ? '...' : 'Сгенерировать'}
                </button>
                <button onClick={onClose} className="flex-1 py-2 bg-gray-700 text-gray-300 rounded-lg text-sm">
                  Отмена
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}

export default function UsersPage() {
  const queryClient = useQueryClient()
  const [showCreate, setShowCreate] = useState(false)
  const [resetTarget, setResetTarget] = useState(null)
  const [editTarget, setEditTarget] = useState(null)
  const [roleFilter, setRoleFilter] = usePersistedState('users.role', 'all') // all | admin | accountant
  const [statusFilter, setStatusFilter] = usePersistedState('users.status', 'all') // all | active | inactive

  const { data: users, isLoading } = useQuery({
    queryKey: ['users'],
    queryFn: () => usersApi.list().then((r) => r.data),
  })

  const toggleActiveMutation = useMutation({
    mutationFn: (user) => (user.is_active ? usersApi.deactivate(user.id) : usersApi.activate(user.id)),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['users'] }),
    onError: (e) => alert(e?.response?.data?.detail || 'Не удалось изменить статус'),
  })

  const filtered = useMemo(() => {
    if (!users) return users
    return users.filter((u) => {
      if (roleFilter !== 'all' && u.role !== roleFilter) return false
      if (statusFilter === 'active' && !u.is_active) return false
      if (statusFilter === 'inactive' && u.is_active) return false
      return true
    })
  }, [users, roleFilter, statusFilter])

  const { sorted, sortKey, sortDir, toggleSort } = useSort(filtered, {
    is_active: (row) => (row.is_active ? 1 : 0),
  })

  return (
    <div className="p-6">
      <div className="flex items-center justify-between mb-5">
        <h1 className="text-xl font-bold text-white">Пользователи</h1>
        <button
          onClick={() => setShowCreate(true)}
          className="flex items-center gap-1.5 px-3 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm"
        >
          <Plus size={15} />
          Добавить
        </button>
      </div>

      <div className="flex items-center gap-3 mb-4">
        <select
          value={roleFilter}
          onChange={(e) => setRoleFilter(e.target.value)}
          className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
        >
          <option value="all">Все роли</option>
          <option value="admin">Администратор</option>
          <option value="accountant">Бухгалтер</option>
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
        >
          <option value="all">Все статусы</option>
          <option value="active">Активные</option>
          <option value="inactive">Деактивированные</option>
        </select>
      </div>

      <div className="bg-gray-900 rounded-xl border border-gray-800 overflow-hidden">
        {isLoading ? (
          <div className="p-6 text-sm text-gray-500">Загрузка...</div>
        ) : !users?.length ? (
          <div className="p-6 text-sm text-gray-500">Пока нет ни одного пользователя</div>
        ) : !sorted?.length ? (
          <div className="p-6 text-sm text-gray-500">Ничего не найдено по фильтрам</div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-gray-800 text-left text-xs text-gray-500 uppercase tracking-wider">
                <SortableTh label="ФИО" sortKey="full_name" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                <SortableTh label="Email" sortKey="email" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                <SortableTh label="Роль" sortKey="role" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                <SortableTh label="Статус" sortKey="is_active" currentKey={sortKey} currentDir={sortDir} onSort={toggleSort} />
                <th className="px-4 py-3"></th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((u) => (
                <tr key={u.id} className="border-b border-gray-800/60 last:border-0">
                  <td className="px-4 py-3 text-gray-100">{u.full_name}</td>
                  <td className="px-4 py-3 text-gray-400">{u.email}</td>
                  <td className="px-4 py-3 text-gray-400">{ROLE_LABELS[u.role] || u.role}</td>
                  <td className="px-4 py-3">
                    <span
                      className={`px-2 py-0.5 rounded text-xs ${
                        u.is_active ? 'bg-green-900/30 text-green-400' : 'bg-gray-800 text-gray-500'
                      }`}
                    >
                      {u.is_active ? 'Активен' : 'Деактивирован'}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex gap-1 justify-end">
                      <button
                        onClick={() => setEditTarget(u)}
                        className="p-1.5 text-gray-500 hover:text-gray-200 hover:bg-gray-800 rounded-lg"
                        title="Изменить"
                      >
                        <Pencil size={14} />
                      </button>
                      <button
                        onClick={() => setResetTarget(u)}
                        className="p-1.5 text-gray-500 hover:text-gray-200 hover:bg-gray-800 rounded-lg"
                        title="Сменить пароль"
                      >
                        <KeyRound size={14} />
                      </button>
                      <button
                        onClick={() => toggleActiveMutation.mutate(u)}
                        className={`p-1.5 text-gray-500 hover:bg-gray-800 rounded-lg ${
                          u.is_active ? 'hover:text-red-400' : 'hover:text-green-400'
                        }`}
                        title={u.is_active ? 'Деактивировать' : 'Активировать'}
                      >
                        {u.is_active ? <Ban size={14} /> : <CheckCircle2 size={14} />}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {showCreate && <CreateUserModal onClose={() => setShowCreate(false)} />}
      {editTarget && <EditUserModal user={editTarget} onClose={() => setEditTarget(null)} />}
      {resetTarget && <ResetPasswordModal user={resetTarget} onClose={() => setResetTarget(null)} />}
    </div>
  )
}

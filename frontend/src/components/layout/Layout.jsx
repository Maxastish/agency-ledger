import { Outlet, NavLink, useLocation } from 'react-router-dom'
import { useEffect, useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { useAuthStore } from '../../store/auth'
import { authApi } from '../../api/client'
import DemoToggle from './DemoToggle'
import ScaleControl from './ScaleControl'
import AlertsBanner from '../AlertsBanner'
import { Users, Wallet, FileSpreadsheet, FileText, Settings, UserCog, LogOut, KeyRound, Clock, ChevronDown } from 'lucide-react'

const NAV = [
  { label: 'Сотрудники', icon: Users, to: '/employees', roles: ['admin', 'accountant'] },
  { label: 'Начисления', icon: Wallet, to: '/payroll', roles: ['admin', 'accountant'] },
  { label: 'Ведомости', icon: FileText, to: '/statements', roles: ['admin', 'accountant'] },
  { label: 'Часы Jira', icon: Clock, to: '/jira-hours', roles: ['admin', 'accountant'] },
  { label: 'Выручка & P&L', icon: FileSpreadsheet, to: '/revenue', roles: ['admin', 'accountant'] },
  { label: 'Настройки', icon: Settings, to: '/admin/settings', roles: ['admin', 'accountant'] },
  { label: 'Пользователи', icon: UserCog, to: '/admin/users', roles: ['admin'] },
]

const PAGE_TITLES = {
  '/employees': 'Сотрудники',
  '/payroll': 'Начисления',
  '/statements': 'Ведомости',
  '/jira-hours': 'Часы Jira',
  '/revenue': 'Выручка & P&L',
  '/admin/settings': 'Настройки',
  '/admin/users': 'Пользователи',
}

const ROLE_LABELS = {
  admin: 'Администратор',
  accountant: 'Бухгалтер',
}

function ChangePasswordModal({ onClose }) {
  const [form, setForm] = useState({ old_password: '', new_password: '', confirm: '' })
  const [error, setError] = useState('')
  const [success, setSuccess] = useState(false)

  const mutation = useMutation({
    mutationFn: () => authApi.changePassword(form.old_password, form.new_password),
    onSuccess: () => setSuccess(true),
    onError: (e) => setError(e?.response?.data?.detail || 'Ошибка'),
  })

  const handleSubmit = () => {
    setError('')
    if (!form.old_password) return setError('Введите текущий пароль')
    if (form.new_password.length < 6) return setError('Новый пароль — минимум 6 символов')
    if (form.new_password !== form.confirm) return setError('Пароли не совпадают')
    mutation.mutate()
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <div className="bg-gray-900 rounded-2xl border border-gray-700 p-6 w-80 shadow-2xl">
        <h2 className="font-bold text-white mb-4">Сменить пароль</h2>

        {success ? (
          <div className="text-center py-4">
            <div className="text-blue-400 text-sm mb-4">Пароль успешно изменён</div>
            <button onClick={onClose} className="px-4 py-2 bg-gray-700 text-gray-200 rounded-lg text-sm">
              Закрыть
            </button>
          </div>
        ) : (
          <>
            <div className="space-y-3">
              {[
                ['old_password', 'Текущий пароль'],
                ['new_password', 'Новый пароль'],
                ['confirm', 'Повторите новый пароль'],
              ].map(([key, label]) => (
                <div key={key}>
                  <label className="block text-xs text-gray-400 mb-1">{label}</label>
                  <input
                    type="password"
                    value={form[key]}
                    onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))}
                    onKeyDown={(e) => e.key === 'Enter' && handleSubmit()}
                    className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
                    autoFocus={key === 'old_password'}
                  />
                </div>
              ))}
            </div>

            {error && <p className="mt-2 text-xs text-red-400">{error}</p>}

            <div className="flex gap-2 mt-4">
              <button
                onClick={handleSubmit}
                disabled={mutation.isPending}
                className="flex-1 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-sm font-medium"
              >
                {mutation.isPending ? '...' : 'Сохранить'}
              </button>
              <button onClick={onClose} className="flex-1 py-2 bg-gray-800 hover:bg-gray-700 text-gray-300 rounded-lg text-sm">
                Отмена
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

export default function Layout() {
  const { user, role, logout } = useAuthStore()
  const location = useLocation()
  const [showChangePassword, setShowChangePassword] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef(null)

  useEffect(() => {
    const base = location.pathname.replace(/\/[^/]+$/, '')
    const label = PAGE_TITLES[location.pathname] || PAGE_TITLES[base]
    document.title = label ? `${label} — AgencyLedger` : 'AgencyLedger'
  }, [location.pathname])

  useEffect(() => {
    const onDocClick = (e) => {
      if (menuRef.current && !menuRef.current.contains(e.target)) setMenuOpen(false)
    }
    document.addEventListener('mousedown', onDocClick)
    return () => document.removeEventListener('mousedown', onDocClick)
  }, [])

  return (
    <div className="min-h-screen flex flex-col bg-gray-950 text-gray-100">
      {/* Верхний горизонтальный хедер с капсульной навигацией */}
      <header className="sticky top-0 z-30 bg-gray-900/95 backdrop-blur border-b border-gray-800">
        <div className="mx-auto max-w-[1680px] px-4 sm:px-6 h-14 flex items-center justify-between gap-4">
          <div className="flex items-center gap-5 min-w-0">
            <div className="flex items-center gap-2.5 shrink-0">
              <div className="w-8 h-8 rounded-lg bg-blue-600 text-white font-extrabold text-xs flex items-center justify-center shadow-sm tracking-tight">
                AL
              </div>
              <div className="leading-tight">
                <div className="text-sm font-bold text-white tracking-tight">AgencyLedger</div>
                <div className="text-[11px] text-gray-400">Payroll &amp; P&amp;L</div>
              </div>
            </div>

            <nav className="flex items-center gap-1 overflow-x-auto py-1">
              {NAV.map((item) => {
                if (!item.roles.includes(role)) return null
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    className={({ isActive }) =>
                      `flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium whitespace-nowrap transition-colors ${
                        isActive
                          ? 'bg-blue-600 text-white shadow-sm'
                          : 'text-gray-300 hover:text-white hover:bg-gray-800'
                      }`
                    }
                  >
                    <item.icon size={14} />
                    {item.label}
                  </NavLink>
                )
              })}
            </nav>
          </div>

          <div className="relative shrink-0" ref={menuRef}>
            <button
              type="button"
              onClick={() => setMenuOpen((v) => !v)}
              className="flex items-center gap-2 px-3 py-1.5 rounded-full bg-gray-800 hover:bg-gray-700 border border-gray-700 text-xs text-gray-200 transition-colors"
            >
              <span className="font-medium truncate max-w-[160px]">{user?.name || user?.email}</span>
              <span className="text-gray-400 hidden sm:inline">· {ROLE_LABELS[role]}</span>
              <ChevronDown size={13} className="text-gray-400" />
            </button>

            {menuOpen && (
              <div className="absolute right-0 mt-2 w-64 rounded-2xl bg-gray-900 border border-gray-700 shadow-2xl py-2 z-40">
                <div className="px-4 py-2 border-b border-gray-800 mb-1">
                  <div className="text-sm font-semibold text-white truncate">{user?.name || user?.email}</div>
                  <div className="text-xs text-gray-400">{ROLE_LABELS[role]}</div>
                </div>
                <DemoToggle isAdmin={role === 'admin'} />
                <ScaleControl />
                <div className="border-t border-gray-800 mt-1 pt-1 px-2">
                  <button
                    onClick={() => {
                      setMenuOpen(false)
                      setShowChangePassword(true)
                    }}
                    className="flex items-center gap-2 px-3 py-1.5 w-full rounded-lg text-sm text-gray-300 hover:text-white hover:bg-gray-800 transition-colors"
                  >
                    <KeyRound size={14} />
                    Сменить пароль
                  </button>
                  <button
                    onClick={logout}
                    className="mt-0.5 flex items-center gap-2 px-3 py-1.5 w-full rounded-lg text-sm text-gray-300 hover:text-red-400 hover:bg-gray-800 transition-colors"
                  >
                    <LogOut size={14} />
                    Выйти
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1">
        {role === 'admin' && <AlertsBanner />}
        <div className="mx-auto w-full max-w-[1680px]">
          <Outlet />
        </div>
      </main>

      {showChangePassword && <ChangePasswordModal onClose={() => setShowChangePassword(false)} />}
    </div>
  )
}

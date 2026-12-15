import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuthStore } from '../store/auth'

export default function LoginPage() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const { login } = useAuthStore()
  const navigate = useNavigate()

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      await login(email, password)
      navigate('/')
    } catch (err) {
      setError(err.response?.data?.detail || 'Неверный email или пароль')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen grid grid-cols-1 lg:grid-cols-12 bg-gray-950 text-gray-100">
      {/* Левая витрина продукта */}
      <div className="hidden lg:flex lg:col-span-5 bg-gradient-to-br from-blue-950 via-gray-900 to-gray-950 border-r border-gray-800 p-10 flex-col justify-between">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-blue-600 text-white font-extrabold flex items-center justify-center text-sm shadow">
            AL
          </div>
          <span className="text-lg font-bold text-white tracking-tight">AgencyLedger</span>
        </div>

        <div className="space-y-4 my-auto max-w-md">
          <span className="inline-block px-3 py-1 rounded-full bg-blue-900/50 border border-blue-700/50 text-blue-300 text-xs font-medium">
            Agency ERP · Payroll &amp; P&amp;L
          </span>
          <h1 className="text-3xl font-bold text-white leading-snug">
            Единый контур ФОТ, рабочих часов Jira и маржинальности проектов
          </h1>
          <p className="text-sm text-gray-300 leading-relaxed">
            Версионность ставок SCD-2, автоматическая сверка worklog, расчёт налогов по формам занятости и выпуск платёжных ведомостей в PDF / XLSX / CSV.
          </p>
        </div>

        <div className="grid grid-cols-2 gap-4 pt-6 border-t border-gray-800 text-xs">
          <div>
            <div className="text-blue-400 font-mono text-base font-bold">SCD-2</div>
            <div className="text-gray-400 mt-0.5">История ставок и налогов</div>
          </div>
          <div>
            <div className="text-blue-400 font-mono text-base font-bold">REST v3</div>
            <div className="text-gray-400 mt-0.5">Сверка часов и карточек Jira</div>
          </div>
        </div>
      </div>

      {/* Правая колонка входа */}
      <div className="lg:col-span-7 flex items-center justify-center p-6 sm:p-12">
        <div className="w-full max-w-sm">
          <div className="mb-8">
            <div className="lg:hidden flex items-center gap-2.5 mb-6">
              <div className="w-8 h-8 rounded-lg bg-blue-600 text-white font-extrabold flex items-center justify-center text-xs">
                AL
              </div>
              <span className="font-bold text-white">AgencyLedger</span>
            </div>
            <h2 className="text-2xl font-bold text-white">Вход в рабочее пространство</h2>
            <p className="text-gray-400 mt-1 text-sm">Введите учётные данные финансового контура</p>
          </div>

          <form onSubmit={handleSubmit} className="bg-gray-900 rounded-2xl p-6 border border-gray-800 shadow-xl">
            {error && (
              <div className="mb-4 px-3 py-2 bg-red-900/30 border border-red-800 rounded-lg text-red-400 text-sm">
                {error}
              </div>
            )}
            <div className="mb-4">
              <label className="block text-xs font-medium uppercase tracking-wider text-gray-400 mb-1.5">Email</label>
              <input
                type="text"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full bg-gray-800 border border-gray-700 rounded-xl px-3.5 py-2.5 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
                placeholder="accountant@agency.example"
                required
              />
            </div>
            <div className="mb-6">
              <label className="block text-xs font-medium uppercase tracking-wider text-gray-400 mb-1.5">Пароль</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full bg-gray-800 border border-gray-700 rounded-xl px-3.5 py-2.5 text-sm text-gray-100 focus:outline-none focus:border-blue-500"
                required
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="w-full bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-xl py-2.5 text-sm font-semibold transition-colors shadow-sm"
            >
              {loading ? 'Вход...' : 'Войти в систему →'}
            </button>
          </form>
          <p className="text-center text-xs text-gray-500 mt-4">
            Доступ выдаёт администратор системы
          </p>
        </div>
      </div>
    </div>
  )
}

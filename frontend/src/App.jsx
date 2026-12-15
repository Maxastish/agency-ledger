import { useEffect } from 'react'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useAuthStore } from './store/auth'

import Layout from './components/layout/Layout'
import ProtectedRoute from './components/layout/ProtectedRoute'

import LoginPage from './pages/LoginPage'
import EmployeesPage from './pages/employees/EmployeesPage'
import EmployeeDetailPage from './pages/employees/EmployeeDetailPage'
import PayrollPage from './pages/payroll/PayrollPage'
import StatementsPage from './pages/statements/StatementsPage'
import StatementDetailPage from './pages/statements/StatementDetailPage'
import HoursStatementPage from './pages/statements/HoursStatementPage'
import JiraHoursPage from './pages/jira-hours/JiraHoursPage'
import OutstaffRevenuePage from './pages/outstaff-revenue/OutstaffRevenuePage'
import InvoicesPage from './pages/outstaff-revenue/InvoicesPage'
import RatesPage from './pages/outstaff-revenue/RatesPage'
import ProjectTablePage from './pages/outstaff-revenue/ProjectTablePage'
import SettingsPage from './pages/admin/SettingsPage'
import UsersPage from './pages/admin/UsersPage'

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, retry: 1 } },
})

export default function App() {
  const { loadUser, isLoading } = useAuthStore()
  useEffect(() => {
    loadUser()
  }, [])

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-screen bg-gray-950">
        <div className="text-gray-400">Загрузка...</div>
      </div>
    )
  }

  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/" element={<ProtectedRoute><Layout /></ProtectedRoute>}>
            <Route index element={<Navigate to="/employees" replace />} />
            <Route path="employees" element={<EmployeesPage />} />
            <Route path="employees/:id" element={<EmployeeDetailPage />} />
            <Route path="payroll" element={<PayrollPage />} />
            <Route path="statements" element={<StatementsPage />} />
            <Route path="statements/hours" element={<HoursStatementPage />} />
            <Route path="statements/:id" element={<StatementDetailPage />} />
            <Route path="jira-hours" element={<JiraHoursPage />} />
            <Route path="revenue" element={<Navigate to="/revenue/outstaff" replace />} />
            <Route path="revenue/outstaff" element={<OutstaffRevenuePage key="specialists" section="specialists" />} />
            <Route path="revenue/outsource" element={<OutstaffRevenuePage key="clients" section="clients" />} />
            <Route path="revenue/outsource/:gid" element={<ProjectTablePage />} />
            <Route path="revenue/company-pnl" element={<OutstaffRevenuePage key="company" section="company" />} />
            <Route path="revenue/invoices" element={<InvoicesPage />} />
            <Route path="revenue/rates" element={<RatesPage />} />
            <Route path="services" element={<Navigate to="/revenue/company-pnl" replace />} />
            <Route path="outstaff-revenue" element={<Navigate to="/revenue/outstaff" replace />} />
            <Route path="admin/settings" element={<SettingsPage />} />
            <Route path="admin/users" element={<UsersPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}

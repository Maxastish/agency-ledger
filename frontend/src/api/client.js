import axios from 'axios'

const API_URL = import.meta.env.VITE_API_URL || ''

// Собственный бэкенд этого приложения — все /api/* эндпоинты, включая
// /api/auth/* (своя авторизация, JWT выдаёт этот же бэкенд — см. app/routers/auth.py).
export const api = axios.create({ baseURL: API_URL, timeout: 30000 })

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

api.interceptors.response.use(
  (res) => res,
  async (error) => {
    if (error.response?.status === 401) {
      const refreshToken = localStorage.getItem('refresh_token')
      if (refreshToken && !error.config._retry) {
        error.config._retry = true
        try {
          const { data } = await axios.post(`${API_URL}/api/auth/refresh`, { refresh_token: refreshToken })
          localStorage.setItem('access_token', data.access_token)
          error.config.headers.Authorization = `Bearer ${data.access_token}`
          return api(error.config)
        } catch {
          localStorage.clear()
          window.location.href = '/login'
        }
      } else {
        localStorage.clear()
        window.location.href = '/login'
      }
    }
    return Promise.reject(error)
  }
)

// Логин/сессия — полностью свои, без обращения к основной платформе
// (см. app/routers/auth.py на бэкенде).
export const authApi = {
  login: (email, password) => {
    const form = new FormData()
    form.append('username', email)
    form.append('password', password)
    return axios.post(`${API_URL}/api/auth/login`, form)
  },
  me: () => api.get('/api/auth/me'),
  changePassword: (old_password, new_password) => api.post('/api/auth/change-password', { old_password, new_password }),
}

export const employeesApi = {
  list: (includeInactive = false) => api.get('/api/employees/', { params: { include_inactive: includeInactive } }),
  get: (id) => api.get(`/api/employees/${id}`),
  create: (data) => api.post('/api/employees/', data),
  update: (id, data) => api.patch(`/api/employees/${id}`, data),
  deactivate: (id) => api.delete(`/api/employees/${id}`),
  activate: (id) => api.post(`/api/employees/${id}/activate`),
  setJiraLink: (id, data) => api.put(`/api/employees/${id}/jira-link`, data),
  autoLinkJira: () => api.post('/api/employees/auto-link-jira'),
}

export const employmentPeriodsApi = {
  listByEmployee: (employeeId) => api.get(`/api/employment-periods/${employeeId}`),
  create: (data) => api.post('/api/employment-periods/', data),
  update: (id, data) => api.patch(`/api/employment-periods/${id}`, data),
  remove: (id) => api.delete(`/api/employment-periods/${id}`),
}

export const taxRulesApi = {
  list: () => api.get('/api/tax-rules/'),
  create: (data) => api.post('/api/tax-rules/', data),
  update: (id, data) => api.patch(`/api/tax-rules/${id}`, data),
  remove: (id) => api.delete(`/api/tax-rules/${id}`),
}

export const payrollEntriesApi = {
  list: (period) => api.get('/api/payroll-entries/', { params: period ? { period } : {} }),
  create: (data) => api.post('/api/payroll-entries/', data),
  update: (id, data) => api.patch(`/api/payroll-entries/${id}`, data),
  remove: (id) => api.delete(`/api/payroll-entries/${id}`),
  confirm: (id) => api.post(`/api/payroll-entries/${id}/confirm`),
  unconfirm: (id) => api.post(`/api/payroll-entries/${id}/unconfirm`),
  byDepartment: (period) => api.get('/api/payroll-entries/by-department', { params: { period } }),
  exportCsv: (period) => api.get('/api/payroll-entries/export', { params: { period }, responseType: 'blob' }),
}

export const demoApi = {
  status: () => api.get('/api/demo/'),
  enable: () => api.post('/api/demo/'),
  disable: () => api.delete('/api/demo/'),
}

export const statementsApi = {
  list: (params) => api.get('/api/statements/', { params }),
  get: (id) => api.get(`/api/statements/${id}`),
  create: (data) => api.post('/api/statements/', data),
  generateAll: (period) => api.post('/api/statements/generate-all', { period }),
  refresh: (id) => api.post(`/api/statements/${id}/refresh`),
  approve: (id) => api.post(`/api/statements/${id}/approve`),
  reopen: (id) => api.post(`/api/statements/${id}/reopen`),
  pay: (id, paidDate) => api.post(`/api/statements/${id}/pay`, paidDate ? { paid_date: paidDate } : {}),
  unpay: (id) => api.post(`/api/statements/${id}/unpay`),
  setComment: (id, comment) => api.patch(`/api/statements/${id}`, { comment }),
  updateLine: (id, lineId, data) => api.patch(`/api/statements/${id}/lines/${lineId}`, data),
  updateAllLines: (id, data) => api.patch(`/api/statements/${id}/lines`, data),
  remove: (id) => api.delete(`/api/statements/${id}`),
  exportFile: (id, format) => api.get(`/api/statements/${id}/export`, { params: { format }, responseType: 'blob' }),
  hours: (period) => api.get('/api/statements/hours', { params: { period } }),
  hoursExport: (period, format) => api.get('/api/statements/hours/export', { params: { period, format }, responseType: 'blob' }),
  employeeTimesheet: (employeeId, period) =>
    api.get('/api/statements/hours/employee/export', { params: { employee_id: employeeId, period }, responseType: 'blob' }),
}

export const usersApi = {
  list: () => api.get('/api/users/'),
  create: (data) => api.post('/api/users/', data),
  update: (id, data) => api.patch(`/api/users/${id}`, data),
  deactivate: (id) => api.delete(`/api/users/${id}`),
  activate: (id) => api.post(`/api/users/${id}/activate`),
  resetPassword: (id) => api.post(`/api/users/${id}/reset-password`),
}

export const jiraSyncApi = {
  run: (since) => api.post('/api/jira-sync/run', null, { params: since ? { since } : {} }),
  status: () => api.get('/api/jira-sync/status'),
  worklogs: (employeeId, period) => api.get('/api/jira-sync/worklogs', { params: { employee_id: employeeId, period } }),
  importEmployees: () => api.post('/api/jira-sync/import-employees'),
  hoursSummary: (params = {}) => api.get('/api/jira-sync/hours-summary', { params }),
  hoursGrid: (params = {}) => api.get('/api/jira-sync/hours-grid', { params }),
  hoursLogExport: (employeeId, period) =>
    api.get('/api/jira-sync/hours-log/export', { params: { employee_id: employeeId, period }, responseType: 'blob' }),
  hoursLog: (employeeId, period) => api.get('/api/jira-sync/hours-log', { params: { employee_id: employeeId, period } }),
  backfillDaily: (periods) => api.post('/api/jira-sync/backfill-daily', { periods }),
}

export const sheetsSyncApi = {
  status: () => api.get('/api/sheets-sync/status'),
  run: (body = {}) => api.post('/api/sheets-sync/run', body),
  outstaffPnl: (params = {}) => api.get('/api/sheets-sync/outstaff-pnl', { params }),
  outstaffPnlHistory: (params) => api.get('/api/sheets-sync/outstaff-pnl/history', { params }),
  outsourceBudget: (params = {}) => api.get('/api/sheets-sync/outsource-budget', { params }),
  outsourceBudgetTabs: () => api.get('/api/sheets-sync/outsource-budget/tabs'),
  outsourceBudgetTab: (gid) => api.get('/api/sheets-sync/outsource-budget/tab', { params: { gid } }),
  outsourceBudgetHistory: (params) => api.get('/api/sheets-sync/outsource-budget/history', { params }),
  servicesBudget: (params = {}) => api.get('/api/sheets-sync/services-budget', { params }),
  servicesBudgetTabs: () => api.get('/api/sheets-sync/services-budget/tabs'),
  servicesBudgetHistory: (params) => api.get('/api/sheets-sync/services-budget/history', { params }),
  companyPnl: (params = {}) => api.get('/api/sheets-sync/company-pnl', { params }),
  companyPnlHistory: (params) => api.get('/api/sheets-sync/company-pnl/history', { params }),
  journal: (source) => api.get('/api/sheets-sync/journal', { params: { source } }),
}

export const syncSettingsApi = {
  list: () => api.get('/api/sync-settings/'),
  update: (module, autoEnabled) => api.put(`/api/sync-settings/${module}`, { auto_enabled: autoEnabled }),
}

export const outsourceProjectsApi = {
  tabs: () => api.get('/api/outsource-projects/tabs'),
  table: (gid, periodLabel, month) =>
    api.get(`/api/outsource-projects/${gid}`, {
      params: { ...(periodLabel != null ? { period_label: periodLabel } : {}), ...(month ? { period: month } : {}) },
    }),
  patchRow: (id, changes) => api.patch(`/api/outsource-projects/rows/${id}`, changes),
  resolve: (id, field, keepMine) => api.post(`/api/outsource-projects/rows/${id}/resolve`, { field, keep_mine: keepMine }),
  history: (id) => api.get(`/api/outsource-projects/rows/${id}/history`),
  setEmployee: (id, employeeId) => api.put(`/api/outsource-projects/rows/${id}/employee`, { employee_id: employeeId }),
  applyJiraHours: (gid) => api.post(`/api/outsource-projects/${gid}/apply-jira-hours`),
  importTable: (gid, formData) =>
    api.post(`/api/outsource-projects/${gid}/import`, formData, {
      timeout: 180000,
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
  acceptAll: (body) => api.post('/api/outsource-projects/accept-all', body, { timeout: 180000 }),
  applyJiraAll: () => api.post('/api/outsource-projects/apply-jira-hours', {}, { timeout: 180000 }),
  journal: (params) => api.get('/api/outsource-projects/journal', { params }),
  months: () => api.get('/api/outsource-projects/months'),
  summary: (period) => api.get('/api/outsource-projects/summary', { params: { period } }),
}

export const invoicesApi = {
  status: () => api.get('/api/invoices/status'),
  summary: () => api.get('/api/invoices/summary'),
  list: (params) => api.get('/api/invoices/', { params }),
  sync: (full) => api.post('/api/invoices/sync', { full }, { timeout: 180000 }),
}

export const jiraDevelopersApi = {
  list: (params) => api.get('/api/jira-developers/', { params }),
  staff: (params) => api.get('/api/jira-developers/staff', { params }),
  sync: () => api.post('/api/jira-developers/sync', {}, { timeout: 180000 }),
}

export const absencesApi = {
  listByEmployee: (employeeId) => api.get('/api/absences/', { params: { employee_id: employeeId } }),
  create: (data) => api.post('/api/absences/', data),
  remove: (id) => api.delete(`/api/absences/${id}`),
}

export const alertsApi = {
  list: () => api.get('/api/alerts/'),
  dismiss: (id) => api.post(`/api/alerts/${id}/dismiss`),
}

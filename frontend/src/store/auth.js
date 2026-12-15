import { create } from 'zustand'
import { authApi } from '../api/client'

export const useAuthStore = create((set, get) => ({
  user: null,
  role: null,
  isLoading: true,

  login: async (email, password) => {
    const { data } = await authApi.login(email, password)
    localStorage.setItem('access_token', data.access_token)
    localStorage.setItem('refresh_token', data.refresh_token)
    set({ user: { email, name: data.name }, role: data.role })
    return data
  },

  logout: () => {
    localStorage.clear()
    set({ user: null, role: null })
    window.location.href = '/login'
  },

  loadUser: async () => {
    const token = localStorage.getItem('access_token')
    if (!token) {
      set({ isLoading: false })
      return
    }
    try {
      const { data } = await authApi.me()
      set({ user: data, role: data.role, isLoading: false })
    } catch {
      localStorage.clear()
      set({ user: null, role: null, isLoading: false })
    }
  },
}))

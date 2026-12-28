import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api, getToken, setToken } from './api'
import { apiError } from './hooks/useTask'

/*
 * Trạng thái đăng nhập dùng chung toàn app.
 * Dữ liệu làm việc trong localStorage (avs.*) gắn với người dùng: đăng nhập bằng tài khoản KHÁC -> xoá
 * để không lộ bản nháp/dự án của người trước. Đăng nhập lại cùng tài khoản -> chỉ xoá dự án đang mở
 * (giữ cấu hình giọng đọc, xuất video, model...). Tải lại trang khi vẫn đăng nhập -> giữ nguyên tất cả.
 */
const AuthContext = createContext(null)
const OWNER_KEY = 'avs.owner'

// Trạng thái "dự án đang mở" — xoá mỗi lần đăng nhập để vào studio trống, không tự mở dự án cũ
const SESSION_KEYS = ['avs.projectId', 'avs.loaded', 'avs.script', 'avs.scriptLink', 'avs.script.form']

function resetSession() {
  SESSION_KEYS.forEach((k) => localStorage.removeItem(k))
  try {
    const cfg = JSON.parse(localStorage.getItem('avs.batch.config'))
    if (cfg) localStorage.setItem('avs.batch.config', JSON.stringify({ ...cfg, text: '' })) // giữ model/tỉ lệ, bỏ prompt
  } catch {
    localStorage.removeItem('avs.batch.config')
  }
}

function claimWorkspace(userId) {
  if (localStorage.getItem(OWNER_KEY) === String(userId)) return resetSession()
  Object.keys(localStorage)
    .filter((k) => k.startsWith('avs.') && k !== 'avs.token')
    .forEach((k) => localStorage.removeItem(k))
  localStorage.setItem(OWNER_KEY, String(userId))
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(false)
  const [offline, setOffline] = useState(false)

  const refresh = useCallback(async () => {
    if (!getToken()) {
      setUser(null)
      setReady(true)
      return
    }
    try {
      const r = await api('/api/auth/me')
      setOffline(false)
      setUser(r.ok ? await r.json() : null)
    } catch {
      setOffline(true) // backend chưa chạy: giữ token, cho thử lại
    } finally {
      setReady(true)
    }
  }, [])

  useEffect(() => {
    refresh()
    const onLogout = () => setUser(null)
    window.addEventListener('avs:logout', onLogout)
    return () => window.removeEventListener('avs:logout', onLogout)
  }, [refresh])

  const accept = useCallback(async (res) => {
    if (!res.ok) throw new Error(await apiError(res))
    const data = await res.json()
    setToken(data.access_token)
    claimWorkspace(data.user.id)
    setUser(data.user)
    refresh() // lấy thêm thông tin hạn mức
    return data.user
  }, [refresh])

  const login = useCallback(
    async (email, password) => accept(await api('/api/auth/login', { method: 'POST', json: { email, password } })),
    [accept],
  )

  const register = useCallback(
    async (email, password, full_name) =>
      accept(await api('/api/auth/register', { method: 'POST', json: { email, password, full_name } })),
    [accept],
  )

  const logout = useCallback(() => {
    setToken(null)
    setUser(null)
  }, [])

  return (
    <AuthContext.Provider value={{ user, ready, offline, login, register, logout, refresh, setUser }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)

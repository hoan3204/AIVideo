import { useState } from 'react'
import { useAuth } from '../auth'

export default function LoginPage() {
  const { login, register, offline, refresh } = useAuth()
  const [mode, setMode] = useState('login')
  const [form, setForm] = useState({ email: '', password: '', confirm: '', full_name: '' })
  const [showPw, setShowPw] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const isRegister = mode === 'register'

  const submit = async (e) => {
    e.preventDefault()
    setError(null)
    if (isRegister && form.password !== form.confirm) return setError('Mật khẩu nhập lại không khớp')
    setBusy(true)
    try {
      if (isRegister) await register(form.email, form.password, form.full_name)
      else await login(form.email, form.password)
    } catch (err) {
      setError(err.message === 'Failed to fetch' ? 'Không kết nối được máy chủ (cổng 8000)' : err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="h-full overflow-y-auto grid place-items-center p-4">
      <div className="w-full max-w-sm">
        <div className="mb-4 text-center">
          <h1 className="text-xl font-semibold text-primary">AutoVideo Studio</h1>
          <p className="mt-1 text-neutral-600">Hệ thống tạo video ngắn tự động</p>
        </div>
        <form onSubmit={submit} className="panel p-6 flex flex-col gap-4">
          <h2 className="text-base font-semibold text-neutral-900">{isRegister ? 'Đăng ký tài khoản' : 'Đăng nhập'}</h2>

          {offline && (
            <div className="notice">
              Không kết nối được máy chủ.
              <button type="button" onClick={refresh} className="link shrink-0">
                Thử lại
              </button>
            </div>
          )}

          {isRegister && (
            <label>
              <span className="field-label">Họ và tên</span>
              <input className="input" value={form.full_name} onChange={set('full_name')} required maxLength={120} autoComplete="name" />
            </label>
          )}
          <label>
            <span className="field-label">Email</span>
            <input className="input" type="email" value={form.email} onChange={set('email')} required autoComplete="email" autoFocus />
          </label>
          <label>
            <span className="field-label">Mật khẩu</span>
            <input
              className="input"
              type={showPw ? 'text' : 'password'}
              value={form.password}
              onChange={set('password')}
              required
              minLength={isRegister ? 8 : undefined}
              autoComplete={isRegister ? 'new-password' : 'current-password'}
            />
            {isRegister && <span className="hint mt-1 block">Tối thiểu 8 ký tự, có cả chữ và số.</span>}
          </label>
          {isRegister && (
            <label>
              <span className="field-label">Nhập lại mật khẩu</span>
              <input className="input" type={showPw ? 'text' : 'password'} value={form.confirm} onChange={set('confirm')} required autoComplete="new-password" />
            </label>
          )}
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={showPw} onChange={(e) => setShowPw(e.target.checked)} />
            Hiện mật khẩu
          </label>

          {error && (
            <div role="alert" className="notice notice-error">
              {error}
            </div>
          )}

          <button disabled={busy} className="btn btn-primary">
            {busy ? 'Đang xử lý...' : isRegister ? 'Đăng ký' : 'Đăng nhập'}
          </button>

          <p className="text-neutral-600">
            {isRegister ? 'Đã có tài khoản?' : 'Chưa có tài khoản?'}{' '}
            <button
              type="button"
              onClick={() => {
                setMode(isRegister ? 'login' : 'register')
                setError(null)
              }}
              className="link"
            >
              {isRegister ? 'Đăng nhập' : 'Đăng ký'}
            </button>
          </p>
        </form>
      </div>
    </div>
  )
}

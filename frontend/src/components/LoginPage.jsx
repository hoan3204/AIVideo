import { useState } from 'react'
import { Loader2, LogIn, Sparkles, UserPlus, Eye, EyeOff, RefreshCw } from 'lucide-react'
import { useAuth } from '../auth'

const STEPS = ['Kịch bản AI (Gemini)', 'Ảnh / video AI hàng loạt', 'Giọng đọc + phụ đề', 'Ghép video FFmpeg']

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
      setError(err.message === 'Failed to fetch' ? 'Không kết nối được backend (cổng 8000)' : err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="h-full overflow-y-auto grid place-items-center p-6 bg-[radial-gradient(ellipse_at_top,_rgba(124,58,237,0.18),_transparent_60%)]">
      <div className="w-full max-w-4xl grid md:grid-cols-2 gap-0 panel overflow-hidden shadow-2xl shadow-black/40">
        <div className="hidden md:flex flex-col justify-between p-8 bg-gradient-to-br from-violet-700/30 via-zinc-900 to-fuchsia-800/20 border-r border-zinc-800">
          <div>
            <div className="flex items-center gap-2.5">
              <div className="size-10 rounded-xl bg-gradient-to-br from-violet-500 to-fuchsia-600 grid place-items-center shadow-lg shadow-violet-900/40">
                <Sparkles className="size-5 text-white" />
              </div>
              <div>
                <div className="font-semibold text-zinc-100">AutoVideo Studio</div>
                <div className="text-xs text-zinc-400">Sản xuất video tự động bằng AI</div>
              </div>
            </div>
            <p className="mt-8 text-sm text-zinc-300 leading-relaxed">
              Nhập một chủ đề, hệ thống tự viết kịch bản, tạo hình ảnh cho từng cảnh, đọc lời thoại và ghép thành
              video hoàn chỉnh có phụ đề.
            </p>
          </div>
          <ol className="space-y-2.5 mt-8">
            {STEPS.map((s, i) => (
              <li key={s} className="flex items-center gap-3 text-sm text-zinc-300">
                <span className="size-6 rounded-full bg-violet-500/20 text-violet-300 text-xs font-semibold grid place-items-center ring-1 ring-violet-500/40">
                  {i + 1}
                </span>
                {s}
              </li>
            ))}
          </ol>
        </div>

        <form onSubmit={submit} className="p-8 flex flex-col gap-4">
          <div>
            <h1 className="text-xl font-semibold text-zinc-100">{isRegister ? 'Tạo tài khoản' : 'Đăng nhập'}</h1>
            <p className="text-sm text-zinc-500 mt-1">
              {isRegister ? 'Mỗi tài khoản có kho dự án riêng.' : 'Chào mừng trở lại!'}
            </p>
          </div>

          {offline && (
            <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-md text-xs bg-amber-500/10 text-amber-300 ring-1 ring-inset ring-amber-500/30">
              Backend chưa chạy hoặc không kết nối được.
              <button type="button" onClick={refresh} className="flex items-center gap-1 hover:text-amber-200">
                <RefreshCw className="size-3.5" /> Thử lại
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
            <div className="relative">
              <input
                className="input pr-10"
                type={showPw ? 'text' : 'password'}
                value={form.password}
                onChange={set('password')}
                required
                minLength={isRegister ? 8 : undefined}
                autoComplete={isRegister ? 'new-password' : 'current-password'}
              />
              <button
                type="button"
                onClick={() => setShowPw((v) => !v)}
                className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-zinc-500 hover:text-zinc-300"
                aria-label={showPw ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
              >
                {showPw ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
              </button>
            </div>
            {isRegister && <span className="text-[11px] text-zinc-500 mt-1 block">Tối thiểu 8 ký tự, có cả chữ và số.</span>}
          </label>
          {isRegister && (
            <label>
              <span className="field-label">Nhập lại mật khẩu</span>
              <input className="input" type={showPw ? 'text' : 'password'} value={form.confirm} onChange={set('confirm')} required autoComplete="new-password" />
            </label>
          )}

          {error && (
            <div role="alert" className="px-3 py-2 rounded-md text-sm bg-red-500/10 text-red-300 ring-1 ring-inset ring-red-500/30">
              {error}
            </div>
          )}

          <button
            disabled={busy}
            className="h-10 rounded-md bg-violet-600 hover:bg-violet-500 disabled:opacity-60 text-white text-sm font-semibold flex items-center justify-center gap-2 transition"
          >
            {busy ? <Loader2 className="size-4 animate-spin" /> : isRegister ? <UserPlus className="size-4" /> : <LogIn className="size-4" />}
            {isRegister ? 'Đăng ký' : 'Đăng nhập'}
          </button>

          <p className="text-sm text-zinc-500 text-center">
            {isRegister ? 'Đã có tài khoản?' : 'Chưa có tài khoản?'}{' '}
            <button
              type="button"
              onClick={() => {
                setMode(isRegister ? 'login' : 'register')
                setError(null)
              }}
              className="text-violet-400 hover:text-violet-300 font-medium"
            >
              {isRegister ? 'Đăng nhập' : 'Đăng ký ngay'}
            </button>
          </p>
        </form>
      </div>
    </div>
  )
}

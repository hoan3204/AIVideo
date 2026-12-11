import { useCallback, useEffect, useState } from 'react'
import { Check, Clapperboard, Film, Gauge, Images, KeyRound, Loader2, RefreshCw, Timer, UserRound } from 'lucide-react'
import { api } from '../api'
import { useAuth } from '../auth'
import { apiError } from '../hooks/useTask'
import { fmtDateTime } from '../hooks/useProjects'
import TaskChart from './TaskChart'

export const fmtDuration = (s) => {
  if (s == null) return '—'
  if (s < 60) return `${s.toFixed(1)}s`
  const m = Math.floor(s / 60)
  return m < 60 ? `${m}m${String(Math.round(s % 60)).padStart(2, '0')}s` : `${Math.floor(m / 60)}h${String(m % 60).padStart(2, '0')}m`
}

export function StatCard({ icon: Icon, label, value, hint }) {
  return (
    <div className="panel p-4 flex items-start gap-3">
      <div className="size-9 rounded-lg bg-violet-500/15 text-violet-300 grid place-items-center shrink-0">
        <Icon className="size-4" />
      </div>
      <div className="min-w-0">
        <div className="text-xs text-zinc-500">{label}</div>
        <div className="text-2xl font-semibold text-zinc-100 tabular-nums leading-tight">{value}</div>
        {hint && <div className="text-[11px] text-zinc-500 mt-0.5 truncate">{hint}</div>}
      </div>
    </div>
  )
}

const KIND = { media: 'Ảnh/Video', voice: 'Voice', render: 'Ghép video' }
const STATUS_STYLE = {
  done: ['Hoàn thành', 'text-emerald-300 bg-emerald-500/10 ring-emerald-500/30'],
  running: ['Đang chạy', 'text-sky-300 bg-sky-500/10 ring-sky-500/30'],
  stopped: ['Đã dừng', 'text-amber-300 bg-amber-500/10 ring-amber-500/30'],
  error: ['Lỗi', 'text-red-300 bg-red-500/10 ring-red-500/30'],
}

export function TaskTable({ tasks, showUser = false }) {
  if (!tasks?.length) return <div className="p-6 text-center text-sm text-zinc-600">Chưa có tác vụ nào</div>
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead className="text-zinc-500">
          <tr className="text-left">
            <th className="font-medium px-3 py-2">Thời gian</th>
            {showUser && <th className="font-medium px-3 py-2">Người dùng</th>}
            <th className="font-medium px-3 py-2">Loại</th>
            <th className="font-medium px-3 py-2">Chi tiết</th>
            <th className="font-medium px-3 py-2 text-right">Cảnh (OK/lỗi)</th>
            <th className="font-medium px-3 py-2 text-right">Thời lượng</th>
            <th className="font-medium px-3 py-2">Trạng thái</th>
          </tr>
        </thead>
        <tbody className="text-zinc-300">
          {tasks.map((t) => {
            const [label, cls] = STATUS_STYLE[t.status] || [t.status, 'text-zinc-300 bg-zinc-800 ring-zinc-700']
            return (
              <tr key={t.job_id} className="border-t border-zinc-800/70">
                <td className="px-3 py-1.5 whitespace-nowrap">{fmtDateTime(t.started_at)}</td>
                {showUser && <td className="px-3 py-1.5 truncate max-w-48">{t.user_email || '—'}</td>}
                <td className="px-3 py-1.5">{KIND[t.kind] || t.kind}</td>
                <td className="px-3 py-1.5 text-zinc-400 truncate max-w-64">{t.detail}</td>
                <td className="px-3 py-1.5 text-right tabular-nums">
                  {t.ok_count}/{t.scene_count}
                  {t.error_count ? <span className="text-red-400"> · {t.error_count}</span> : null}
                </td>
                <td className="px-3 py-1.5 text-right tabular-nums">{fmtDuration(t.duration_seconds)}</td>
                <td className="px-3 py-1.5">
                  <span className={`px-1.5 py-0.5 rounded ring-1 ring-inset ${cls}`}>{label}</span>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function Notice({ msg }) {
  if (!msg) return null
  const ok = msg.ok
  return (
    <div
      role="status"
      className={`px-3 py-2 rounded-md text-xs ring-1 ring-inset ${
        ok ? 'bg-emerald-500/10 text-emerald-300 ring-emerald-500/30' : 'bg-red-500/10 text-red-300 ring-red-500/30'
      }`}
    >
      {msg.text}
    </div>
  )
}

export default function AccountPanel({ active }) {
  const { user, setUser, refresh } = useAuth()
  const [stats, setStats] = useState(null)
  const [name, setName] = useState(user.full_name)
  const [pw, setPw] = useState({ current: '', next: '', confirm: '' })
  const [busy, setBusy] = useState(null)
  const [profileMsg, setProfileMsg] = useState(null)
  const [pwMsg, setPwMsg] = useState(null)

  const load = useCallback(async () => {
    const r = await api('/api/auth/me/stats')
    if (r.ok) setStats(await r.json())
    refresh()
  }, [refresh])

  useEffect(() => {
    if (active) load()
  }, [active, load])

  const saveName = async (e) => {
    e.preventDefault()
    setBusy('profile')
    const r = await api('/api/auth/me', { method: 'PATCH', json: { full_name: name } })
    setBusy(null)
    if (r.ok) {
      const u = await r.json()
      setUser((prev) => ({ ...prev, ...u }))
      setProfileMsg({ ok: true, text: 'Đã cập nhật hồ sơ' })
    } else setProfileMsg({ ok: false, text: await apiError(r) })
  }

  const changePw = async (e) => {
    e.preventDefault()
    if (pw.next !== pw.confirm) return setPwMsg({ ok: false, text: 'Mật khẩu nhập lại không khớp' })
    setBusy('pw')
    const r = await api('/api/auth/change-password', {
      method: 'POST',
      json: { current_password: pw.current, new_password: pw.next },
    })
    setBusy(null)
    if (r.ok) {
      setPw({ current: '', next: '', confirm: '' })
      setPwMsg({ ok: true, text: 'Đã đổi mật khẩu' })
    } else setPwMsg({ ok: false, text: await apiError(r) })
  }

  const q = user.quota
  const pct = q && q.limit_24h ? Math.min(100, (q.used_24h / q.limit_24h) * 100) : 0

  return (
    <div className="flex-1 min-h-0 overflow-y-auto p-3 flex flex-col gap-3">
      <div className="grid gap-3 grid-cols-[repeat(auto-fit,minmax(190px,1fr))]">
        <StatCard icon={Clapperboard} label="Dự án" value={stats?.projects ?? '—'} />
        <StatCard icon={Film} label="Video thành phẩm" value={stats?.final_videos ?? '—'} hint={stats ? `Tổng ${fmtDuration(stats.video_seconds)}` : null} />
        <StatCard icon={Images} label="Cảnh đã tạo" value={stats?.generated_scenes ?? '—'} />
        <StatCard icon={Timer} label="Ghép video trung bình" value={stats?.avg_render_seconds != null ? fmtDuration(stats.avg_render_seconds) : '—'} />
      </div>

      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_360px]">
        <TaskChart data={stats?.per_day || []} title="Tác vụ của tôi · 14 ngày" />

        <section className="panel">
          <div className="panel-header">
            <span className="flex items-center gap-2"><Gauge className="size-3.5" /> Hạn mức 24 giờ</span>
            <button onClick={load} className="p-1 rounded hover:bg-zinc-800" aria-label="Làm mới">
              <RefreshCw className="size-3.5" />
            </button>
          </div>
          <div className="p-4 text-sm">
            {!q ? (
              <span className="text-zinc-500">Đang tải...</span>
            ) : q.limit_24h === 0 ? (
              <span className="text-zinc-300">Không giới hạn (quản trị viên) · đã chạy {q.used_24h} tác vụ</span>
            ) : (
              <>
                <div className="flex justify-between text-zinc-300 mb-2">
                  <span>Đã dùng</span>
                  <span className="tabular-nums">{q.used_24h} / {q.limit_24h}</span>
                </div>
                <div className="h-2 rounded-full bg-zinc-800 overflow-hidden" role="progressbar" aria-valuenow={q.used_24h} aria-valuemax={q.limit_24h}>
                  <div className={`h-full rounded-full ${pct >= 100 ? 'bg-red-500' : pct >= 80 ? 'bg-amber-500' : 'bg-violet-500'}`} style={{ width: `${pct}%` }} />
                </div>
                <p className="text-xs text-zinc-500 mt-2">
                  Mỗi lần chạy tạo ảnh/video, tạo voice hoặc ghép video tính là 1 tác vụ. Còn lại {q.remaining}.
                </p>
              </>
            )}
          </div>
        </section>
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        <form onSubmit={saveName} className="panel">
          <div className="panel-header">
            <span className="flex items-center gap-2"><UserRound className="size-3.5" /> Hồ sơ</span>
          </div>
          <div className="p-4 flex flex-col gap-3">
            <label>
              <span className="field-label">Email</span>
              <input className="input opacity-70" value={user.email} disabled />
            </label>
            <label>
              <span className="field-label">Họ và tên</span>
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} />
            </label>
            <div className="text-xs text-zinc-500">
              Vai trò: <span className="text-zinc-300">{user.role === 'admin' ? 'Quản trị viên' : 'Người dùng'}</span> · Tham gia{' '}
              {fmtDateTime(user.created_at)}
            </div>
            <Notice msg={profileMsg} />
            <button disabled={busy === 'profile'} className="self-start h-9 px-4 rounded-md bg-violet-600 hover:bg-violet-500 disabled:opacity-60 text-white text-sm font-semibold flex items-center gap-2">
              {busy === 'profile' ? <Loader2 className="size-4 animate-spin" /> : <Check className="size-4" />} Lưu
            </button>
          </div>
        </form>

        <form onSubmit={changePw} className="panel">
          <div className="panel-header">
            <span className="flex items-center gap-2"><KeyRound className="size-3.5" /> Đổi mật khẩu</span>
          </div>
          <div className="p-4 flex flex-col gap-3">
            <label>
              <span className="field-label">Mật khẩu hiện tại</span>
              <input className="input" type="password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} required autoComplete="current-password" />
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label>
                <span className="field-label">Mật khẩu mới</span>
                <input className="input" type="password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} required minLength={8} autoComplete="new-password" />
              </label>
              <label>
                <span className="field-label">Nhập lại</span>
                <input className="input" type="password" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} required autoComplete="new-password" />
              </label>
            </div>
            <Notice msg={pwMsg} />
            <button disabled={busy === 'pw'} className="self-start h-9 px-4 rounded-md bg-zinc-800 hover:bg-zinc-700 disabled:opacity-60 text-sm font-semibold flex items-center gap-2">
              {busy === 'pw' ? <Loader2 className="size-4 animate-spin" /> : <KeyRound className="size-4" />} Đổi mật khẩu
            </button>
          </div>
        </form>
      </div>

      <section className="panel">
        <div className="panel-header">Tác vụ gần đây</div>
        <TaskTable tasks={stats?.recent_tasks} />
      </section>
    </div>
  )
}

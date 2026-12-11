import { useCallback, useEffect, useState } from 'react'
import { Activity, Clapperboard, Film, Lock, RefreshCw, Shield, Timer, Unlock, Users, X } from 'lucide-react'
import { api } from '../api'
import { useAuth } from '../auth'
import { apiError } from '../hooks/useTask'
import { fmtDateTime } from '../hooks/useProjects'
import TaskChart from './TaskChart'
import { StatCard, TaskTable, fmtDuration } from './AccountPanel'

export default function AdminPanel({ active }) {
  const { user: me } = useAuth()
  const [stats, setStats] = useState(null)
  const [users, setUsers] = useState([])
  const [tasks, setTasks] = useState([])
  const [loading, setLoading] = useState(false)
  const [msg, setMsg] = useState(null)
  const [q, setQ] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const [s, u, t] = await Promise.all([api('/api/admin/stats'), api('/api/admin/users'), api('/api/admin/tasks?limit=30')])
      if (s.ok) setStats(await s.json())
      if (u.ok) setUsers(await u.json())
      if (t.ok) setTasks(await t.json())
      if (!s.ok) setMsg(await apiError(s))
    } catch {
      setMsg('Không tải được dữ liệu quản trị')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (active) load()
  }, [active, load])

  const patch = async (u, body) => {
    const r = await api(`/api/admin/users/${u.id}`, { method: 'PATCH', json: body })
    if (!r.ok) return setMsg(await apiError(r))
    const updated = await r.json()
    setUsers((list) => list.map((x) => (x.id === u.id ? { ...x, ...updated } : x)))
    setMsg(null)
  }

  const kinds = stats?.tasks_by_kind || {}
  const totalTasks = Object.values(kinds).reduce((s, k) => s + Object.values(k).reduce((a, b) => a + b, 0), 0)
  const errTasks = Object.values(kinds).reduce((s, k) => s + (k.error || 0), 0)
  const shown = users.filter((u) => `${u.email} ${u.full_name}`.toLowerCase().includes(q.toLowerCase()))

  return (
    <div className="flex-1 min-h-0 overflow-y-auto p-3 flex flex-col gap-3">
      {msg && (
        <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-md text-xs bg-red-500/10 text-red-300 ring-1 ring-inset ring-red-500/30">
          <span>{msg}</span>
          <button onClick={() => setMsg(null)} aria-label="Đóng thông báo"><X className="size-3.5" /></button>
        </div>
      )}

      <div className="grid gap-3 grid-cols-[repeat(auto-fit,minmax(180px,1fr))]">
        <StatCard icon={Users} label="Người dùng" value={stats?.users ?? '—'} hint={stats ? `${stats.active_users} đang hoạt động` : null} />
        <StatCard icon={Clapperboard} label="Dự án" value={stats?.projects ?? '—'} hint={stats ? `${stats.generated_scenes} cảnh đã tạo` : null} />
        <StatCard icon={Film} label="Video thành phẩm" value={stats?.final_videos ?? '—'} hint={stats ? `Tổng ${fmtDuration(stats.video_seconds)}` : null} />
        <StatCard icon={Activity} label="Tác vụ đã chạy" value={stats ? totalTasks : '—'} hint={stats ? `${errTasks} lỗi · ${totalTasks ? Math.round(((totalTasks - errTasks) / totalTasks) * 100) : 100}% thành công` : null} />
        <StatCard icon={Timer} label="Ghép video TB" value={stats?.avg_render_seconds != null ? fmtDuration(stats.avg_render_seconds) : '—'} />
      </div>

      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_300px]">
        <TaskChart data={stats?.per_day || []} title="Tác vụ toàn hệ thống · 14 ngày" />
        <section className="panel">
          <div className="panel-header">Model được dùng nhiều nhất</div>
          <div className="p-3 flex flex-col gap-2.5">
            {!stats?.top_models?.length && <span className="text-sm text-zinc-600">Chưa có dữ liệu</span>}
            {stats?.top_models?.map((m) => {
              const max = stats.top_models[0].count
              return (
                <div key={m.model} className="text-xs">
                  <div className="flex justify-between text-zinc-300 mb-1">
                    <span className="truncate">{m.model}</span>
                    <span className="tabular-nums">{m.count}</span>
                  </div>
                  <div className="h-1.5 rounded-full bg-zinc-800">
                    <div className="h-full rounded-full bg-[#338ced]" style={{ width: `${(m.count / max) * 100}%` }} />
                  </div>
                </div>
              )
            })}
          </div>
        </section>
      </div>

      <section className="panel">
        <div className="panel-header">
          <span className="flex items-center gap-2"><Users className="size-3.5" /> Người dùng
            <span className="normal-case tracking-normal font-medium text-violet-400">{users.length}</span>
          </span>
          <div className="flex items-center gap-2 normal-case tracking-normal font-normal">
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Tìm email / tên..."
              className="h-7 w-52 px-2 rounded-md bg-zinc-950 border border-zinc-800 text-xs text-zinc-200 outline-none placeholder:text-zinc-600"
            />
            <button onClick={load} className="p-1.5 rounded-md hover:bg-zinc-800 text-zinc-400" aria-label="Làm mới">
              <RefreshCw className={`size-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="text-zinc-500">
              <tr className="text-left">
                <th className="font-medium px-3 py-2">#</th>
                <th className="font-medium px-3 py-2">Họ tên</th>
                <th className="font-medium px-3 py-2">Email</th>
                <th className="font-medium px-3 py-2">Vai trò</th>
                <th className="font-medium px-3 py-2 text-right">Dự án</th>
                <th className="font-medium px-3 py-2">Đăng nhập gần nhất</th>
                <th className="font-medium px-3 py-2">Trạng thái</th>
                <th className="font-medium px-3 py-2 text-right">Thao tác</th>
              </tr>
            </thead>
            <tbody className="text-zinc-300">
              {shown.map((u) => {
                const self = u.id === me.id
                return (
                  <tr key={u.id} className="border-t border-zinc-800/70">
                    <td className="px-3 py-1.5 text-zinc-500 tabular-nums">{u.id}</td>
                    <td className="px-3 py-1.5">{u.full_name}{self && <span className="text-violet-400"> (bạn)</span>}</td>
                    <td className="px-3 py-1.5">{u.email}</td>
                    <td className="px-3 py-1.5">
                      <select
                        value={u.role}
                        disabled={self}
                        onChange={(e) => patch(u, { role: e.target.value })}
                        className="h-6 px-1.5 rounded bg-zinc-950 border border-zinc-800 text-xs disabled:opacity-60"
                        aria-label={`Vai trò của ${u.email}`}
                      >
                        <option value="user">Người dùng</option>
                        <option value="admin">Quản trị viên</option>
                      </select>
                    </td>
                    <td className="px-3 py-1.5 text-right tabular-nums">{u.project_count}</td>
                    <td className="px-3 py-1.5 whitespace-nowrap">{u.last_login_at ? fmtDateTime(u.last_login_at) : '—'}</td>
                    <td className="px-3 py-1.5">
                      {u.is_active ? (
                        <span className="px-1.5 py-0.5 rounded ring-1 ring-inset text-emerald-300 bg-emerald-500/10 ring-emerald-500/30">Hoạt động</span>
                      ) : (
                        <span className="px-1.5 py-0.5 rounded ring-1 ring-inset text-red-300 bg-red-500/10 ring-red-500/30 inline-flex items-center gap-1"><Lock className="size-3" />Đã khoá</span>
                      )}
                    </td>
                    <td className="px-3 py-1.5 text-right">
                      {!self && (
                        <button
                          onClick={() => patch(u, { is_active: !u.is_active })}
                          className="inline-flex items-center gap-1 px-2 h-6 rounded bg-zinc-800 hover:bg-zinc-700"
                        >
                          {u.is_active ? <><Lock className="size-3" /> Khoá</> : <><Unlock className="size-3" /> Mở khoá</>}
                        </button>
                      )}
                      {self && <Shield className="size-3.5 inline text-violet-400" aria-label="Tài khoản của bạn" />}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">Nhật ký tác vụ gần đây</div>
        <TaskTable tasks={tasks} showUser />
      </section>
    </div>
  )
}

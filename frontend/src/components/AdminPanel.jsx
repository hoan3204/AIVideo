import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { apiError } from '../hooks/useTask'
import { fmtDateTime } from '../hooks/useProjects'
import TaskChart from './TaskChart'
import { StatTable, TaskTable, fmtDuration } from './AccountPanel'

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
        <div role="alert" className="notice notice-error">
          <span>{msg}</span>
          <button onClick={() => setMsg(null)} className="link shrink-0">
            Đóng
          </button>
        </div>
      )}

      <section className="panel shrink-0">
        <div className="panel-header">
          <span className="panel-title">Người dùng ({users.length})</span>
          <div className="flex items-center gap-2">
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Tìm theo email hoặc tên"
              aria-label="Tìm người dùng"
              className="input !w-56 !py-1"
            />
            <button onClick={load} className="btn btn-sm">
              {loading ? 'Đang tải...' : 'Làm mới'}
            </button>
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Họ tên</th>
                <th>Email</th>
                <th>Vai trò</th>
                <th className="num">Số dự án</th>
                <th>Đăng nhập gần nhất</th>
                <th>Trạng thái</th>
                <th>Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((u) => {
                const self = u.id === me.id
                return (
                  <tr key={u.id}>
                    <td className="tabular-nums">{u.id}</td>
                    <td>
                      {u.full_name}
                      {self && ' (bạn)'}
                    </td>
                    <td>{u.email}</td>
                    <td>
                      <select
                        value={u.role}
                        disabled={self}
                        onChange={(e) => patch(u, { role: e.target.value })}
                        className="input !w-auto !py-1"
                        aria-label={`Vai trò của ${u.email}`}
                      >
                        <option value="user">Người dùng</option>
                        <option value="admin">Quản trị viên</option>
                      </select>
                    </td>
                    <td className="num">{u.project_count}</td>
                    <td className="whitespace-nowrap">{u.last_login_at ? fmtDateTime(u.last_login_at) : '—'}</td>
                    <td>
                      <span className={`badge ${u.is_active ? 'badge-done' : 'badge-error'}`}>
                        {u.is_active ? 'Hoạt động' : 'Đã khoá'}
                      </span>
                    </td>
                    <td>
                      {!self && (
                        <button onClick={() => patch(u, { is_active: !u.is_active })} className="btn btn-sm">
                          {u.is_active ? 'Khoá' : 'Mở khoá'}
                        </button>
                      )}
                    </td>
                  </tr>
                )
              })}
              {shown.length === 0 && (
                <tr>
                  <td colSpan={8} className="!py-6 text-center text-neutral-600">
                    {loading ? 'Đang tải...' : 'Không tìm thấy người dùng.'}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <div className="grid gap-3 lg:grid-cols-2 shrink-0">
        <StatTable
          rows={[
            ['Người dùng', stats?.users, stats && `${stats.active_users} đang hoạt động`],
            ['Dự án', stats?.projects, stats && `${stats.generated_scenes} cảnh đã tạo`],
            ['Video đã ghép', stats?.final_videos, stats && `Tổng thời lượng ${fmtDuration(stats.video_seconds)}`],
            [
              'Tác vụ đã chạy',
              stats && totalTasks,
              stats &&
                `${errTasks} lỗi, ${totalTasks ? Math.round(((totalTasks - errTasks) / totalTasks) * 100) : 100}% thành công`,
            ],
            ['Thời gian ghép trung bình', stats && fmtDuration(stats.avg_render_seconds)],
          ]}
        />
        <section className="panel">
          <div className="panel-header">
            <span className="panel-title">Model dùng nhiều nhất</span>
          </div>
          {stats?.top_models?.length ? (
            <table className="table">
              <thead>
                <tr>
                  <th>Model</th>
                  <th className="num">Số lần dùng</th>
                </tr>
              </thead>
              <tbody>
                {stats.top_models.map((m) => (
                  <tr key={m.model}>
                    <td>{m.model}</td>
                    <td className="num">{m.count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="empty">Chưa có dữ liệu.</div>
          )}
        </section>
      </div>

      <TaskChart data={stats?.per_day || []} title="Tác vụ toàn hệ thống trong 14 ngày" />

      <section className="panel shrink-0">
        <div className="panel-header">
          <span className="panel-title">Nhật ký tác vụ</span>
        </div>
        <TaskTable tasks={tasks} showUser />
      </section>
    </div>
  )
}

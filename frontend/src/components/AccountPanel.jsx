import { useCallback, useEffect, useState } from 'react'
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

/** Bảng số liệu tổng hợp: mỗi dòng gồm tên, giá trị và ghi chú. */
export function StatTable({ rows }) {
  return (
    <section className="panel overflow-x-auto">
      <div className="panel-header">
        <span className="panel-title">Thống kê</span>
      </div>
      <table className="table">
        <tbody>
          {rows.map(([label, value, note]) => (
            <tr key={label}>
              <td>{label}</td>
              <td className="num font-semibold">{value ?? '—'}</td>
              <td className="text-neutral-600">{note}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

const KIND = { media: 'Ảnh/video', voice: 'Giọng đọc', render: 'Ghép video' }
const STATUS_STYLE = {
  done: ['Hoàn thành', 'badge-done'],
  running: ['Đang chạy', 'badge-active'],
  stopped: ['Đã dừng', ''],
  error: ['Lỗi', 'badge-error'],
}

export function TaskTable({ tasks, showUser = false }) {
  if (!tasks?.length) return <div className="empty">Chưa có tác vụ nào.</div>
  return (
    <div className="overflow-x-auto">
      <table className="table">
        <thead>
          <tr>
            <th>Thời gian</th>
            {showUser && <th>Người dùng</th>}
            <th>Loại</th>
            <th>Chi tiết</th>
            <th className="num">Cảnh xong</th>
            <th className="num">Cảnh lỗi</th>
            <th className="num">Thời gian chạy</th>
            <th>Trạng thái</th>
          </tr>
        </thead>
        <tbody>
          {tasks.map((t) => {
            const [label, cls] = STATUS_STYLE[t.status] || [t.status, '']
            return (
              <tr key={t.job_id}>
                <td className="whitespace-nowrap">{fmtDateTime(t.started_at)}</td>
                {showUser && <td>{t.user_email || '—'}</td>}
                <td className="whitespace-nowrap">{KIND[t.kind] || t.kind}</td>
                <td>{t.detail}</td>
                <td className="num">
                  {t.ok_count}/{t.scene_count}
                </td>
                <td className="num">{t.error_count || 0}</td>
                <td className="num">{fmtDuration(t.duration_seconds)}</td>
                <td>
                  <span className={`badge ${cls}`}>{label}</span>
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
  return (
    <div role="status" className={`notice ${msg.ok ? 'notice-ok' : 'notice-error'}`}>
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
      <div className="grid gap-3 lg:grid-cols-2 shrink-0">
        <form onSubmit={saveName} className="panel">
          <div className="panel-header">
            <span className="panel-title">Thông tin cá nhân</span>
          </div>
          <div className="p-3 flex flex-col gap-3">
            <label>
              <span className="field-label">Email</span>
              <input className="input" value={user.email} disabled />
            </label>
            <label>
              <span className="field-label">Họ và tên</span>
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} />
            </label>
            <div className="text-neutral-600">
              Vai trò: {user.role === 'admin' ? 'Quản trị viên' : 'Người dùng'}. Ngày đăng ký: {fmtDateTime(user.created_at)}.
            </div>
            <Notice msg={profileMsg} />
            <button disabled={busy === 'profile'} className="btn btn-primary self-start">
              {busy === 'profile' ? 'Đang lưu...' : 'Lưu'}
            </button>
          </div>
        </form>

        <form onSubmit={changePw} className="panel">
          <div className="panel-header">
            <span className="panel-title">Đổi mật khẩu</span>
          </div>
          <div className="p-3 flex flex-col gap-3">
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
                <span className="field-label">Nhập lại mật khẩu mới</span>
                <input className="input" type="password" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} required autoComplete="new-password" />
              </label>
            </div>
            <Notice msg={pwMsg} />
            <button disabled={busy === 'pw'} className="btn self-start">
              {busy === 'pw' ? 'Đang lưu...' : 'Đổi mật khẩu'}
            </button>
          </div>
        </form>
      </div>

      <div className="grid gap-3 lg:grid-cols-2 shrink-0">
        <StatTable
          rows={[
            ['Số dự án', stats?.projects],
            ['Video đã ghép', stats?.final_videos, stats && `Tổng thời lượng ${fmtDuration(stats.video_seconds)}`],
            ['Cảnh đã tạo', stats?.generated_scenes],
            ['Thời gian ghép trung bình', stats && fmtDuration(stats.avg_render_seconds)],
          ]}
        />

        <section className="panel">
          <div className="panel-header">
            <span className="panel-title">Hạn mức 24 giờ</span>
            <button onClick={load} className="link">
              Làm mới
            </button>
          </div>
          <div className="p-3">
            {!q ? (
              'Đang tải...'
            ) : q.limit_24h === 0 ? (
              `Không giới hạn. Đã chạy ${q.used_24h} tác vụ.`
            ) : (
              <>
                <div className="mb-2">
                  Đã dùng {q.used_24h}/{q.limit_24h} tác vụ, còn lại {q.remaining}.
                </div>
                <div className="progress" role="progressbar" aria-label="Hạn mức đã dùng" aria-valuenow={q.used_24h} aria-valuemax={q.limit_24h}>
                  <div style={{ width: `${pct}%` }} />
                </div>
                <p className="hint mt-2">Mỗi lần tạo ảnh/video, tạo giọng đọc hoặc ghép video tính là một tác vụ.</p>
              </>
            )}
          </div>
        </section>
      </div>

      <TaskChart data={stats?.per_day || []} title="Tác vụ của tôi trong 14 ngày" />

      <section className="panel shrink-0">
        <div className="panel-header">
          <span className="panel-title">Tác vụ gần đây</span>
        </div>
        <TaskTable tasks={stats?.recent_tasks} />
      </section>
    </div>
  )
}

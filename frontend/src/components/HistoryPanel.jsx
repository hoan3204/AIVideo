import { useEffect, useState } from 'react'
import { downloadName, fmtDateTime } from '../hooks/useProjects'
import { apiError } from '../hooks/useTask'
import { projectInfo, projectTopic } from '../labels'
import { api } from '../api'

const fmt = (s) => (s ? `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}` : '')

function ProjectRow({ p, active, onOpen, onDelete, onRename, onPlay }) {
  const [editing, setEditing] = useState(false)
  const [title, setTitle] = useState(p.title)
  const [busy, setBusy] = useState(false)
  useEffect(() => setTitle(p.title), [p.title])

  const save = async () => {
    if (!title.trim() || title === p.title) return setEditing(false)
    setBusy(true)
    await onRename(p.project_id, title.trim())
    setBusy(false)
    setEditing(false)
  }

  const info = projectInfo(p)
  const missing = (n) => (n < p.scene_count ? 'text-missing' : '')

  return (
    <tr className={active ? 'bg-primary-light' : ''}>
      <td>
        <button
          type="button"
          onClick={() => (p.final_video_url ? onPlay(p) : onOpen(p))}
          className="block w-24 aspect-video bg-neutral-100 border border-neutral-300 overflow-hidden text-xs text-neutral-600"
          title={p.final_video_url ? 'Xem video' : 'Mở dự án'}
        >
          {p.thumbnail_url && p.thumbnail_type === 'image' ? (
            <img src={p.thumbnail_url} alt="" loading="lazy" className="size-full object-cover" />
          ) : p.thumbnail_url ? (
            'Video'
          ) : (
            'Chưa có ảnh'
          )}
        </button>
      </td>
      <td className="min-w-56">
        {editing ? (
          <div className="flex gap-1.5">
            <input
              autoFocus
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              onKeyDown={(e) => (e.key === 'Enter' ? save() : e.key === 'Escape' && setEditing(false))}
              aria-label="Tên dự án"
              className="input !py-1"
            />
            <button onClick={save} disabled={busy} className="btn btn-primary btn-sm">
              Lưu
            </button>
            <button onClick={() => setEditing(false)} className="btn btn-sm">
              Huỷ
            </button>
          </div>
        ) : (
          <div title={projectTopic(p)}>
            <span className="font-medium text-neutral-900">{p.title}</span>{' '}
            <button onClick={() => setEditing(true)} className="link text-xs">
              Đổi tên
            </button>
          </div>
        )}
        <div className="hint">Mã: {p.project_id}</div>
        {info && <div className="hint">{info}</div>}
      </td>
      <td className="whitespace-nowrap">{fmtDateTime(p.created_at)}</td>
      <td className={`num ${missing(p.media_count)}`}>
        {p.media_count}/{p.scene_count}
      </td>
      <td className="num">
        {p.narration_count}/{p.scene_count}
      </td>
      <td className={`num ${missing(p.audio_count)}`}>
        {p.audio_count}/{p.scene_count}
      </td>
      <td className="whitespace-nowrap">
        {p.running ? (
          <span className="badge badge-active">Đang chạy</span>
        ) : p.final_video_url ? (
          <button onClick={() => onPlay(p)} className="link">
            Xem {p.final_duration ? `(${fmt(p.final_duration)})` : ''}
          </button>
        ) : (
          <span className="text-neutral-600">Chưa ghép</span>
        )}
      </td>
      <td>
        <div className="flex gap-1.5">
          <button onClick={() => onOpen(p)} className="btn btn-primary btn-sm">
            Mở
          </button>
          {p.final_video_url && (
            <a href={p.final_video_url} download={downloadName(p.title, p.project_id, 'mp4')} className="btn btn-sm" title="Tải video">
              MP4
            </a>
          )}
          {p.final_srt_url && (
            <a href={p.final_srt_url} download={downloadName(p.title, p.project_id, 'srt')} className="btn btn-sm" title="Tải phụ đề">
              SRT
            </a>
          )}
          <button
            onClick={() => onDelete(p)}
            disabled={p.running}
            className="btn btn-sm btn-danger"
            title={p.running ? 'Đang có tác vụ chạy' : 'Xoá dự án'}
          >
            Xoá
          </button>
        </div>
      </td>
    </tr>
  )
}

export default function HistoryPanel({ projectsApi, activeProjectId, onOpen, onDeleted, onRenamed }) {
  const { projects, loading, error, refresh } = projectsApi
  const [q, setQ] = useState('')
  const [filter, setFilter] = useState('all')
  const [confirm, setConfirm] = useState(null)
  const [player, setPlayer] = useState(null)
  const [msg, setMsg] = useState(null)

  const list = projects.filter((p) => {
    if (q && !`${p.title} ${projectTopic(p)} ${p.project_id}`.toLowerCase().includes(q.toLowerCase())) return false
    if (filter === 'video') return !!p.final_video_url
    if (filter === 'wip') return !p.final_video_url
    return true
  })

  const rename = async (id, title) => {
    const r = await api(`/api/projects/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title }),
    })
    if (!r.ok) setMsg({ text: `Không đổi được tên: ${await apiError(r)}`, error: true })
    else onRenamed?.(id, title)
    refresh()
  }

  const doDelete = async () => {
    const p = confirm
    setConfirm(null)
    const r = await api(`/api/projects/${p.project_id}`, { method: 'DELETE' })
    if (!r.ok) setMsg({ text: `Không xoá được: ${await apiError(r)}`, error: true })
    else {
      setMsg({ text: `Đã xoá dự án "${p.title}"` })
      onDeleted?.(p.project_id)
    }
    refresh()
  }

  return (
    <div className="flex-1 min-h-0 p-3 flex flex-col">
      <section className="panel flex flex-col min-h-0 flex-1">
        <div className="panel-header">
          <span className="panel-title">Dự án đã lưu ({projects.length})</span>
          <div className="flex items-center gap-2">
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Tìm dự án"
              aria-label="Tìm dự án"
              className="input !w-56 !py-1"
            />
            <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Lọc dự án" className="input !w-auto !py-1">
              <option value="all">Tất cả</option>
              <option value="video">Đã có video</option>
              <option value="wip">Chưa có video</option>
            </select>
            <button onClick={refresh} className="btn btn-sm">
              {loading ? 'Đang tải...' : 'Làm mới'}
            </button>
          </div>
        </div>

        {(msg || error) && (
          <div role="status" className={`notice mx-3 mt-3 ${!msg || msg.error ? 'notice-error' : ''}`}>
            <span>{msg?.text || error}</span>
            {msg && (
              <button onClick={() => setMsg(null)} className="link shrink-0">
                Đóng
              </button>
            )}
          </div>
        )}

        <div className="flex-1 min-h-0 overflow-auto">
          {list.length === 0 ? (
            <div className="empty">
              {projects.length ? 'Không có dự án phù hợp.' : 'Chưa có dự án nào. Mỗi lần tạo ảnh/video sẽ lưu thành một dự án.'}
            </div>
          ) : (
            <table className="table">
              <thead className="sticky top-0 z-10">
                <tr>
                  <th>Hình</th>
                  <th>Tên dự án</th>
                  <th>Ngày tạo</th>
                  <th className="num">Ảnh</th>
                  <th className="num">Lời thoại</th>
                  <th className="num">Giọng đọc</th>
                  <th>Video</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {list.map((p) => (
                  <ProjectRow
                    key={p.project_id}
                    p={p}
                    active={p.project_id === activeProjectId}
                    onOpen={onOpen}
                    onDelete={setConfirm}
                    onRename={rename}
                    onPlay={setPlayer}
                  />
                ))}
              </tbody>
            </table>
          )}
        </div>
      </section>

      {confirm && (
        <div className="modal-backdrop" onClick={() => setConfirm(null)}>
          <div className="panel p-4 max-w-md w-full" role="dialog" aria-modal="true" aria-label="Xoá dự án" onClick={(e) => e.stopPropagation()}>
            <h2 className="font-semibold text-neutral-900 mb-2">Xoá dự án?</h2>
            <p>
              Dự án "{confirm.title}" cùng toàn bộ ảnh, giọng đọc và video sẽ bị xoá. Không thể khôi phục lại.
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button onClick={() => setConfirm(null)} className="btn">
                Huỷ
              </button>
              <button onClick={doDelete} className="btn btn-danger">
                Xoá
              </button>
            </div>
          </div>
        </div>
      )}

      {player && (
        <div className="modal-backdrop" onClick={() => setPlayer(null)}>
          <div className="panel max-w-5xl w-full" role="dialog" aria-modal="true" aria-label={player.title} onClick={(e) => e.stopPropagation()}>
            <div className="panel-header">
              <span className="panel-title">{player.title}</span>
              <button onClick={() => setPlayer(null)} className="btn btn-sm">
                Đóng
              </button>
            </div>
            <video src={player.final_video_url} controls autoPlay className="max-h-[75vh] w-full bg-black" />
          </div>
        </div>
      )}
    </div>
  )
}

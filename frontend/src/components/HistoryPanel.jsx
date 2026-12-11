import { useEffect, useState } from 'react'
import {
  History, RefreshCw, Search, FolderOpen, Download, Captions, Trash2, Film, ImageOff, Mic, Images,
  Clapperboard, Loader2, Pencil, Check, X, Play, FileText,
} from 'lucide-react'
import { downloadName, fmtDateTime } from '../hooks/useProjects'
import { apiError } from '../hooks/useTask'
import { api } from '../api'

const fmt = (s) => (s ? `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}` : '')

const SOURCE = { gemini: 'Gemini', groq: 'Groq AI', cloudflare: 'Cloudflare AI', mock: 'Mock', manual: 'Nhập tay', import: 'Manual / Claude Import' }

function Stat({ icon: Icon, value, total, label, tone }) {
  const full = total > 0 && value >= total
  return (
    <span
      className={`inline-flex items-center gap-1 ${value ? (full ? tone : 'text-amber-400') : 'text-zinc-600'}`}
      title={label}
    >
      <Icon className="size-3.5" />
      {value}
      {total ? `/${total}` : ''}
    </span>
  )
}

function ProjectCard({ p, active, onOpen, onDelete, onRename, onPlay }) {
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

  return (
    <div
      className={`panel overflow-hidden flex flex-col hover:border-zinc-700 transition ${
        active ? 'ring-1 ring-violet-500/50 border-violet-500/40' : ''
      }`}
    >
      <button
        type="button"
        onClick={() => (p.final_video_url ? onPlay(p) : onOpen(p))}
        className="relative aspect-video bg-zinc-950 grid place-items-center overflow-hidden group"
        title={p.final_video_url ? 'Xem video thành phẩm' : 'Mở dự án'}
      >
        {p.thumbnail_url && p.thumbnail_type === 'image' ? (
          <img src={p.thumbnail_url} alt="" loading="lazy" className="absolute inset-0 size-full object-cover group-hover:scale-[1.03] transition" />
        ) : p.thumbnail_url ? (
          <Film className="size-8 text-sky-400" />
        ) : (
          <ImageOff className="size-8 text-zinc-700" />
        )}
        {p.final_video_url && (
          <span className="absolute inset-0 grid place-items-center bg-black/0 group-hover:bg-black/40 transition">
            <span className="size-11 rounded-full bg-black/60 grid place-items-center opacity-80 group-hover:opacity-100">
              <Play className="size-5 fill-white text-white ml-0.5" />
            </span>
          </span>
        )}
        <span className="absolute top-2 left-2 flex gap-1">
          {active && <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-violet-600 text-white">Đang làm</span>}
          {p.running && (
            <span className="flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-amber-500 text-black">
              <Loader2 className="size-3 animate-spin" /> Đang chạy
            </span>
          )}
        </span>
        {p.final_duration && (
          <span className="absolute bottom-2 right-2 px-1.5 py-0.5 rounded text-[11px] font-mono bg-black/70 text-white">
            {fmt(p.final_duration)}
          </span>
        )}
      </button>

      <div className="p-3 flex-1 flex flex-col gap-2">
        {editing ? (
          <div className="flex gap-1">
            <input
              autoFocus
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              onKeyDown={(e) => (e.key === 'Enter' ? save() : e.key === 'Escape' && setEditing(false))}
              className="input !py-1 text-sm"
            />
            <button onClick={save} disabled={busy} className="p-1.5 rounded bg-violet-600 text-white" aria-label="Lưu tên">
              <Check className="size-3.5" />
            </button>
            <button onClick={() => setEditing(false)} className="p-1.5 rounded bg-zinc-800" aria-label="Huỷ">
              <X className="size-3.5" />
            </button>
          </div>
        ) : (
          <div className="flex items-start gap-1 group/title">
            <h3 className="flex-1 text-sm font-medium text-zinc-100 line-clamp-2" title={p.topic || p.title}>
              {p.title}
            </h3>
            <button
              onClick={() => setEditing(true)}
              className="opacity-0 group-hover/title:opacity-100 text-zinc-500 hover:text-zinc-200"
              aria-label="Đổi tên dự án"
            >
              <Pencil className="size-3.5" />
            </button>
          </div>
        )}
        <div className="text-[11px] text-zinc-500 flex flex-wrap gap-x-2">
          <span>{fmtDateTime(p.created_at)}</span>
          <span className="font-mono text-zinc-600">{p.project_id}</span>
        </div>
        <div className="flex items-center gap-3 text-xs">
          <Stat icon={Images} value={p.media_count} total={p.scene_count} label="Ảnh/clip" tone="text-emerald-400" />
          <Stat icon={FileText} value={p.narration_count} total={p.scene_count} label="Lời thoại" tone="text-zinc-300" />
          <Stat icon={Mic} value={p.audio_count} total={p.scene_count} label="Voice" tone="text-sky-400" />
          <span className={p.final_video_url ? 'text-violet-300 inline-flex items-center gap-1' : 'text-zinc-600 inline-flex items-center gap-1'} title="Video cuối">
            <Clapperboard className="size-3.5" /> {p.final_video_url ? 'Có video' : 'Chưa ghép'}
          </span>
        </div>
        <div className="text-[11px] text-zinc-600 truncate">
          {[p.model, p.aspect_ratio, SOURCE[p.script_source] || null, p.voice].filter(Boolean).join(' · ')}
        </div>

        <div className="mt-auto pt-2 flex items-center gap-1.5">
          <button
            onClick={() => onOpen(p)}
            className="flex-1 flex items-center justify-center gap-1.5 h-8 rounded-md bg-violet-600 hover:bg-violet-500 text-white text-xs font-semibold"
          >
            <FolderOpen className="size-3.5" /> Mở dự án
          </button>
          {p.final_video_url && (
            <a
              href={p.final_video_url}
              download={downloadName(p.title, p.project_id, 'mp4')}
              className="flex items-center gap-1 h-8 px-2.5 rounded-md bg-zinc-800 hover:bg-zinc-700 text-xs text-zinc-200"
              title="Tải video .mp4"
            >
              <Download className="size-3.5" /> MP4
            </a>
          )}
          {p.final_srt_url && (
            <a
              href={p.final_srt_url}
              download={downloadName(p.title, p.project_id, 'srt')}
              className="flex items-center gap-1 h-8 px-2.5 rounded-md bg-zinc-800 hover:bg-zinc-700 text-xs text-zinc-200"
              title="Tải phụ đề .srt"
            >
              <Captions className="size-3.5" /> SRT
            </a>
          )}
          <button
            onClick={() => onDelete(p)}
            disabled={p.running}
            className="h-8 px-2.5 rounded-md bg-zinc-800 hover:bg-red-600/80 text-zinc-300 hover:text-white disabled:opacity-40"
            title={p.running ? 'Đang có tác vụ chạy' : 'Xoá dự án'}
            aria-label="Xoá dự án"
          >
            <Trash2 className="size-3.5" />
          </button>
        </div>
      </div>
    </div>
  )
}

export default function HistoryPanel({ projectsApi, activeProjectId, onOpen, onDeleted }) {
  const { projects, loading, error, refresh } = projectsApi
  const [q, setQ] = useState('')
  const [filter, setFilter] = useState('all')
  const [confirm, setConfirm] = useState(null)
  const [player, setPlayer] = useState(null)
  const [msg, setMsg] = useState(null)

  const list = projects.filter((p) => {
    if (q && !`${p.title} ${p.topic || ''} ${p.project_id}`.toLowerCase().includes(q.toLowerCase())) return false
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
    if (!r.ok) setMsg(await apiError(r))
    refresh()
  }

  const doDelete = async () => {
    const p = confirm
    setConfirm(null)
    const r = await api(`/api/projects/${p.project_id}`, { method: 'DELETE' })
    if (!r.ok) setMsg(`Không xoá được: ${await apiError(r)}`)
    else {
      setMsg(`Đã xoá dự án "${p.title}"`)
      onDeleted?.(p.project_id)
    }
    refresh()
  }

  return (
    <div className="flex-1 min-h-0 p-3 flex flex-col gap-3">
      <section className="panel flex flex-col min-h-0 flex-1">
        <div className="panel-header">
          <span className="flex items-center gap-2">
            <History className="size-3.5" /> Dự án đã lưu (SQLite)
            <span className="normal-case tracking-normal font-medium text-violet-400">{projects.length} dự án</span>
          </span>
          <div className="flex items-center gap-2 normal-case tracking-normal font-normal">
            <div className="flex items-center gap-1.5 px-2 h-7 rounded-md bg-zinc-950 border border-zinc-800">
              <Search className="size-3.5 text-zinc-500" />
              <input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Tìm dự án..."
                className="w-48 bg-transparent text-xs text-zinc-200 outline-none placeholder:text-zinc-600"
              />
            </div>
            <select value={filter} onChange={(e) => setFilter(e.target.value)} className="h-7 px-2 rounded-md bg-zinc-950 border border-zinc-800 text-xs text-zinc-300">
              <option value="all">Tất cả</option>
              <option value="video">Đã có video</option>
              <option value="wip">Đang làm dở</option>
            </select>
            <button onClick={refresh} className="p-1.5 rounded-md hover:bg-zinc-800 text-zinc-400" aria-label="Làm mới">
              <RefreshCw className={`size-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        {(msg || error) && (
          <div className="mx-3 mt-3 flex items-center justify-between gap-2 px-3 py-2 rounded-md text-xs bg-zinc-800/80 text-zinc-300">
            <span>{msg || error}</span>
            <button onClick={() => setMsg(null)} aria-label="Đóng thông báo">
              <X className="size-3.5" />
            </button>
          </div>
        )}

        <div className="flex-1 min-h-0 overflow-y-auto p-3">
          {list.length === 0 ? (
            <div className="h-full grid place-items-center text-center text-zinc-600">
              <div>
                <History className="size-10 mx-auto mb-3 text-zinc-700" />
                <p className="text-sm">{projects.length ? 'Không có dự án phù hợp' : 'Chưa có dự án nào'}</p>
                <p className="text-xs mt-1">Mỗi lần chạy lô Ảnh/Video sẽ tạo một dự án mới.</p>
              </div>
            </div>
          ) : (
            <div className="grid gap-3 grid-cols-[repeat(auto-fill,minmax(270px,1fr))]">
              {list.map((p) => (
                <ProjectCard
                  key={p.project_id}
                  p={p}
                  active={p.project_id === activeProjectId}
                  onOpen={onOpen}
                  onDelete={setConfirm}
                  onRename={rename}
                  onPlay={setPlayer}
                />
              ))}
            </div>
          )}
        </div>
      </section>

      {confirm && (
        <div className="fixed inset-0 z-50 bg-black/70 grid place-items-center p-6" onClick={() => setConfirm(null)}>
          <div className="panel p-5 max-w-md w-full" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <h3 className="font-semibold text-zinc-100 mb-2">Xoá dự án?</h3>
            <p className="text-sm text-zinc-400">
              Dự án <span className="text-zinc-200">"{confirm.title}"</span> cùng toàn bộ ảnh, voice và video trong{' '}
              <span className="font-mono text-xs">media/{confirm.project_id}/</span> sẽ bị xoá vĩnh viễn.
            </p>
            <div className="mt-5 flex justify-end gap-2">
              <button onClick={() => setConfirm(null)} className="h-9 px-4 rounded-md bg-zinc-800 hover:bg-zinc-700 text-sm">
                Huỷ
              </button>
              <button onClick={doDelete} className="h-9 px-4 rounded-md bg-red-600 hover:bg-red-500 text-white text-sm font-semibold">
                Xoá vĩnh viễn
              </button>
            </div>
          </div>
        </div>
      )}

      {player && (
        <div className="fixed inset-0 z-50 bg-black/85 grid place-items-center p-8" onClick={() => setPlayer(null)}>
          <div className="max-w-5xl w-full flex flex-col gap-3" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <span className="font-semibold">{player.title}</span>
              <button onClick={() => setPlayer(null)} className="p-1.5 rounded-md bg-zinc-800 hover:bg-zinc-700" aria-label="Đóng">
                <X className="size-4" />
              </button>
            </div>
            <video src={player.final_video_url} controls autoPlay className="max-h-[75vh] w-full rounded-lg bg-black" />
          </div>
        </div>
      )}
    </div>
  )
}

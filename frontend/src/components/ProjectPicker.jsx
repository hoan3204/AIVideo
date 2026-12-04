import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { ChevronDown, Check, Film, ImageOff, RefreshCw, FolderOpen, Search, Loader2 } from 'lucide-react'
import { fmtDateTime } from '../hooks/useProjects'

function Thumb({ p, className = 'w-16' }) {
  return (
    <div className={`${className} aspect-video shrink-0 rounded bg-zinc-950 border border-zinc-800 overflow-hidden grid place-items-center`}>
      {p?.thumbnail_url && p.thumbnail_type === 'image' ? (
        <img src={p.thumbnail_url} alt="" loading="lazy" className="size-full object-cover" />
      ) : p?.thumbnail_url ? (
        <Film className="size-4 text-sky-400" />
      ) : (
        <ImageOff className="size-4 text-zinc-700" />
      )}
    </div>
  )
}

function Meta({ p }) {
  return (
    <div className="min-w-0 flex-1 text-left">
      <div className="text-sm text-zinc-100 truncate">{p.title || p.project_id}</div>
      <div className="flex items-center gap-1.5 text-[11px] text-zinc-500 truncate">
        <span>{fmtDateTime(p.created_at)}</span>
        <span>·</span>
        <span className={p.media_count ? 'text-emerald-400/90' : ''}>{p.media_count} ảnh</span>
        <span>·</span>
        <span className={p.audio_count ? 'text-sky-400/90' : ''}>{p.audio_count} voice</span>
        {p.final_video_url && <span className="text-violet-300">· ✓ video</span>}
        {p.running && (
          <span className="flex items-center gap-0.5 text-amber-400">
            · <Loader2 className="size-3 animate-spin" /> đang chạy
          </span>
        )}
      </div>
      <div className="font-mono text-[10px] text-zinc-600">{p.project_id}</div>
    </div>
  )
}

/** Hộp chọn "Chọn Dự Án / Lô Ảnh" có ảnh xem trước và thời gian tạo. */
export default function ProjectPicker({ value, onChange, projects, onRefresh, loading, disabled, label = 'Chọn Dự Án / Lô Ảnh' }) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [pos, setPos] = useState(null)
  const ref = useRef(null)
  const btnRef = useRef(null)
  const menuRef = useRef(null)
  const current = projects.find((p) => p.project_id === value)

  // Danh sách hiển thị bằng position: fixed để không bị khung cuộn của cột cấu hình cắt mất
  useLayoutEffect(() => {
    if (!open) return
    const place = () => {
      const r = btnRef.current?.getBoundingClientRect()
      if (!r) return
      const width = Math.min(Math.max(r.width, 480), window.innerWidth - r.left - 12)
      const below = window.innerHeight - r.bottom - 12
      const maxHeight = Math.max(220, Math.min(460, below > 260 ? below : r.top - 12))
      const top = below > 260 ? r.bottom + 4 : Math.max(8, r.top - maxHeight - 4)
      setPos({ left: r.left, top, width, maxHeight })
    }
    place()
    window.addEventListener('resize', place)
    return () => window.removeEventListener('resize', place)
  }, [open])

  useEffect(() => {
    if (!open) return
    const close = (e) => !ref.current?.contains(e.target) && !menuRef.current?.contains(e.target) && setOpen(false)
    const esc = (e) => e.key === 'Escape' && setOpen(false)
    const onScroll = (e) => !menuRef.current?.contains(e.target) && setOpen(false)
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', esc)
    document.addEventListener('scroll', onScroll, true)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', esc)
      document.removeEventListener('scroll', onScroll, true)
    }
  }, [open])

  const list = projects.filter(
    (p) => !q || `${p.title} ${p.project_id} ${p.topic || ''}`.toLowerCase().includes(q.toLowerCase()),
  )

  return (
    <div ref={ref} className="relative min-w-0">
      <div className="field-label flex justify-between">
        <span className="flex items-center gap-1.5">
          <FolderOpen className="size-3.5" /> {label}
        </span>
        <button
          type="button"
          onClick={onRefresh}
          className="text-zinc-500 hover:text-zinc-200"
          title="Làm mới danh sách"
          aria-label="Làm mới danh sách dự án"
        >
          <RefreshCw className={`size-3.5 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </div>
      <button
        ref={btnRef}
        type="button"
        disabled={disabled}
        onClick={() => {
          setOpen((o) => !o)
          if (!open) onRefresh?.()
        }}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={label}
        className="w-full flex items-center gap-2.5 p-2 rounded-md bg-zinc-950 border border-zinc-800 hover:border-zinc-700 text-left disabled:opacity-60 focus:border-violet-500 outline-none"
      >
        {current ? (
          <>
            <Thumb p={current} />
            <Meta p={current} />
          </>
        ) : (
          <span className="flex-1 py-2.5 px-1 text-sm text-zinc-500">
            {value ? `Dự án ${value} (đang tải...)` : '— Chưa chọn dự án —'}
          </span>
        )}
        <ChevronDown className={`size-4 text-zinc-500 shrink-0 transition ${open ? 'rotate-180' : ''}`} />
      </button>

      {open && pos && (
        <div
          ref={menuRef}
          style={{ position: 'fixed', left: pos.left, top: pos.top, width: pos.width, maxHeight: pos.maxHeight }}
          className="z-50 flex flex-col rounded-lg border border-zinc-700 bg-zinc-900 shadow-2xl shadow-black/60"
        >
          <div className="p-2 border-b border-zinc-800 flex items-center gap-2">
            <Search className="size-3.5 text-zinc-500" />
            <input
              autoFocus
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Tìm theo tên, chủ đề, mã dự án..."
              className="flex-1 bg-transparent text-sm outline-none placeholder:text-zinc-600"
            />
          </div>
          <ul role="listbox" className="flex-1 min-h-0 overflow-y-auto p-1">
            {list.length === 0 && <li className="p-3 text-xs text-zinc-500">Không có dự án nào.</li>}
            {list.map((p) => (
              <li key={p.project_id}>
                <button
                  type="button"
                  role="option"
                  aria-selected={p.project_id === value}
                  onClick={() => {
                    onChange(p.project_id)
                    setOpen(false)
                  }}
                  className={`w-full flex items-center gap-2.5 p-2 rounded-md hover:bg-zinc-800 ${
                    p.project_id === value ? 'bg-violet-600/15 ring-1 ring-inset ring-violet-500/30' : ''
                  }`}
                >
                  <Thumb p={p} className="w-20" />
                  <Meta p={p} />
                  {p.project_id === value && <Check className="size-4 text-violet-400 shrink-0" />}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

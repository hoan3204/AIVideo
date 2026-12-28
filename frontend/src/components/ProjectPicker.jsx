import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { ChevronDown } from 'lucide-react'
import { fmtDateTime } from '../hooks/useProjects'

function Thumb({ p, className = 'w-16' }) {
  return (
    <div className={`${className} aspect-video shrink-0 bg-neutral-100 border border-neutral-300 overflow-hidden grid place-items-center text-xs text-neutral-600`}>
      {p?.thumbnail_url && p.thumbnail_type === 'image' ? (
        <img src={p.thumbnail_url} alt="" loading="lazy" className="size-full object-cover" />
      ) : p?.thumbnail_url ? (
        'Video'
      ) : (
        'Trống'
      )}
    </div>
  )
}

function Meta({ p }) {
  return (
    <div className="min-w-0 flex-1 text-left">
      <div className="text-neutral-900" title={p.title || p.project_id}>
        {p.title || p.project_id}
      </div>
      <div className="hint">{fmtDateTime(p.created_at)}</div>
      <div className="hint">
        {p.media_count} ảnh, {p.audio_count} giọng đọc{p.final_video_url && ', có video'}
        {p.running && <span className="text-primary"> (đang chạy)</span>}
      </div>
    </div>
  )
}

/** Hộp chọn dự án có ảnh xem trước và thời gian tạo. */
export default function ProjectPicker({ value, onChange, projects, onRefresh, loading, disabled, label = 'Dự án' }) {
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
      <div className="flex justify-between">
        <span className="field-label">{label}</span>
        <button type="button" onClick={onRefresh} className="link mb-1" aria-label="Làm mới danh sách dự án">
          {loading ? 'Đang tải...' : 'Làm mới'}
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
        className="input flex items-center gap-2.5 text-left"
      >
        {current ? (
          <>
            <Thumb p={current} />
            <Meta p={current} />
          </>
        ) : (
          <span className="flex-1 text-neutral-600">{value ? `Dự án ${value}` : 'Chưa chọn dự án'}</span>
        )}
        <ChevronDown className="size-4 text-neutral-600 shrink-0" />
      </button>

      {open && pos && (
        <div
          ref={menuRef}
          style={{ position: 'fixed', left: pos.left, top: pos.top, width: pos.width, maxHeight: pos.maxHeight }}
          className="z-50 flex flex-col rounded border border-neutral-400 bg-white"
        >
          <div className="p-2 border-b border-neutral-300">
            <input
              autoFocus
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Tìm theo tên, chủ đề, mã dự án"
              aria-label="Tìm dự án"
              className="input"
            />
          </div>
          <ul role="listbox" className="flex-1 min-h-0 overflow-y-auto">
            {list.length === 0 && <li className="p-3 text-neutral-600">Không có dự án nào.</li>}
            {list.map((p) => (
              <li key={p.project_id} className="border-b border-neutral-200 last:border-b-0">
                <button
                  type="button"
                  role="option"
                  aria-selected={p.project_id === value}
                  onClick={() => {
                    onChange(p.project_id)
                    setOpen(false)
                  }}
                  className={`w-full flex items-center gap-2.5 px-3 py-2 ${
                    p.project_id === value ? 'bg-primary-light' : 'hover:bg-neutral-100'
                  }`}
                >
                  <Thumb p={p} className="w-20" />
                  <Meta p={p} />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

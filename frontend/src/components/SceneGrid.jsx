import { useState } from 'react'
import { STATUS } from '../hooks/useJobRunner'

const STATUS_META = {
  [STATUS.pending]: ['Chờ', ''],
  [STATUS.processing]: ['Đang xử lý', 'badge-active'],
  [STATUS.done]: ['Hoàn thành', 'badge-done'],
  [STATUS.error]: ['Lỗi', 'badge-error'],
}

export function StatusBadge({ status }) {
  const [label, cls] = STATUS_META[status]
  return <span className={`badge ${cls}`}>{label}</span>
}

function Media({ scene, className }) {
  if (scene.media_type === 'video')
    return <video src={scene.media_url} className={className} muted loop autoPlay playsInline />
  return <img src={scene.media_url} alt={`Phân cảnh #${scene.index}`} className={className} />
}

function SceneCard({ scene, aspect, onOpen }) {
  const ratio = aspect === '9:16' ? 'aspect-[9/16]' : 'aspect-video'
  return (
    <div className="border border-neutral-300 rounded overflow-hidden flex flex-col">
      <div className="flex items-center justify-between px-2 py-1.5">
        <span className="font-medium">Cảnh {scene.index}</span>
        <StatusBadge status={scene.status} />
      </div>
      <button
        type="button"
        onClick={() => scene.media_url && onOpen(scene)}
        disabled={!scene.media_url}
        className={`relative ${ratio} bg-neutral-100 grid place-items-center overflow-hidden text-neutral-600`}
        title={scene.media_url ? 'Xem ảnh lớn' : undefined}
      >
        {scene.media_url ? (
          <Media scene={scene} className="absolute inset-0 size-full object-cover" />
        ) : scene.status === STATUS.processing ? (
          <span>{scene.progress ?? 0}%</span>
        ) : scene.status === STATUS.error ? (
          <span className="px-3 text-center text-xs text-error">{scene.error || 'Xử lý thất bại'}</span>
        ) : (
          <span className="text-xs">Chưa có ảnh</span>
        )}
        {scene.status === STATUS.processing && (
          <div className="progress absolute bottom-0 inset-x-0 !rounded-none">
            <div style={{ width: `${scene.progress ?? 0}%` }} />
          </div>
        )}
      </button>
      <p className="m-2 text-xs leading-4 text-neutral-700 line-clamp-2 h-8" title={scene.prompt}>
        {scene.prompt}
      </p>
    </div>
  )
}

export default function SceneGrid({ scenes, aspect }) {
  const [preview, setPreview] = useState(null)
  const count = (s) => scenes.filter((x) => x.status === s).length
  const done = count(STATUS.done)
  const pct = scenes.length ? Math.round(((done + count(STATUS.error)) / scenes.length) * 100) : 0

  return (
    <section className="panel flex flex-col min-h-0 h-full">
      <div className="panel-header">
        <span className="panel-title">Danh sách cảnh</span>
        {scenes.length > 0 && (
          <div className="flex flex-wrap items-center gap-x-3 text-neutral-600 tabular-nums">
            <span>Chờ: {count(STATUS.pending)}</span>
            <span>Đang chạy: {count(STATUS.processing)}</span>
            <span>Xong: {done}</span>
            <span>Lỗi: {count(STATUS.error)}</span>
            <div className="progress w-24">
              <div style={{ width: `${pct}%` }} />
            </div>
            <span className="w-9 text-right">{pct}%</span>
          </div>
        )}
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto p-3">
        {scenes.length === 0 ? (
          <div className="empty">Chưa có cảnh nào. Nhập prompt ở bên trái rồi nhấn "Bắt đầu".</div>
        ) : (
          <div
            className={`grid gap-3 ${
              aspect === '9:16'
                ? 'grid-cols-[repeat(auto-fill,minmax(160px,1fr))]'
                : 'grid-cols-[repeat(auto-fill,minmax(220px,1fr))]'
            }`}
          >
            {scenes.map((s) => (
              <SceneCard key={s.index} scene={s} aspect={aspect} onOpen={setPreview} />
            ))}
          </div>
        )}
      </div>

      {preview && (
        <div className="modal-backdrop" onClick={() => setPreview(null)}>
          <div
            className="panel max-w-5xl max-h-full overflow-y-auto"
            role="dialog"
            aria-modal="true"
            aria-label={`Cảnh ${preview.index}`}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="panel-header">
              <span className="panel-title">Cảnh {preview.index}</span>
              <div className="flex gap-2">
                <a href={preview.media_url} download={`scene_${preview.index}`} className="btn btn-sm">
                  Tải xuống
                </a>
                <button onClick={() => setPreview(null)} className="btn btn-sm">
                  Đóng
                </button>
              </div>
            </div>
            <div className="p-3 space-y-3">
              <Media scene={preview} className="max-h-[70vh] mx-auto object-contain" />
              <p className="max-w-3xl">{preview.prompt}</p>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}

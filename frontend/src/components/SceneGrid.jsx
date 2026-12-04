import { useState } from 'react'
import { Clock, Loader2, CheckCircle2, XCircle, LayoutGrid, ImageOff, X, Download } from 'lucide-react'
import { STATUS } from '../hooks/useJobRunner'

const STATUS_META = {
  [STATUS.pending]: { label: 'Chờ', icon: Clock, cls: 'bg-zinc-800 text-zinc-400 ring-zinc-700' },
  [STATUS.processing]: { label: 'Đang xử lý', icon: Loader2, cls: 'bg-sky-500/10 text-sky-400 ring-sky-500/30', spin: true },
  [STATUS.done]: { label: 'Hoàn thành', icon: CheckCircle2, cls: 'bg-emerald-500/10 text-emerald-400 ring-emerald-500/30' },
  [STATUS.error]: { label: 'Lỗi', icon: XCircle, cls: 'bg-red-500/10 text-red-400 ring-red-500/30' },
}

export function StatusBadge({ status }) {
  const m = STATUS_META[status]
  const Icon = m.icon
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium ring-1 ring-inset ${m.cls}`}>
      <Icon className={`size-3 ${m.spin ? 'animate-spin' : ''}`} />
      {m.label}
    </span>
  )
}

function Media({ scene, className }) {
  if (scene.media_type === 'video')
    return <video src={scene.media_url} className={className} muted loop autoPlay playsInline />
  return <img src={scene.media_url} alt={`Phân cảnh #${scene.index}`} className={className} />
}

function SceneCard({ scene, aspect, onOpen }) {
  const ratio = aspect === '9:16' ? 'aspect-[9/16]' : 'aspect-video'
  return (
    <div className="panel overflow-hidden flex flex-col group hover:border-zinc-700 transition">
      <div className="flex items-center justify-between px-2.5 h-9 border-b border-zinc-800">
        <span className="font-mono text-sm font-semibold text-zinc-300">#{scene.index}</span>
        <StatusBadge status={scene.status} />
      </div>
      <button
        type="button"
        onClick={() => scene.media_url && onOpen(scene)}
        className={`relative ${ratio} bg-zinc-950 grid place-items-center overflow-hidden ${scene.media_url ? 'cursor-zoom-in' : 'cursor-default'}`}
      >
        {scene.media_url ? (
          <Media scene={scene} className="absolute inset-0 size-full object-cover group-hover:scale-[1.02] transition" />
        ) : scene.status === STATUS.processing ? (
          <div className="flex flex-col items-center gap-2 text-sky-400">
            <Loader2 className="size-6 animate-spin" />
            <span className="text-xs font-mono">{scene.progress ?? 0}%</span>
          </div>
        ) : scene.status === STATUS.error ? (
          <div className="flex flex-col items-center gap-1.5 text-red-400/80 px-3 text-center">
            <XCircle className="size-6" />
            <span className="text-[11px]">{scene.error || 'Xử lý thất bại'}</span>
          </div>
        ) : (
          <ImageOff className="size-6 text-zinc-700" />
        )}
        {scene.status === STATUS.processing && (
          <div className="absolute bottom-0 inset-x-0 h-1 bg-zinc-800">
            <div className="h-full bg-sky-500 transition-all duration-200" style={{ width: `${scene.progress ?? 0}%` }} />
          </div>
        )}
      </button>
      <div className="px-2.5 py-2">
        <p className="text-xs leading-4 text-zinc-400 line-clamp-2 h-8" title={scene.prompt}>
          {scene.prompt}
        </p>
      </div>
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
        <span className="flex items-center gap-2">
          <LayoutGrid className="size-3.5" /> Phân cảnh
        </span>
        {scenes.length > 0 && (
          <div className="flex items-center gap-3 normal-case tracking-normal font-medium">
            <span className="text-zinc-500">Chờ {count(STATUS.pending)}</span>
            <span className="text-sky-400">Đang chạy {count(STATUS.processing)}</span>
            <span className="text-emerald-400">Xong {done}</span>
            <span className="text-red-400">Lỗi {count(STATUS.error)}</span>
            <div className="w-24 h-1.5 rounded-full bg-zinc-800 overflow-hidden">
              <div className="h-full bg-violet-500 transition-all" style={{ width: `${pct}%` }} />
            </div>
            <span className="text-zinc-300 w-8 text-right">{pct}%</span>
          </div>
        )}
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto p-3">
        {scenes.length === 0 ? (
          <div className="h-full grid place-items-center text-center">
            <div className="text-zinc-600">
              <LayoutGrid className="size-10 mx-auto mb-3 text-zinc-700" />
              <p className="text-sm">Chưa có phân cảnh nào</p>
              <p className="text-xs mt-1">Các thẻ #1, #2, #3... sẽ xuất hiện khi bạn bắt đầu chạy lô.</p>
            </div>
          </div>
        ) : (
          <div
            className={`grid gap-3 ${
              aspect === '9:16'
                ? 'grid-cols-[repeat(auto-fill,minmax(150px,1fr))]'
                : 'grid-cols-[repeat(auto-fill,minmax(230px,1fr))]'
            }`}
          >
            {scenes.map((s) => (
              <SceneCard key={s.index} scene={s} aspect={aspect} onOpen={setPreview} />
            ))}
          </div>
        )}
      </div>

      {preview && (
        <div
          className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm grid place-items-center p-8"
          onClick={() => setPreview(null)}
        >
          <div className="relative max-w-5xl max-h-full flex flex-col gap-3" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <span className="font-mono font-semibold">Phân cảnh #{preview.index}</span>
              <div className="flex gap-2">
                <a
                  href={preview.media_url}
                  download={`scene_${preview.index}`}
                  className="p-1.5 rounded-md bg-zinc-800 hover:bg-zinc-700"
                  title="Tải xuống"
                >
                  <Download className="size-4" />
                </a>
                <button onClick={() => setPreview(null)} className="p-1.5 rounded-md bg-zinc-800 hover:bg-zinc-700">
                  <X className="size-4" />
                </button>
              </div>
            </div>
            <Media scene={preview} className="max-h-[75vh] rounded-lg object-contain" />
            <p className="text-sm text-zinc-400 max-w-3xl">{preview.prompt}</p>
          </div>
        </div>
      )}
    </section>
  )
}

import { useEffect, useState } from 'react'
import {
  Clapperboard, Play, Square, RefreshCw, Download, Captions, Move, Layers, Film,
  Image as ImageIcon, Music, CheckCircle2, AlertTriangle, RectangleHorizontal, RectangleVertical, Wand2,
} from 'lucide-react'
import ConsoleLog from './ConsoleLog'
import ProjectPicker from './ProjectPicker'
import { Segmented } from './PromptForm'
import { StatusBadge } from './SceneGrid'
import { STATUS } from '../hooks/useJobRunner'
import { usePersistentState, useTask } from '../hooks/useTask'
import { fetchProject } from '../hooks/useProjects'

function Toggle({ checked, onChange, disabled, icon: Icon, label, hint }) {
  return (
    <label className={`flex items-start gap-3 ${disabled ? 'opacity-60' : 'cursor-pointer'}`}>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`mt-0.5 relative w-9 h-5 shrink-0 rounded-full transition ${checked ? 'bg-violet-600' : 'bg-zinc-700'}`}
      >
        <span
          className={`absolute top-0.5 size-4 rounded-full bg-white shadow transition-all ${checked ? 'left-[18px]' : 'left-0.5'}`}
        />
      </button>
      <span>
        <span className="flex items-center gap-1.5 text-sm text-zinc-200">
          <Icon className="size-3.5 text-zinc-400" /> {label}
        </span>
        <span className="block text-[11px] text-zinc-600">{hint}</span>
      </span>
    </label>
  )
}

const PLACEHOLDER = '$ Sẵn sàng. Chọn project rồi nhấn "Ghép Video".'

const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`

export default function RenderPanel({ projectId, setProjectId, projectsApi, active, onChanged }) {
  const [cfg, setCfg] = usePersistentState('avs.render.cfg', {
    aspect: 'auto',
    subtitles: true,
    motion: true,
    concurrency: 2,
  })
  const [detail, setDetail] = useState(null)
  const task = useTask()
  const set = (k) => (v) => setCfg((c) => ({ ...c, [k]: v }))

  // đổi dự án -> bỏ tiến độ / video của lần ghép trước (thuộc dự án khác)
  useEffect(() => {
    task.reset()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId])

  // tải lại tài nguyên khi: đổi dự án, mở tab, ghép xong
  useEffect(() => {
    if (!projectId) {
      setDetail(null)
      return
    }
    if (task.running) return
    let alive = true
    fetchProject(projectId)
      .then((d) => alive && setDetail(d))
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [projectId, task.running, active])

  useEffect(() => {
    if (task.status && task.status !== 'running') onChanged?.()
  }, [task.status, onChanged])

  const scenes = detail?.scenes ?? []
  const withAudio = scenes.filter((s) => s.audio_url)
  const missingMedia = withAudio.filter((s) => !s.media_url).length
  const videoUrl = task.result?.video_url || (!task.running ? detail?.final_video_url : null)
  const srtUrl = task.result?.srt_url || (!task.running ? detail?.final_srt_url : null)
  const segDone = task.scenes.filter((s) => s.status === STATUS.done).length
  const pct = task.scenes.length
    ? Math.round(task.scenes.reduce((a, s) => a + (s.status === STATUS.done ? 100 : s.progress || 0), 0) / task.scenes.length)
    : 0

  const run = () =>
    task.start('/api/render', {
      project_id: projectId,
      aspect_ratio: cfg.aspect,
      subtitles: cfg.subtitles,
      motion: cfg.motion,
      concurrency: cfg.concurrency,
    })

  return (
    <div className="flex-1 min-h-0 p-3 grid gap-3 grid-cols-[340px_minmax(0,1fr)] grid-rows-[minmax(0,1fr)_200px]">
      {/* Cấu hình */}
      <section className="panel flex flex-col min-h-0 row-span-2">
        <div className="panel-header">
          <span className="flex items-center gap-2">
            <Clapperboard className="size-3.5" /> Cấu hình hậu kỳ
          </span>
          <span className="normal-case tracking-normal font-medium text-zinc-500">FFmpeg</span>
        </div>
        <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-4">
          <ProjectPicker
            value={projectId}
            onChange={setProjectId}
            projects={projectsApi.projects}
            onRefresh={projectsApi.refresh}
            loading={projectsApi.loading}
            disabled={task.running}
          />
          {projectsApi.error && <p className="-mt-2 text-[11px] text-red-400">{projectsApi.error}</p>}

          {detail && (
            <div className="rounded-md border border-zinc-800 bg-zinc-950/50">
              <div className="px-2.5 py-1.5 border-b border-zinc-800 text-[11px] text-zinc-500 flex justify-between">
                <span>Tài nguyên theo cảnh</span>
                <span>
                  <span className="text-zinc-300">{withAudio.length}</span> cảnh sẽ được ghép
                </span>
              </div>
              <div className="max-h-48 overflow-y-auto divide-y divide-zinc-800/70">
                {scenes.length === 0 && <p className="p-2.5 text-[11px] text-zinc-600">Project trống.</p>}
                {scenes.map((s) => (
                  <div key={s.index} className="flex items-center gap-2 px-2.5 py-1.5 text-xs">
                    <span className="font-mono w-8 text-zinc-400">#{s.index}</span>
                    <div className="w-14 aspect-video rounded bg-zinc-900 overflow-hidden grid place-items-center shrink-0">
                      {s.media_type === 'image' ? (
                        <img src={s.media_url} alt="" className="size-full object-cover" />
                      ) : s.media_type === 'video' ? (
                        <Film className="size-3.5 text-sky-400" />
                      ) : (
                        <ImageIcon className="size-3.5 text-zinc-700" />
                      )}
                    </div>
                    <span className={`flex items-center gap-1 ${s.media_url ? 'text-emerald-400' : 'text-amber-400'}`}>
                      {s.media_url ? <CheckCircle2 className="size-3" /> : <AlertTriangle className="size-3" />}
                      {s.media_type === 'video' ? 'clip' : 'ảnh'}
                    </span>
                    <span className={`flex items-center gap-1 ${s.audio_url ? 'text-emerald-400' : 'text-zinc-600'}`}>
                      <Music className="size-3" /> {s.audio_url ? 'audio' : 'thiếu'}
                    </span>
                  </div>
                ))}
              </div>
              {(missingMedia > 0 || withAudio.length === 0) && (
                <p className="px-2.5 py-1.5 border-t border-zinc-800 text-[11px] text-amber-400">
                  {withAudio.length === 0
                    ? 'Chưa có audio — hãy tạo Voice cho project này trước.'
                    : `${missingMedia} cảnh thiếu ảnh/clip sẽ dùng ảnh giữ chỗ.`}
                </p>
              )}
            </div>
          )}

          <div>
            <label className="field-label">Khung hình đầu ra</label>
            <Segmented
              value={cfg.aspect}
              onChange={set('aspect')}
              disabled={task.running}
              options={[
                { value: 'auto', label: 'Tự động', icon: Wand2 },
                { value: '16:9', label: '16:9', icon: RectangleHorizontal },
                { value: '9:16', label: '9:16', icon: RectangleVertical },
              ]}
            />
          </div>

          <div className="space-y-3">
            <Toggle
              checked={cfg.subtitles}
              onChange={set('subtitles')}
              disabled={task.running}
              icon={Captions}
              label="Chèn phụ đề"
              hint="Đốt phụ đề .srt (từ bước Voice) vào video"
            />
            <Toggle
              checked={cfg.motion}
              onChange={set('motion')}
              disabled={task.running}
              icon={Move}
              label="Hiệu ứng zoom / pan (Ken Burns)"
              hint="Ảnh tĩnh tự zoom vào, zoom ra, lia trái/phải luân phiên"
            />
          </div>

          <div>
            <label className="field-label flex justify-between">
              <span className="flex items-center gap-1.5">
                <Layers className="size-3.5" /> Số cảnh render song song
              </span>
              <span className="text-violet-400 font-semibold">{cfg.concurrency}</span>
            </label>
            <input
              type="range"
              min={1}
              max={4}
              value={cfg.concurrency}
              onChange={(e) => set('concurrency')(Number(e.target.value))}
              disabled={task.running}
              className="w-full accent-violet-500"
            />
          </div>
        </div>
        <div className="p-3 border-t border-zinc-800 grid grid-cols-[1fr_auto] gap-2 shrink-0">
          <button
            onClick={run}
            disabled={task.running || !projectId || withAudio.length === 0}
            className="flex items-center justify-center gap-2 h-10 rounded-md bg-violet-600 hover:bg-violet-500 text-white text-sm font-semibold transition disabled:opacity-40 disabled:hover:bg-violet-600"
          >
            <Play className="size-4 fill-current" /> Ghép Video
          </button>
          <button
            onClick={task.stop}
            disabled={!task.running}
            className="flex items-center justify-center gap-2 h-10 px-4 rounded-md bg-zinc-800 hover:bg-red-600/80 text-zinc-200 text-sm font-semibold transition disabled:opacity-40 disabled:hover:bg-zinc-800"
          >
            <Square className="size-3.5 fill-current" /> Dừng
          </button>
        </div>
      </section>

      {/* Video player + tiến độ */}
      <section className="panel flex flex-col min-h-0">
        <div className="panel-header">
          <span className="flex items-center gap-2">
            <Film className="size-3.5" /> Video thành phẩm
          </span>
          {task.scenes.length > 0 && (
            <div className="flex items-center gap-3 normal-case tracking-normal font-medium">
              <span className="text-emerald-400">
                Cảnh {segDone}/{task.scenes.length}
              </span>
              <div className="w-28 h-1.5 rounded-full bg-zinc-800 overflow-hidden">
                <div className="h-full bg-violet-500 transition-all" style={{ width: `${pct}%` }} />
              </div>
              <span className="text-zinc-300 w-8 text-right">{pct}%</span>
            </div>
          )}
        </div>
        <div className="flex-1 min-h-0 flex flex-col gap-3 p-3">
          <div className="flex-1 min-h-0 rounded-lg bg-black grid place-items-center overflow-hidden">
            {videoUrl ? (
              <video key={videoUrl} src={videoUrl} controls className="max-w-full max-h-full" />
            ) : task.running ? (
              <div className="text-center text-sky-400">
                <RefreshCw className="size-8 mx-auto mb-2 animate-spin" />
                <p className="text-sm">Đang ghép video... {pct}%</p>
              </div>
            ) : (
              <div className="text-center text-zinc-600">
                <Clapperboard className="size-10 mx-auto mb-3 text-zinc-700" />
                <p className="text-sm">Chưa có video</p>
                <p className="text-xs mt-1">Chọn project đã có Ảnh + Voice rồi nhấn "Ghép Video".</p>
              </div>
            )}
          </div>

          {task.scenes.length > 0 && (
            <div className="flex gap-1.5 overflow-x-auto pb-1 shrink-0">
              {task.scenes.map((s) => (
                <div key={s.index} className="shrink-0 w-28 rounded-md border border-zinc-800 bg-zinc-950/50 p-1.5">
                  <div className="flex items-center justify-between mb-1">
                    <span className="font-mono text-[11px] text-zinc-400">#{s.index}</span>
                    {s.duration != null && <span className="text-[10px] text-zinc-500">{s.duration.toFixed(1)}s</span>}
                  </div>
                  <StatusBadge status={s.status} />
                  <div className="mt-1.5 h-1 rounded-full bg-zinc-800 overflow-hidden">
                    <div
                      className={`h-full transition-all ${s.status === STATUS.error ? 'bg-red-500' : 'bg-sky-500'}`}
                      style={{ width: `${s.status === STATUS.done ? 100 : s.progress || 0}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}

          {videoUrl && (
            <div className="flex items-center justify-between gap-3 shrink-0">
              <div className="text-xs text-zinc-500 flex gap-3">
                {task.result ? (
                  <>
                    <span>{fmt(task.result.duration)}</span>
                    <span>
                      {task.result.width}×{task.result.height}
                    </span>
                    <span>{task.result.size_mb} MB</span>
                    <span>{task.result.scenes} cảnh</span>
                  </>
                ) : (
                  <span>final_video.mp4 (lần ghép trước)</span>
                )}
              </div>
              <div className="flex gap-2">
                {srtUrl && (
                  <a
                    href={srtUrl}
                    download="final_video.srt"
                    className="flex items-center gap-1.5 px-3 h-9 rounded-md bg-zinc-800 hover:bg-zinc-700 text-zinc-200 text-sm"
                  >
                    <Captions className="size-4" /> Phụ đề (.srt)
                  </a>
                )}
                <a
                  href={videoUrl}
                  download="final_video.mp4"
                  className="flex items-center gap-2 px-4 h-9 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-semibold"
                >
                  <Download className="size-4" /> Tải Video (.mp4)
                </a>
              </div>
            </div>
          )}
        </div>
      </section>

      <ConsoleLog logs={task.logs} onClear={task.clearLogs} running={task.running} placeholder={PLACEHOLDER} />
    </div>
  )
}

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Mic, Play, Square, Plus, Trash2, Gauge, Layers, Download, ListRestart, AudioLines, ImageOff, Film,
  AlertTriangle, FileText,
} from 'lucide-react'
import ConsoleLog from './ConsoleLog'
import ProjectPicker from './ProjectPicker'
import { StatusBadge } from './SceneGrid'
import { STATUS } from '../hooks/useJobRunner'
import { usePersistentState, useTask } from '../hooks/useTask'
import { fetchProject } from '../hooks/useProjects'
import { api } from '../api'

const FALLBACK_VOICES = [
  { id: 'vi-VN-HoaiMyNeural', label: 'Hoài My (Nữ · Tiếng Việt)', lang: 'vi' },
  { id: 'vi-VN-NamMinhNeural', label: 'Nam Minh (Nam · Tiếng Việt)', lang: 'vi' },
  { id: 'en-US-JennyNeural', label: 'Jenny (Female · English US)', lang: 'en' },
  { id: 'en-US-GuyNeural', label: 'Guy (Male · English US)', lang: 'en' },
]

const PLACEHOLDER = '$ Sẵn sàng. Chọn dự án rồi nhấn "Tạo Voice Hàng Loạt".'

const fmtDur = (s) => (s == null ? '' : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`)

/** Dòng lời thoại theo đúng số thứ tự cảnh của dự án (khớp với ảnh scene_XXX) */
const rowsFromDetail = (d) => d.scenes.map((s) => ({ index: s.index, text: s.narration || '' }))

export default function VoicePanel({ projectId, setProjectId, projectsApi, scriptNarrations, active, onChanged }) {
  const [voices, setVoices] = useState(FALLBACK_VOICES)
  const [cfg, setCfg] = usePersistentState('avs.voice.cfg', { voice: 'vi-VN-HoaiMyNeural', rate: 0, concurrency: 3 })
  const [detail, setDetail] = useState(null)
  const [rows, setRows] = useState([])
  const dirty = useRef(false) // người dùng đã sửa lời thoại -> không ghi đè khi tải lại dữ liệu
  const loadedFor = useRef(undefined)
  const task = useTask()
  const set = (k) => (v) => setCfg((c) => ({ ...c, [k]: v }))

  useEffect(() => {
    api('/api/voices')
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then(setVoices)
      .catch(() => {})
  }, [])

  const load = useCallback(async () => {
    if (!projectId) {
      setDetail(null)
      if (loadedFor.current !== null) {
        loadedFor.current = null
        dirty.current = false
        setRows([])
      }
      return
    }
    try {
      const d = await fetchProject(projectId)
      if (!d) {
        setDetail(null)
        return
      }
      setDetail(d)
      if (loadedFor.current !== projectId || !dirty.current) {
        loadedFor.current = projectId
        dirty.current = false
        setRows(rowsFromDetail(d))
      }
    } catch {
      /* backend offline */
    }
  }, [projectId])

  // đổi dự án -> bỏ trạng thái của lần chạy trước (thuộc dự án khác)
  useEffect(() => {
    task.reset()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId])

  // tải lại khi: đổi dự án, mở tab, voice chạy xong
  useEffect(() => {
    if (!task.running) load()
  }, [load, active, task.running])

  useEffect(() => {
    if (task.status && task.status !== 'running') onChanged?.()
  }, [task.status, onChanged])

  // tự chọn giọng theo ngôn ngữ kịch bản của dự án
  const language = detail?.language
  useEffect(() => {
    if (!language) return
    setCfg((c) => {
      const cur = voices.find((v) => v.id === c.voice)
      if (cur?.lang === language) return c
      const first = voices.find((v) => v.lang === language)
      return first ? { ...c, voice: first.id } : c
    })
  }, [language, voices, setCfg])

  const sceneOf = useMemo(() => Object.fromEntries((detail?.scenes ?? []).map((s) => [s.index, s])), [detail])
  const byIndex = useMemo(() => Object.fromEntries(task.scenes.map((s) => [s.index, s])), [task.scenes])
  const items = rows.filter((r) => r.text.trim()).map((r) => ({ index: r.index, text: r.text }))
  const doneCount = task.scenes.filter((s) => s.status === STATUS.done).length
  const totalDur = rows.reduce((a, r) => a + (byIndex[r.index]?.duration ?? sceneOf[r.index]?.audio_duration ?? 0), 0)
  const mediaCount = detail?.media_count ?? 0
  const emptyRows = rows.filter((r) => !r.text.trim()).length

  const edit = (fn) => {
    dirty.current = true
    setRows(fn)
  }
  const setText = (index, text) => edit((rs) => rs.map((r) => (r.index === index ? { ...r, text } : r)))
  const removeRow = (index) => edit((rs) => rs.filter((r) => r.index !== index))
  const addRow = () => edit((rs) => [...rs, { index: Math.max(0, ...rs.map((r) => r.index)) + 1, text: '' }])
  const fillFromScript = () =>
    edit((rs) => {
      const base = rs.length ? rs : scriptNarrations.map((_, i) => ({ index: i + 1, text: '' }))
      return base.map((r, i) => ({ ...r, text: scriptNarrations[i] ?? r.text }))
    })

  const run = async () => {
    const data = await task.start(
      '/api/voice',
      { project_id: projectId, items, voice: cfg.voice, rate: cfg.rate, concurrency: cfg.concurrency },
      items.map((it) => ({ index: it.index, status: STATUS.pending, progress: 0 })),
    )
    if (data) {
      dirty.current = false
      if (data.project_id !== projectId) {
        loadedFor.current = data.project_id // giữ nguyên lời thoại vừa nhập khi dự án mới được tạo
        setProjectId(data.project_id)
      }
      onChanged?.()
    }
  }

  return (
    <div className="flex-1 min-h-0 p-3 grid gap-3 grid-cols-[340px_minmax(0,1fr)] grid-rows-[minmax(0,1fr)_200px]">
      {/* Cấu hình */}
      <section className="panel flex flex-col min-h-0 row-span-2">
        <div className="panel-header">
          <span className="flex items-center gap-2">
            <Mic className="size-3.5" /> Cấu hình giọng đọc
          </span>
          <span className="normal-case tracking-normal font-medium text-violet-400">{items.length} cảnh</span>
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
          {!projectId && (
            <p className="-mt-2 text-[11px] text-zinc-600">
              Chưa chọn dự án → sẽ tạo dự án mới chỉ có voice (không có ảnh).
            </p>
          )}
          {detail && mediaCount > 0 && rows.length !== mediaCount && (
            <p className="-mt-2 flex gap-1.5 text-[11px] text-amber-400">
              <AlertTriangle className="size-3.5 shrink-0" />
              Dự án có {mediaCount} ảnh nhưng {rows.length} dòng lời thoại.
            </p>
          )}

          <div>
            <label className="field-label">Giọng đọc (edge-tts)</label>
            <select
              value={cfg.voice}
              onChange={(e) => set('voice')(e.target.value)}
              disabled={task.running}
              className="input disabled:opacity-60"
            >
              {[
                ['vi', 'Tiếng Việt'],
                ['en', 'Tiếng Anh'],
              ].map(([lang, label]) => (
                <optgroup key={lang} label={label}>
                  {voices
                    .filter((v) => v.lang === lang)
                    .map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.label}
                      </option>
                    ))}
                </optgroup>
              ))}
            </select>
          </div>

          <div>
            <label className="field-label flex justify-between">
              <span className="flex items-center gap-1.5">
                <Gauge className="size-3.5" /> Tốc độ đọc
              </span>
              <span className="text-violet-400 font-semibold">
                {cfg.rate > 0 ? '+' : ''}
                {cfg.rate}%
              </span>
            </label>
            <input
              type="range"
              min={-50}
              max={50}
              step={5}
              value={cfg.rate}
              onChange={(e) => set('rate')(Number(e.target.value))}
              disabled={task.running}
              className="w-full accent-violet-500"
            />
          </div>

          <div>
            <label className="field-label flex justify-between">
              <span className="flex items-center gap-1.5">
                <Layers className="size-3.5" /> Số luồng song song
              </span>
              <span className="text-violet-400 font-semibold">{cfg.concurrency}</span>
            </label>
            <input
              type="range"
              min={1}
              max={5}
              value={cfg.concurrency}
              onChange={(e) => set('concurrency')(Number(e.target.value))}
              disabled={task.running}
              className="w-full accent-violet-500"
            />
          </div>

          <div className="grid gap-2">
            {detail && (
              <button
                type="button"
                onClick={() => {
                  dirty.current = false
                  setRows(rowsFromDetail(detail))
                }}
                disabled={task.running}
                className="w-full flex items-center justify-center gap-2 h-9 rounded-md bg-zinc-800 hover:bg-zinc-700 text-zinc-200 text-xs font-medium disabled:opacity-40"
              >
                <ListRestart className="size-3.5" /> Tải lại lời thoại đã lưu của dự án
              </button>
            )}
            <button
              type="button"
              onClick={fillFromScript}
              disabled={task.running || scriptNarrations.length === 0}
              className="w-full flex items-center justify-center gap-2 h-9 rounded-md bg-zinc-800 hover:bg-zinc-700 text-zinc-200 text-xs font-medium disabled:opacity-40"
            >
              <FileText className="size-3.5" /> Điền từ tab Kịch Bản hiện tại ({scriptNarrations.length})
            </button>
          </div>

          {(task.scenes.length > 0 || totalDur > 0) && (
            <div className="text-xs text-zinc-500 space-y-1">
              {task.scenes.length > 0 && (
                <div>
                  Hoàn thành: <span className="text-emerald-400">{doneCount}</span>/{task.scenes.length}
                </div>
              )}
              <div>
                Tổng thời lượng audio: <span className="text-zinc-200">{fmtDur(totalDur)}</span>
              </div>
            </div>
          )}
        </div>
        <div className="p-3 border-t border-zinc-800 grid grid-cols-[1fr_auto] gap-2 shrink-0">
          <button
            onClick={run}
            disabled={task.running || items.length === 0}
            className="flex items-center justify-center gap-2 h-10 rounded-md bg-violet-600 hover:bg-violet-500 text-white text-sm font-semibold transition disabled:opacity-40 disabled:hover:bg-violet-600"
          >
            <Play className="size-4 fill-current" /> Tạo Voice Hàng Loạt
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

      {/* Danh sách lời thoại theo cảnh, kèm ảnh của cảnh để đối chiếu */}
      <section className="panel flex flex-col min-h-0">
        <div className="panel-header">
          <span className="flex items-center gap-2">
            <AudioLines className="size-3.5" /> Lời thoại từng cảnh
            {emptyRows > 0 && (
              <span className="normal-case tracking-normal font-medium text-amber-400">
                {emptyRows} cảnh chưa có lời thoại (sẽ bỏ qua)
              </span>
            )}
          </span>
          <button
            onClick={addRow}
            disabled={task.running}
            className="flex items-center gap-1 normal-case tracking-normal font-medium text-violet-400 hover:text-violet-300 disabled:opacity-40"
          >
            <Plus className="size-3.5" /> Thêm cảnh
          </button>
        </div>
        <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-2">
          {rows.length === 0 && (
            <div className="h-full grid place-items-center text-center text-zinc-600">
              <div>
                <Mic className="size-10 mx-auto mb-3 text-zinc-700" />
                <p className="text-sm">Chưa có lời thoại</p>
                <p className="text-xs mt-1">
                  Chọn một dự án ở bên trái, hoặc nhấn "Thêm cảnh" để nhập tay.
                </p>
              </div>
            </div>
          )}
          {rows.map(({ index: idx, text }) => {
            const live = byIndex[idx]
            const saved = sceneOf[idx]
            const audio = live ? live.audio_url : saved?.audio_url
            const srt = live ? live.srt_url : saved?.srt_url
            const dur = live?.duration ?? (live ? null : saved?.audio_duration)
            const status = live?.status
            return (
              <div
                key={idx}
                className="grid grid-cols-[40px_112px_minmax(0,1fr)_280px] gap-3 items-start p-2.5 rounded-lg border border-zinc-800 bg-zinc-950/40"
              >
                <div className="pt-1 flex flex-col items-center gap-2">
                  <span className="font-mono text-sm font-semibold text-violet-300">#{idx}</span>
                  <button
                    onClick={() => removeRow(idx)}
                    disabled={task.running}
                    className="text-zinc-600 hover:text-red-400 disabled:opacity-30"
                    title="Bỏ cảnh này khỏi danh sách"
                  >
                    <Trash2 className="size-3.5" />
                  </button>
                </div>
                <div
                  className="aspect-video rounded-md bg-zinc-900 border border-zinc-800 overflow-hidden grid place-items-center"
                  title={saved?.image_prompt || 'Chưa có ảnh'}
                >
                  {saved?.media_url && saved.media_type === 'image' ? (
                    <img src={saved.media_url} alt={`Cảnh ${idx}`} loading="lazy" className="size-full object-cover" />
                  ) : saved?.media_url ? (
                    <Film className="size-4 text-sky-400" />
                  ) : (
                    <ImageOff className="size-4 text-zinc-700" />
                  )}
                </div>
                <textarea
                  value={text}
                  onChange={(e) => setText(idx, e.target.value)}
                  disabled={task.running}
                  rows={3}
                  placeholder="Nhập lời thoại cho cảnh này..."
                  className="input resize-y text-sm leading-relaxed disabled:opacity-60"
                />
                <div className="flex flex-col gap-1.5 min-w-0">
                  <div className="flex items-center justify-between gap-2 h-6">
                    {status ? (
                      <StatusBadge status={status} />
                    ) : audio ? (
                      <span className="text-[11px] text-zinc-500">Audio đã có</span>
                    ) : (
                      <span className="text-[11px] text-zinc-600">Chưa tạo</span>
                    )}
                    <span className="flex items-center gap-2 text-[11px] text-zinc-500">
                      {dur != null && <span>{fmtDur(dur)}</span>}
                      {srt && (
                        <a href={srt} download={`scene_${idx}.srt`} className="flex items-center gap-0.5 hover:text-zinc-200">
                          <Download className="size-3" /> SRT
                        </a>
                      )}
                    </span>
                  </div>
                  {audio ? (
                    <audio key={audio} src={audio} controls preload="none" className="w-full h-8" />
                  ) : status === STATUS.processing ? (
                    <div className="h-8 rounded-full bg-zinc-800 overflow-hidden">
                      <div className="h-full bg-sky-500/60 animate-pulse" style={{ width: `${live.progress || 10}%` }} />
                    </div>
                  ) : status === STATUS.error ? (
                    <p className="text-[11px] text-red-400 line-clamp-2" title={live.error}>
                      {live.error}
                    </p>
                  ) : null}
                </div>
              </div>
            )
          })}
        </div>
      </section>

      <ConsoleLog logs={task.logs} onClear={task.clearLogs} running={task.running} placeholder={PLACEHOLDER} />
    </div>
  )
}

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import ConsoleLog from './ConsoleLog'
import { RangeField } from './PromptForm'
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

const PLACEHOLDER = 'Chưa có nhật ký. Chọn dự án rồi nhấn "Tạo giọng đọc".'

const fmtDur = (s) => (s == null ? '' : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`)

/** Dòng lời thoại theo đúng số thứ tự cảnh của dự án (khớp với ảnh scene_XXX) */
const rowsFromDetail = (d) => d.scenes.map((s) => ({ index: s.index, text: s.narration || '' }))

export default function VoicePanel({ picker, projectId, onCreated, scriptNarrations, active, onChanged }) {
  const [voices, setVoices] = useState(FALLBACK_VOICES)
  const [cfg, setCfg] = usePersistentState('avs.voice.cfg', { voice: 'vi-VN-HoaiMyNeural', rate: 0, concurrency: 3, trimSilence: true })
  const trimSilence = cfg.trimSilence !== false // cấu hình lưu từ bản cũ chưa có mục này -> mặc định bật
  const [savedDetail, setDetail] = useState(null)
  const detail = savedDetail?.project_id === projectId ? savedDetail : null
  const [rows, setRows] = useState([])
  const dirty = useRef(false) // người dùng đã sửa lời thoại -> không ghi đè khi tải lại dữ liệu
  const loadedFor = useRef(undefined)
  const loadSeq = useRef(0)
  const task = useTask(projectId)
  const set = (k) => (v) => setCfg((c) => ({ ...c, [k]: v }))

  useEffect(() => {
    api('/api/voices')
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then(setVoices)
      .catch(() => {})
  }, [])

  const load = useCallback(async () => {
    const my = ++loadSeq.current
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
      if (my !== loadSeq.current) return // đã chuyển sang dự án khác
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
    if (!task.ownRunning) load()
  }, [load, active, task.ownRunning])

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
      // ghép theo số thứ tự cảnh để lời thoại không lệch với ảnh; thêm lại cảnh còn thiếu trong bảng
      const textOf = Object.fromEntries(rs.map((r) => [r.index, r.text]))
      scriptNarrations.forEach((t, i) => (textOf[i + 1] = t))
      return Object.keys(textOf)
        .map(Number)
        .sort((x, y) => x - y)
        .map((index) => ({ index, text: textOf[index] }))
    })

  const run = async () => {
    const data = await task.start(
      '/api/voice',
      { project_id: projectId, items, voice: cfg.voice, rate: cfg.rate, concurrency: cfg.concurrency, trim_silence: trimSilence },
      items.map((it) => ({ index: it.index, status: STATUS.pending, progress: 0 })),
    )
    if (data) {
      dirty.current = false
      if (data.project_id !== projectId) {
        loadedFor.current = data.project_id // giữ nguyên lời thoại vừa nhập khi dự án mới được tạo
        onCreated(data.project_id)
      }
      onChanged?.()
    }
  }

  return (
    <div className="flex-1 min-h-0 p-3 grid gap-3 grid-cols-[320px_minmax(0,1fr)] grid-rows-[minmax(0,1fr)_180px]">
      {/* Cấu hình */}
      <section className="panel flex flex-col min-h-0 row-span-2">
        <div className="panel-header">
          <span className="panel-title">Thiết lập giọng đọc</span>
          <span className="text-neutral-600">{rows.length} cảnh</span>
        </div>
        <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-4">
          <div>
            {picker}
            {!projectId && <p className="hint mt-1">Nếu không chọn, hệ thống tạo dự án mới chỉ có giọng đọc.</p>}
            {detail && mediaCount > 0 && rows.length !== mediaCount && (
              <p className="mt-1 text-xs font-medium text-neutral-900">
                Chú ý: dự án có {mediaCount} ảnh nhưng {rows.length} dòng lời thoại.
              </p>
            )}
          </div>

          <label className="block">
            <span className="field-label">Giọng đọc</span>
            <select value={cfg.voice} onChange={(e) => set('voice')(e.target.value)} disabled={task.running} className="input">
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
          </label>

          <RangeField
            label="Tốc độ đọc"
            display={`${cfg.rate > 0 ? '+' : ''}${cfg.rate}%`}
            min={-50}
            max={50}
            step={5}
            value={cfg.rate}
            onChange={set('rate')}
            disabled={task.running}
          />

          <label className={`flex items-start gap-2 ${task.running ? 'opacity-60' : ''}`}>
            <input
              type="checkbox"
              checked={trimSilence}
              disabled={task.running}
              onChange={() => set('trimSilence')(!trimSilence)}
              className="mt-1"
            />
            <span>
              Cắt khoảng lặng
              <span className="hint block">Ngừng giữa các câu tối đa 0,25 giây, đầu và cuối mỗi cảnh 0,1 giây. Không đổi tốc độ đọc.</span>
            </span>
          </label>

          <RangeField
            label="Số cảnh chạy cùng lúc"
            min={1}
            max={5}
            value={cfg.concurrency}
            onChange={set('concurrency')}
            disabled={task.running}
          />

          <div className="grid gap-2">
            {scriptNarrations.length > 0 && rows.length > 0 && scriptNarrations.length !== rows.length && (
              <p className="notice !text-xs">
                Số cảnh không khớp: bảng có {rows.length}, kịch bản có {scriptNarrations.length}.
              </p>
            )}
            {detail && (
              <button
                type="button"
                onClick={() => {
                  dirty.current = false
                  setRows(rowsFromDetail(detail))
                }}
                disabled={task.running}
                className="btn"
              >
                Tải lại lời thoại đã lưu
              </button>
            )}
            <button
              type="button"
              onClick={fillFromScript}
              disabled={task.running || scriptNarrations.length === 0}
              className="btn"
            >
              Lấy từ kịch bản hiện tại ({scriptNarrations.length} cảnh)
            </button>
          </div>

          {(task.scenes.length > 0 || totalDur > 0) && (
            <div className="space-y-1">
              {task.scenes.length > 0 && (
                <div>
                  Đã xong: {doneCount}/{task.scenes.length} cảnh
                </div>
              )}
              <div>Tổng thời lượng: {fmtDur(totalDur)}</div>
            </div>
          )}
        </div>
        <div className="p-3 border-t border-neutral-300 flex gap-2 shrink-0">
          <button onClick={run} disabled={task.running || items.length === 0} className="btn btn-primary flex-1">
            Tạo giọng đọc
          </button>
          <button onClick={task.stop} disabled={!task.running} className="btn">
            Dừng
          </button>
        </div>
      </section>

      {/* Danh sách lời thoại theo cảnh, kèm ảnh của cảnh để đối chiếu */}
      <section className="panel flex flex-col min-h-0">
        <div className="panel-header">
          <span>
            <span className="panel-title">Lời thoại từng cảnh</span>
            {emptyRows > 0 && (
              <span className="ml-2 text-neutral-600">{emptyRows} cảnh chưa có lời thoại sẽ bị bỏ qua</span>
            )}
          </span>
          <button onClick={addRow} disabled={task.running} className="btn btn-sm">
            Thêm cảnh
          </button>
        </div>
        <div className="flex-1 min-h-0 overflow-auto">
          {rows.length === 0 ? (
            <div className="empty">Chưa có lời thoại. Chọn dự án ở bên trái hoặc nhấn "Thêm cảnh" để nhập tay.</div>
          ) : (
            <table className="table">
              <thead className="sticky top-0 z-10">
                <tr>
                  <th className="w-12">Cảnh</th>
                  <th className="w-30">Ảnh</th>
                  <th>Lời thoại</th>
                  <th className="w-64">Giọng đọc</th>
                  <th className="w-16">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(({ index: idx, text }) => {
                  const live = byIndex[idx]
                  const saved = sceneOf[idx]
                  const audio = live ? live.audio_url : saved?.audio_url
                  const srt = live ? live.srt_url : saved?.srt_url
                  const dur = live?.duration ?? (live ? null : saved?.audio_duration)
                  const status = live?.status
                  return (
                    <tr key={idx}>
                      <td className="!align-top text-center">{idx}</td>
                      <td className="!align-top">
                        <div
                          className="w-24 aspect-video bg-neutral-100 border border-neutral-300 overflow-hidden grid place-items-center text-xs text-neutral-600"
                          title={saved?.image_prompt || 'Chưa có ảnh'}
                        >
                          {saved?.media_url && saved.media_type === 'image' ? (
                            <img src={saved.media_url} alt={`Cảnh ${idx}`} loading="lazy" className="size-full object-cover" />
                          ) : saved?.media_url ? (
                            'Video'
                          ) : (
                            'Chưa có ảnh'
                          )}
                        </div>
                      </td>
                      <td className="!align-top min-w-48">
                        <textarea
                          value={text}
                          onChange={(e) => setText(idx, e.target.value)}
                          disabled={task.running}
                          rows={3}
                          style={{ fieldSizing: 'content' }}
                          aria-label={`Lời thoại cảnh ${idx}`}
                          placeholder="Nhập lời thoại"
                          className="input resize-y min-h-18"
                        />
                      </td>
                      <td className="!align-top">
                        <div className="flex items-center justify-between gap-2 mb-1.5">
                          {status ? (
                            <StatusBadge status={status} />
                          ) : (
                            <span className="text-neutral-600">{audio ? 'Đã tạo' : 'Chưa tạo'}</span>
                          )}
                          <span className="flex gap-2">
                            {dur != null && <span>{fmtDur(dur)}</span>}
                            {srt && (
                              <a href={srt} download={`scene_${idx}.srt`} className="link">
                                Tải SRT
                              </a>
                            )}
                          </span>
                        </div>
                        {audio ? (
                          <audio key={audio} src={audio} controls preload="metadata" className="w-full h-8" />
                        ) : status === STATUS.processing ? (
                          <div className="progress">
                            <div style={{ width: `${live.progress || 10}%` }} />
                          </div>
                        ) : status === STATUS.error ? (
                          <p className="text-xs text-error">
                            {live.error}
                          </p>
                        ) : null}
                      </td>
                      <td className="!align-top">
                        <button
                          onClick={() => removeRow(idx)}
                          disabled={task.running}
                          className="btn btn-sm"
                          title="Bỏ cảnh này khỏi danh sách"
                        >
                          Bỏ
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          )}
        </div>
      </section>

      <ConsoleLog logs={task.logs} onClear={task.clearLogs} running={task.running} placeholder={PLACEHOLDER} />
    </div>
  )
}

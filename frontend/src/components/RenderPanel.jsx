import { useEffect, useState } from 'react'
import { api } from '../api'
import ConsoleLog from './ConsoleLog'
import { RadioGroup, RangeField } from './PromptForm'
import { StatusBadge } from './SceneGrid'
import { STATUS } from '../hooks/useJobRunner'
import { usePersistentState, useTask } from '../hooks/useTask'
import { downloadName, fetchProject } from '../hooks/useProjects'

function Checkbox({ checked, onChange, disabled, label, hint }) {
  return (
    <label className={`flex items-start gap-2 ${disabled ? 'opacity-60' : ''}`}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={() => onChange(!checked)} className="mt-1" />
      <span>
        {label}
        <span className="hint block">{hint}</span>
      </span>
    </label>
  )
}

const PLACEHOLDER = 'Chưa có nhật ký. Chọn dự án rồi nhấn "Ghép video".'

// Các hiệu ứng cho video ngắn — mỗi mục một ô chọn (tắt hết = cách ghép video cũ)
const VIRAL = [
  { key: 'shots', label: 'Chia cảnh dài thành nhiều góc quay', hint: 'Cảnh trên 3 giây được tách thành các đoạn 1,5-2,5 giây' },
  { key: 'transitions', label: 'Chuyển cảnh', hint: 'Chớp trắng, nhiễu hình, zoom mờ, lia nhanh hoặc mờ đen' },
  { key: 'viral_subs', label: 'Phụ đề chữ to', hint: 'Mỗi lần hiện 2-4 chữ, viền đen, tô vàng từ khoá', needsSubs: true },
  { key: 'fx', label: 'Hiệu ứng nền', hint: 'Hạt phim, tối góc, viền đen trên dưới, bụi hoặc mưa' },
  { key: 'shake', label: 'Rung máy', hint: 'Rung và phóng to 1,1 lần ở câu mở đầu và câu bất ngờ' },
  { key: 'audio_mix', label: 'Nhạc nền và âm thanh hiệu ứng', hint: 'Nhạc tự giảm khoảng 15 dB khi có giọng đọc' },
  { key: 'trim_silence', label: 'Cắt khoảng lặng, giữ dưới 60 giây', hint: 'Nếu vẫn dài hơn 60 giây thì tăng tốc giọng tối đa 1,15 lần' },
  { key: 'hook_frame', label: 'Khung hình mở đầu', hint: '0,5 giây đầu hiện ảnh nổi bật nhất kèm chữ lớn' },
  { key: 'progress_bar', label: 'Thanh tiến trình', hint: 'Thanh mỏng chạy ở mép trên video' },
]
const VIRAL_KEYS = VIRAL.map((v) => v.key)

function AssetSelect({ label, value, onChange, options, emptyLabel, disabled }) {
  return (
    <label className="block">
      <span className="field-label">{label}</span>
      <select
        value={value ?? '__none__'}
        onChange={(e) => onChange(e.target.value === '__none__' ? null : e.target.value)}
        disabled={disabled}
        className="input"
      >
        <option value="__none__">{emptyLabel}</option>
        {options.map((o) => (
          <option key={o.id} value={o.id}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  )
}

const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`

export default function RenderPanel({ picker, projectId, active, onChanged }) {
  const [cfg, setCfg] = usePersistentState('avs.render.cfg', {
    aspect: 'auto',
    subtitles: true,
    motion: true,
    concurrency: 2,
    ...Object.fromEntries(VIRAL_KEYS.map((k) => [k, false])),
    music_dir: null,
    sfx_dir: null,
  })
  const [assets, setAssets] = useState({ music: [], sfx: [], overlays: [] })
  const [savedDetail, setDetail] = useState(null)
  const detail = savedDetail?.project_id === projectId ? savedDetail : null
  const task = useTask(projectId)
  const set = (k) => (v) => setCfg((c) => ({ ...c, [k]: v }))

  useEffect(() => {
    api('/api/render/assets')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setAssets(d))
      .catch(() => {})
  }, [active])

  // phụ đề chữ to chỉ có tác dụng khi đang bật phụ đề
  const isOn = (k) => !!cfg[k] && (k !== 'viral_subs' || cfg.subtitles)
  const viralOn = VIRAL_KEYS.filter(isOn).length
  // Nút "Bật tất cả": bật sẵn mọi hiệu ứng + khung dọc 9:16
  const applyPreset = () =>
    setCfg((c) => ({
      ...c,
      ...Object.fromEntries(VIRAL_KEYS.map((k) => [k, true])),
      aspect: '9:16',
      subtitles: true,
      motion: true,
      music_dir: c.music_dir ?? assets.music[0]?.id ?? null,
    }))
  const clearViral = () => setCfg((c) => ({ ...c, ...Object.fromEntries(VIRAL_KEYS.map((k) => [k, false])) }))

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
    if (task.ownRunning) return
    let alive = true
    fetchProject(projectId)
      .then((d) => alive && setDetail(d))
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [projectId, task.ownRunning, active])

  useEffect(() => {
    if (task.status && task.status !== 'running') onChanged?.()
  }, [task.status, onChanged])

  const scenes = detail?.scenes ?? []
  const withAudio = scenes.filter((s) => s.audio_url)
  // khung hình đầu của video thường là màu đen -> dùng ảnh cảnh đầu làm ảnh chờ
  const poster = scenes.find((s) => s.media_type === 'image' && s.media_url)?.media_url
  const missingMedia = withAudio.filter((s) => !s.media_url).length
  const videoUrl = task.result?.video_url || (!task.ownRunning ? detail?.final_video_url : null)
  const srtUrl = task.result?.srt_url || (!task.ownRunning ? detail?.final_srt_url : null)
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
      ...Object.fromEntries(VIRAL_KEYS.map((k) => [k, isOn(k)])),
      music_dir: cfg.audio_mix ? cfg.music_dir ?? null : null,
      sfx_dir: cfg.audio_mix ? cfg.sfx_dir ?? null : null,
    })

  return (
    <div className="flex-1 min-h-0 p-3 grid gap-3 grid-cols-[320px_minmax(0,1fr)] grid-rows-[minmax(0,1fr)_180px]">
      {/* Cấu hình */}
      <section className="panel flex flex-col min-h-0 row-span-2">
        <div className="panel-header">
          <span className="panel-title">Thiết lập ghép video</span>
        </div>
        <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-4">
          {picker}

          {detail && (
            <div>
              <div className="field-label">
                Danh sách cảnh ({withAudio.length}/{scenes.length} cảnh sẽ được ghép)
              </div>
              <div className="max-h-52 overflow-y-auto border border-neutral-300 rounded">
                {scenes.length === 0 ? (
                  <p className="p-2.5 text-neutral-600">Dự án chưa có cảnh nào.</p>
                ) : (
                  <table className="table !text-xs">
                    <thead className="sticky top-0">
                      <tr>
                        <th className="!px-2 !py-1">Cảnh</th>
                        <th className="!px-2 !py-1">Hình</th>
                        <th className="!px-2 !py-1">Loại</th>
                        <th className="!px-2 !py-1">Giọng đọc</th>
                      </tr>
                    </thead>
                    <tbody>
                      {scenes.map((s) => (
                        <tr key={s.index}>
                          <td className="!px-2 !py-1">{s.index}</td>
                          <td className="!px-2 !py-1">
                            <div className="w-12 aspect-video bg-neutral-100 overflow-hidden">
                              {s.media_type === 'image' && s.media_url && (
                                <img src={s.media_url} alt="" className="size-full object-cover" />
                              )}
                            </div>
                          </td>
                          <td className={`!px-2 !py-1 ${s.media_url ? '' : 'font-semibold'}`}>
                            {s.media_url ? (s.media_type === 'video' ? 'Video' : 'Ảnh') : 'Thiếu'}
                          </td>
                          <td className={`!px-2 !py-1 ${s.audio_url ? '' : 'font-semibold'}`}>
                            {s.audio_url ? 'Có' : 'Thiếu'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
              {(missingMedia > 0 || withAudio.length === 0) && (
                <p className="mt-1 text-xs font-medium text-neutral-900">
                  {withAudio.length === 0
                    ? 'Dự án chưa có giọng đọc. Hãy tạo giọng đọc trước.'
                    : `${missingMedia} cảnh thiếu ảnh/video sẽ dùng ảnh thay thế.`}
                </p>
              )}
            </div>
          )}

          <RadioGroup
            legend="Khung hình"
            value={cfg.aspect}
            onChange={set('aspect')}
            disabled={task.running}
            options={[
              { value: 'auto', label: 'Tự động' },
              { value: '16:9', label: '16:9' },
              { value: '9:16', label: '9:16' },
            ]}
          />

          <div className="space-y-2">
            <Checkbox
              checked={cfg.subtitles}
              onChange={set('subtitles')}
              disabled={task.running}
              label="Chèn phụ đề"
              hint="Phụ đề được ghi thẳng vào hình"
            />
            <Checkbox
              checked={cfg.motion}
              onChange={set('motion')}
              disabled={task.running}
              label="Chuyển động ảnh tĩnh"
              hint="Phóng to, thu nhỏ hoặc lia ngang"
            />
          </div>

          <div className="space-y-2 border-t border-neutral-300 pt-3">
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium text-neutral-700">
                Hiệu ứng thêm ({viralOn}/{VIRAL_KEYS.length})
              </span>
              <span className="flex gap-3">
                <button type="button" onClick={clearViral} disabled={viralOn === 0} className="link">
                  Tắt hết
                </button>
                <button type="button" onClick={applyPreset} disabled={viralOn === VIRAL_KEYS.length} className="link">
                  Bật tất cả
                </button>
              </span>
            </div>
            <p className="hint">Dùng cho video ngắn. "Bật tất cả" sẽ chuyển sang khung dọc 9:16 và bật phụ đề.</p>
            {VIRAL.map((v) => (
              <Checkbox
                key={v.key}
                checked={isOn(v.key)}
                onChange={set(v.key)}
                disabled={task.running || (v.needsSubs && !cfg.subtitles)}
                label={v.label}
                hint={v.needsSubs && !cfg.subtitles ? 'Cần bật "Chèn phụ đề" trước' : v.hint}
              />
            ))}
            {cfg.audio_mix && (
              <div className="space-y-2 pt-1">
                <AssetSelect
                  label="Thư mục nhạc nền"
                  value={cfg.music_dir}
                  onChange={set('music_dir')}
                  options={assets.music}
                  emptyLabel="Không dùng nhạc"
                  disabled={task.running}
                />
                <AssetSelect
                  label="Thư mục âm thanh hiệu ứng"
                  value={cfg.sfx_dir}
                  onChange={set('sfx_dir')}
                  options={assets.sfx}
                  emptyLabel="Âm thanh có sẵn"
                  disabled={task.running}
                />
                {assets.music.length === 0 && (
                  <p className="hint">
                    Chưa có nhạc. Chép file .mp3 vào <code>backend/assets/music/&lt;tên thư mục&gt;/</code>
                  </p>
                )}
              </div>
            )}
          </div>

          <RangeField
            label="Số cảnh xử lý cùng lúc"
            min={1}
            max={4}
            value={cfg.concurrency}
            onChange={set('concurrency')}
            disabled={task.running}
          />
        </div>
        <div className="p-3 border-t border-neutral-300 flex gap-2 shrink-0">
          <button
            onClick={run}
            disabled={task.running || !projectId || withAudio.length === 0}
            className="btn btn-primary flex-1"
          >
            Ghép video
          </button>
          <button onClick={task.stop} disabled={!task.running} className="btn">
            Dừng
          </button>
        </div>
      </section>

      {/* Video player + tiến độ */}
      <section className="panel flex flex-col min-h-0">
        <div className="panel-header">
          <span className="panel-title">Video kết quả</span>
          {task.scenes.length > 0 && (
            <div className="flex items-center gap-3 text-neutral-600 tabular-nums">
              <span>
                Cảnh {segDone}/{task.scenes.length}
              </span>
              <div className="progress w-28">
                <div style={{ width: `${pct}%` }} />
              </div>
              <span className="w-9 text-right">{pct}%</span>
            </div>
          )}
        </div>
        <div className="flex-1 min-h-0 flex flex-col gap-3 p-3">
          <div
            className={`relative flex-1 min-h-0 border border-neutral-300 grid place-items-center overflow-hidden ${
              videoUrl ? 'bg-black' : 'bg-neutral-100'
            }`}
          >
            {videoUrl ? (
              <video key={videoUrl} src={videoUrl} poster={poster} controls className="absolute inset-0 size-full object-contain" />
            ) : task.ownRunning ? (
              <p>Đang ghép video... {pct}%</p>
            ) : (
              <p className="text-neutral-600">Chưa có video</p>
            )}
          </div>

          {task.scenes.length > 0 && (
            <div className="flex gap-2 overflow-x-auto pb-1 shrink-0">
              {task.scenes.map((s) => (
                <div key={s.index} className="shrink-0 w-28 rounded border border-neutral-300 p-1.5 text-xs">
                  <div className="flex justify-between mb-1">
                    <span>Cảnh {s.index}</span>
                    {s.duration != null && <span className="text-neutral-600">{s.duration.toFixed(1)}s</span>}
                  </div>
                  <StatusBadge status={s.status} />
                  <div className="progress mt-1.5">
                    <div style={{ width: `${s.status === STATUS.done ? 100 : s.progress || 0}%` }} />
                  </div>
                </div>
              ))}
            </div>
          )}

          {videoUrl && (
            <div className="flex flex-wrap items-center justify-between gap-3 shrink-0">
              <div className="text-neutral-600">
                {task.result
                  ? [
                      `Thời lượng ${fmt(task.result.duration)}`,
                      `${task.result.width}×${task.result.height}`,
                      `${task.result.size_mb} MB`,
                      `${task.result.scenes} cảnh`,
                      task.result.tempo > 1 && `giọng nhanh ${task.result.tempo} lần`,
                      task.result.effects?.length > 0 && `${task.result.effects.length} hiệu ứng`,
                    ]
                      .filter(Boolean)
                      .join(', ')
                  : 'Video của lần ghép trước'}
              </div>
              <div className="flex gap-2">
                {srtUrl && (
                  <a href={srtUrl} download={downloadName(detail?.title, projectId, 'srt')} className="btn">
                    Tải phụ đề (.srt)
                  </a>
                )}
                <a href={videoUrl} download={downloadName(detail?.title, projectId, 'mp4')} className="btn btn-primary">
                  Tải video (.mp4)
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

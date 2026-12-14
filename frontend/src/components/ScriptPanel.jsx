import { useEffect, useState } from 'react'
import ImportScriptModal from './ImportScriptModal'
import { RadioGroup } from './PromptForm'
import { apiError } from '../hooks/useTask'
import { api } from '../api'

const FALLBACK_STYLES = [
  { id: 'storytelling', label: 'Kể chuyện' },
  { id: 'science', label: 'Khoa học' },
  { id: 'history', label: 'Lịch sử' },
  { id: 'mystery', label: 'Bí ẩn' },
  { id: 'motivation', label: 'Truyền cảm hứng' },
  { id: 'education', label: 'Giáo dục' },
]

const IDEAS = [
  'Hành trình 1000 năm của kinh thành Thăng Long',
  'Vì sao bầu trời có màu xanh?',
  'Câu chuyện về chú mèo đi lạc tìm đường về nhà giữa thành phố lớn',
]

// Nguồn sinh kịch bản (backend: Gemini -> Groq -> Cloudflare -> Mock; "import" = dán JSON tự viết)
const SOURCE_LABEL = {
  gemini: 'Gemini',
  groq: 'Groq',
  cloudflare: 'Cloudflare AI',
  mock: 'kịch bản mẫu',
  manual: 'nhập tay',
  import: 'nhập từ JSON',
}
const ENGINE_LABEL = {
  gemini: 'Google Gemini',
  groq: 'Groq',
  cloudflare: 'Cloudflare AI',
  mock: 'kịch bản mẫu (chưa dùng AI)',
}

const MIN_SCENES = 1
const MAX_SCENES = 30 // khớp với giới hạn backend (schemas.py: le=30)
const SCENE_PRESETS = [3, 5, 8, 10, 15, 20]

const clampScenes = (v) => {
  const n = Math.round(Number(v))
  if (!Number.isFinite(n) || n < MIN_SCENES) return MIN_SCENES
  return Math.min(n, MAX_SCENES)
}

export default function ScriptPanel({ picker, onGenerated, form, setForm, script, setScript, onTransfer, onImported }) {
  const [styles, setStyles] = useState(FALLBACK_STYLES)
  const [engine, setEngine] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [copied, setCopied] = useState(false)
  const [importOpen, setImportOpen] = useState(false)
  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: v }))
  const numScenes = clampScenes(form.numScenes)

  useEffect(() => {
    api('/api/script/options')
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((d) => {
        setStyles(d.styles)
        setEngine(d.engine)
      })
      .catch(() => setEngine('offline'))
  }, [])

  const generate = async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await api('/api/script', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          topic: form.topic,
          num_scenes: numScenes,
          language: form.language,
          style: form.style,
        }),
      })
      if (!res.ok) throw new Error(await apiError(res))
      const data = await res.json()
      onGenerated?.() // kịch bản mới chưa thuộc dự án nào
      setScript({ ...data, language: form.language })
    } catch (e) {
      setError(e.message === 'Failed to fetch' ? 'Không kết nối được máy chủ (cổng 8000).' : e.message)
    } finally {
      setLoading(false)
    }
  }

  const patchScene = (i, patch) =>
    setScript((s) => ({ ...s, scenes: s.scenes.map((sc, k) => (k === i ? { ...sc, ...patch } : sc)) }))
  const removeScene = (i) =>
    setScript((s) => ({
      ...s,
      scenes: s.scenes.filter((_, k) => k !== i).map((sc, k) => ({ ...sc, scene_number: k + 1 })),
    }))

  // Sửa nhân vật cố định -> thay luôn đoạn mô tả đó bên trong mọi image_prompt (giữ khuôn mặt đồng nhất)
  const setCharacterSheet = (next) =>
    setScript((s) => {
      const prev = (s.character_sheet || '').trim()
      const value = next.replace(/\s*\n\s*/g, ' ')
      const trimmed = value.trim()
      return {
        ...s,
        character_sheet: value,
        scenes:
          prev && trimmed
            ? s.scenes.map((sc) => ({ ...sc, image_prompt: sc.image_prompt.split(prev).join(trimmed) }))
            : s.scenes,
      }
    })

  const copyJson = async () => {
    const { title, character_sheet, scenes } = script
    await navigator.clipboard.writeText(JSON.stringify({ title, character_sheet, scenes }, null, 2))
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  // Kịch bản dán từ JSON đã được backend lưu nháp vào SQLite (nguồn "import")
  const handleImported = (data) => {
    setScript(data)
    setError(null)
    onImported?.(data)
  }

  const scenes = script?.scenes ?? []
  const canTransfer = scenes.length > 0 && scenes.every((s) => s.image_prompt.trim() && s.narration.trim())

  return (
    <div className="flex-1 min-h-0 p-3 grid gap-3 grid-cols-[320px_minmax(0,1fr)]">
      {/* Cột trái: form */}
      <section className="panel flex flex-col min-h-0">
        <div className="panel-header">
          <span className="panel-title">Thông tin kịch bản</span>
        </div>
        <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-4">
          {picker}
          <div>
            <label htmlFor="script-topic" className="field-label">
              Chủ đề
            </label>
            <textarea
              id="script-topic"
              value={form.topic}
              onChange={(e) => set('topic')(e.target.value)}
              disabled={loading}
              rows={5}
              placeholder="VD: Lịch sử hình thành chiếc xe đạp"
              className="input resize-y"
            />
            <div className="hint mt-1">Ví dụ:</div>
            <ul className="text-xs list-disc pl-4">
              {IDEAS.map((idea) => (
                <li key={idea}>
                  <button type="button" disabled={loading} onClick={() => set('topic')(idea)} className="link text-left align-top">
                    {idea}
                  </button>
                </li>
              ))}
            </ul>
          </div>

          <div>
            <label htmlFor="script-scenes" className="field-label">
              Số cảnh (từ {MIN_SCENES} đến {MAX_SCENES})
            </label>
            <div className="flex items-center gap-2">
              <input
                id="script-scenes"
                type="number"
                min={MIN_SCENES}
                max={MAX_SCENES}
                value={form.numScenes}
                disabled={loading}
                onChange={(e) => set('numScenes')(e.target.value === '' ? '' : Number(e.target.value))}
                onBlur={() => set('numScenes')(numScenes)}
                className="input !w-16"
              />
              <div className="flex gap-1">
                {SCENE_PRESETS.map((n) => (
                  <button
                    key={n}
                    type="button"
                    disabled={loading}
                    onClick={() => set('numScenes')(n)}
                    aria-label={`${n} cảnh`}
                    className={`btn btn-sm !px-1.5 min-w-7 ${numScenes === n ? 'btn-primary' : ''}`}
                  >
                    {n}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <RadioGroup
            legend="Ngôn ngữ lời thoại"
            value={form.language}
            onChange={set('language')}
            disabled={loading}
            options={[
              { value: 'vi', label: 'Tiếng Việt' },
              { value: 'en', label: 'Tiếng Anh' },
            ]}
          />

          <label className="block">
            <span className="field-label">Phong cách</span>
            <select value={form.style} onChange={(e) => set('style')(e.target.value)} disabled={loading} className="input">
              {styles.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
          </label>

          <p className="hint">
            {engine && <>Nguồn tạo kịch bản: {ENGINE_LABEL[engine] || 'không kết nối được máy chủ'}. </>}
            Prompt vẽ ảnh luôn viết bằng tiếng Anh.
          </p>
        </div>
        <div className="p-3 border-t border-neutral-300 shrink-0">
          <button onClick={generate} disabled={loading || form.topic.trim().length < 3} className="btn btn-primary w-full">
            {loading ? 'Đang viết kịch bản...' : 'Tạo kịch bản'}
          </button>
        </div>
      </section>

      {/* Cột phải: kết quả */}
      <section className="panel flex flex-col min-h-0">
        <div className="panel-header">
          <span className="min-w-0">
            <span className="panel-title">{script?.title || 'Kịch bản'}</span>
            {script && (
              <span className="text-neutral-600">
                {' '}
                ({scenes.length} cảnh, {SOURCE_LABEL[script.source] || SOURCE_LABEL.mock})
              </span>
            )}
          </span>
          <div className="flex flex-wrap gap-2">
            <button onClick={() => setImportOpen(true)} disabled={loading} className="btn btn-sm">
              Nhập từ JSON
            </button>
            {script && (
              <>
                <button onClick={copyJson} className="btn btn-sm">
                  {copied ? 'Đã sao chép' : 'Sao chép JSON'}
                </button>
                <button onClick={() => onTransfer(script)} disabled={!canTransfer} className="btn btn-primary btn-sm">
                  Chuyển sang tạo ảnh/video
                </button>
              </>
            )}
          </div>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-3">
          {error && (
            <div role="alert" className="notice notice-error">
              {error}
            </div>
          )}
          {script?.warning && <div className="notice">{script.warning}</div>}

          {!script && !error && (
            <div className="empty">
              Chưa có kịch bản. Nhập chủ đề ở bên trái rồi nhấn "Tạo kịch bản", hoặc nhấn "Nhập từ JSON" nếu đã có sẵn.
            </div>
          )}

          {script && (
            <div>
              <label htmlFor="character-sheet" className="field-label">
                Mô tả nhân vật (tiếng Anh)
              </label>
              <textarea
                id="character-sheet"
                value={script.character_sheet || ''}
                onChange={(e) => setCharacterSheet(e.target.value)}
                rows={2}
                placeholder="VD: 27-year-old Vietnamese woman, shoulder-length black hair, dark brown eyes, olive field jacket"
                className="input resize-y"
              />
              <p className="hint mt-1">Khi sửa, phần mô tả nhân vật trong các prompt ảnh bên dưới cũng đổi theo.</p>
            </div>
          )}

          {scenes.length > 0 && (
            <table className="table border border-neutral-300">
              <thead>
                <tr>
                  <th className="w-14">Cảnh</th>
                  <th>Lời thoại</th>
                  <th>Prompt vẽ ảnh</th>
                  <th className="w-16">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {scenes.map((s, i) => (
                  <tr key={i}>
                    <td className="!align-top text-center">{s.scene_number}</td>
                    <td className="!align-top">
                      <textarea
                        value={s.narration}
                        onChange={(e) => patchScene(i, { narration: e.target.value })}
                        rows={5}
                        style={{ fieldSizing: 'content' }}
                        aria-label={`Lời thoại cảnh ${s.scene_number}`}
                        className="input resize-y min-h-28"
                      />
                    </td>
                    <td className="!align-top">
                      <textarea
                        value={s.image_prompt}
                        onChange={(e) => patchScene(i, { image_prompt: e.target.value })}
                        rows={5}
                        style={{ fieldSizing: 'content' }}
                        aria-label={`Prompt vẽ ảnh cảnh ${s.scene_number}`}
                        className="input resize-y min-h-28"
                      />
                    </td>
                    <td className="!align-top">
                      <button onClick={() => removeScene(i)} className="btn btn-sm" aria-label={`Xoá cảnh ${s.scene_number}`}>
                        Xoá
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </section>

      <ImportScriptModal
        open={importOpen}
        onClose={() => setImportOpen(false)}
        form={{ ...form, numScenes }}
        styleLabel={styles.find((x) => x.id === form.style)?.label}
        hasScript={scenes.length > 0}
        onImported={handleImported}
      />
    </div>
  )
}

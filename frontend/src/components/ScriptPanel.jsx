import { useEffect, useState } from 'react'
import {
  Wand2, Loader2, Languages, Palette, ListOrdered, ArrowRightLeft, Copy, Check, Trash2,
  FileText, AlertTriangle, Sparkles, Mic, Image as ImageIcon,
} from 'lucide-react'
import { Segmented } from './PromptForm'
import { apiError } from '../hooks/useTask'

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

export default function ScriptPanel({ form, setForm, script, setScript, onTransfer }) {
  const [styles, setStyles] = useState(FALLBACK_STYLES)
  const [engine, setEngine] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [copied, setCopied] = useState(false)
  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: v }))

  useEffect(() => {
    fetch('/api/script/options')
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
      const res = await fetch('/api/script', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          topic: form.topic,
          num_scenes: form.numScenes,
          language: form.language,
          style: form.style,
        }),
      })
      if (!res.ok) throw new Error(await apiError(res))
      setScript({ ...(await res.json()), language: form.language })
    } catch (e) {
      setError(e.message === 'Failed to fetch' ? 'Không kết nối được backend (cổng 8000).' : e.message)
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

  const copyJson = async () => {
    const { title, scenes } = script
    await navigator.clipboard.writeText(JSON.stringify({ title, scenes }, null, 2))
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  const scenes = script?.scenes ?? []
  const canTransfer = scenes.length > 0 && scenes.every((s) => s.image_prompt.trim() && s.narration.trim())

  return (
    <div className="flex-1 min-h-0 p-3 grid gap-3 grid-cols-[340px_minmax(0,1fr)]">
      {/* Cột trái: form */}
      <section className="panel flex flex-col min-h-0">
        <div className="panel-header">
          <span className="flex items-center gap-2">
            <Wand2 className="size-3.5" /> Ý tưởng video
          </span>
          {engine && (
            <span
              className={`normal-case tracking-normal font-medium ${
                engine === 'gemini' ? 'text-emerald-400' : engine === 'mock' ? 'text-amber-400' : 'text-red-400'
              }`}
            >
              {engine === 'gemini' ? 'Google Gemini' : engine === 'mock' ? 'Chế độ Mock' : 'Backend offline'}
            </span>
          )}
        </div>
        <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-4">
          <div>
            <label className="field-label">Chủ đề / Ý tưởng</label>
            <textarea
              value={form.topic}
              onChange={(e) => set('topic')(e.target.value)}
              disabled={loading}
              rows={6}
              placeholder="VD: Lịch sử hình thành chiếc xe đạp và cách nó thay đổi thế giới..."
              className="input resize-none leading-relaxed disabled:opacity-60"
            />
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {IDEAS.map((idea) => (
                <button
                  key={idea}
                  type="button"
                  disabled={loading}
                  onClick={() => set('topic')(idea)}
                  className="text-[11px] px-2 py-0.5 rounded-full bg-zinc-800/80 text-zinc-400 hover:text-violet-300 hover:bg-zinc-800 truncate max-w-full"
                >
                  {idea}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="field-label">
              <ListOrdered className="size-3.5" /> Số lượng cảnh
            </label>
            <Segmented
              value={form.numScenes}
              onChange={set('numScenes')}
              disabled={loading}
              options={[5, 10, 20].map((n) => ({ value: n, label: `${n} cảnh` }))}
            />
          </div>

          <div>
            <label className="field-label">
              <Languages className="size-3.5" /> Ngôn ngữ lời thoại
            </label>
            <Segmented
              value={form.language}
              onChange={set('language')}
              disabled={loading}
              options={[
                { value: 'vi', label: 'Tiếng Việt' },
                { value: 'en', label: 'Tiếng Anh' },
              ]}
            />
          </div>

          <div>
            <label className="field-label">
              <Palette className="size-3.5" /> Phong cách
            </label>
            <select
              value={form.style}
              onChange={(e) => set('style')(e.target.value)}
              disabled={loading}
              className="input disabled:opacity-60"
            >
              {styles.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
          </div>

          <p className="text-[11px] leading-relaxed text-zinc-600">
            Lời thoại viết theo ngôn ngữ đã chọn; prompt vẽ ảnh luôn bằng tiếng Anh và dùng chung một phong cách hình
            ảnh để các cảnh đồng nhất.
          </p>
        </div>
        <div className="p-3 border-t border-zinc-800 shrink-0">
          <button
            onClick={generate}
            disabled={loading || form.topic.trim().length < 3}
            className="w-full flex items-center justify-center gap-2 h-10 rounded-md bg-violet-600 hover:bg-violet-500 text-white text-sm font-semibold transition disabled:opacity-40 disabled:hover:bg-violet-600"
          >
            {loading ? <Loader2 className="size-4 animate-spin" /> : <Sparkles className="size-4" />}
            {loading ? 'Đang viết kịch bản...' : 'Tạo kịch bản'}
          </button>
        </div>
      </section>

      {/* Cột phải: kết quả */}
      <section className="panel flex flex-col min-h-0">
        <div className="panel-header">
          <span className="flex items-center gap-2 min-w-0">
            <FileText className="size-3.5 shrink-0" />
            <span className="truncate">{script?.title ? script.title : 'Kịch bản'}</span>
            {script && (
              <span className="normal-case tracking-normal font-medium text-violet-400 shrink-0">
                {scenes.length} cảnh · {script.source === 'gemini' ? 'Gemini' : 'Mock'}
              </span>
            )}
          </span>
          {script && (
            <div className="flex items-center gap-2 normal-case tracking-normal shrink-0">
              <button
                onClick={copyJson}
                className="flex items-center gap-1.5 px-2.5 h-7 rounded-md text-zinc-300 bg-zinc-800 hover:bg-zinc-700 font-medium"
              >
                {copied ? <Check className="size-3.5 text-emerald-400" /> : <Copy className="size-3.5" />} JSON
              </button>
              <button
                onClick={() => onTransfer(script)}
                disabled={!canTransfer}
                className="flex items-center gap-1.5 px-3 h-7 rounded-md bg-violet-600 hover:bg-violet-500 text-white font-semibold disabled:opacity-40"
              >
                <ArrowRightLeft className="size-3.5" /> Chuyển toàn bộ sang Tạo Ảnh/Video
              </button>
            </div>
          )}
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-3">
          {error && (
            <div className="flex items-start gap-2 p-3 rounded-md bg-red-500/10 text-red-300 text-sm ring-1 ring-red-500/30">
              <AlertTriangle className="size-4 shrink-0 mt-0.5" /> {error}
            </div>
          )}
          {script?.warning && (
            <div className="flex items-start gap-2 p-2.5 rounded-md bg-amber-500/10 text-amber-300 text-xs ring-1 ring-amber-500/30">
              <AlertTriangle className="size-3.5 shrink-0 mt-0.5" /> {script.warning}
            </div>
          )}

          {!script && !error && (
            <div className="h-full grid place-items-center text-center text-zinc-600">
              <div>
                <FileText className="size-10 mx-auto mb-3 text-zinc-700" />
                <p className="text-sm">Chưa có kịch bản</p>
                <p className="text-xs mt-1">Nhập ý tưởng ở bên trái rồi nhấn "Tạo kịch bản".</p>
              </div>
            </div>
          )}

          {scenes.map((s, i) => (
            <div key={i} className="rounded-lg border border-zinc-800 bg-zinc-950/40 hover:border-zinc-700 transition">
              <div className="flex items-center justify-between px-3 h-8 border-b border-zinc-800">
                <span className="font-mono text-sm font-semibold text-violet-300">Cảnh #{s.scene_number}</span>
                <button
                  onClick={() => removeScene(i)}
                  className="text-zinc-600 hover:text-red-400"
                  title="Xoá cảnh"
                >
                  <Trash2 className="size-3.5" />
                </button>
              </div>
              <div className="grid grid-cols-1 xl:grid-cols-2 gap-3 p-3">
                <div>
                  <label className="field-label">
                    <Mic className="size-3.5" /> Lời thoại (narration)
                  </label>
                  <textarea
                    value={s.narration}
                    onChange={(e) => patchScene(i, { narration: e.target.value })}
                    rows={4}
                    className="input resize-y text-sm leading-relaxed"
                  />
                </div>
                <div>
                  <label className="field-label">
                    <ImageIcon className="size-3.5" /> Prompt vẽ ảnh (image_prompt)
                  </label>
                  <textarea
                    value={s.image_prompt}
                    onChange={(e) => patchScene(i, { image_prompt: e.target.value })}
                    rows={4}
                    className="input resize-y font-mono text-xs leading-relaxed"
                  />
                </div>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}

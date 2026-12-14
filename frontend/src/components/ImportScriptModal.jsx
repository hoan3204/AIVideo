import { useEffect, useMemo, useState } from 'react'
import { apiError } from '../hooks/useTask'
import { api } from '../api'

const MIN_WORDS = 25
const MAX_WORDS = 35
const MAX_IMPORT_SCENES = 500 // khớp backend (schemas.py: ScriptImport.scenes max_length)

const LANG_NAME = { vi: 'tiếng Việt', en: 'tiếng Anh' }

/** Prompt mẫu để dán vào Claude Web: ép đúng định dạng JSON mà app đọc được. */
export function buildClaudePrompt({ topic, numScenes, language, styleLabel }) {
  const lang = LANG_NAME[language] || 'tiếng Việt'
  return `Bạn là biên kịch video ngắn (YouTube Shorts / TikTok) chuyên viết kịch bản triệu view.

Chủ đề: ${topic?.trim() || '<ĐIỀN CHỦ ĐỀ CỦA BẠN>'}
Phong cách: ${styleLabel || 'Kể chuyện'}
Số cảnh: ${numScenes || 5}
Ngôn ngữ lời thoại: ${lang}

YÊU CẦU BIÊN KỊCH
1. Viết "character_sheet" TRƯỚC khi viết cảnh: mô tả nhân vật chính cố định bằng tiếng Anh, 25-45 từ, gồm tuổi, giới tính, dân tộc, tóc, màu mắt, trang phục (có màu), một đặc điểm nhận dạng (sẹo, hình xăm, phụ kiện). Không mô tả hành động hay bối cảnh.
2. Cảnh 1 (hook): TUYỆT ĐỐI KHÔNG chào hỏi, KHÔNG mở bài kiểu "Chào mừng các bạn", "Có bao giờ bạn tự hỏi", "Bạn có biết", "Hôm nay chúng ta". Mở bằng câu gây sốc, nghịch lý hoặc tình huống kịch tính.
3. Các cảnh giữa: MỘT câu chuyện liền mạch, mỗi cảnh một chuyển biến / tình tiết bất ngờ, từ ngữ đời thường giàu hình ảnh.
4. Cảnh cuối: twist bất ngờ hoặc câu chạm tim khiến người xem muốn bình luận. Không "like và subscribe".
5. "narration": viết bằng ${lang}, mỗi cảnh ${MIN_WORDS}-${MAX_WORDS} từ, câu NGẮN (4-10 từ), không emoji, không hashtag.
6. "image_prompt": tiếng Anh, ghép ĐÚNG cấu trúc:
   "Cinematic vertical 9:16 photo, " + character_sheet + ", " + [hành động và bối cảnh riêng của cảnh, có ẩn dụ hình ảnh mạnh] + ", " + [ánh sáng và màu sắc theo cảm xúc cảnh] + ", film grain, shallow depth of field, 8k, hyper-realistic, no text, no watermark, sharp focus on face"
   - Không lặp lại cùng hành động hay bối cảnh giữa các cảnh.
   - Cảnh 1 là hình ảnh gây sốc / lạ nhất cả video (siêu thực, tương phản mạnh).
   - Cảnh cuối chuyển màu từ lạnh sang ấm để tạo cảm giác hy vọng.

ĐỊNH DẠNG TRẢ VỀ: chỉ MỘT khối JSON hợp lệ, không giải thích gì thêm, đúng cấu trúc:
{
  "title": "Tiêu đề video gây tò mò",
  "character_sheet": "27-year-old Vietnamese woman, shoulder-length black hair, ...",
  "scenes": [
    { "scene_number": 1, "narration": "Lời thoại cảnh 1...", "image_prompt": "Cinematic vertical 9:16 photo, ..." },
    { "scene_number": 2, "narration": "Lời thoại cảnh 2...", "image_prompt": "Cinematic vertical 9:16 photo, ..." }
  ]
}`
}

/** Lấy object JSON từ đoạn dán (chịu được ```json ... ``` hoặc chữ thừa xung quanh). */
function extractJson(text) {
  const t = text.trim().replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '')
  try {
    return JSON.parse(t)
  } catch {
    const start = t.search(/[{[]/)
    const end = Math.max(t.lastIndexOf('}'), t.lastIndexOf(']'))
    if (start === -1 || end <= start) throw new Error('Không tìm thấy khối JSON trong nội dung đã dán.')
    try {
      return JSON.parse(t.slice(start, end + 1))
    } catch (e) {
      throw new Error(`JSON không hợp lệ: ${e.message}`)
    }
  }
}

const words = (s) => s.trim().split(/\s+/).filter(Boolean).length

/** Kiểm tra & chuẩn hoá kịch bản; trả về { title, scenes, notes } hoặc ném lỗi tiếng Việt. */
export function parseScript(text) {
  let data = extractJson(text)
  if (Array.isArray(data)) data = { scenes: data }
  if (!data || typeof data !== 'object') throw new Error('JSON phải là một object có "title" và "scenes".')
  const title = typeof data.title === 'string' ? data.title.trim() : ''
  if (!title) throw new Error('Thiếu trường "title" (tiêu đề video).')
  if (!Array.isArray(data.scenes) || data.scenes.length === 0) throw new Error('Thiếu danh sách "scenes" hoặc danh sách rỗng.')
  if (data.scenes.length > MAX_IMPORT_SCENES) throw new Error(`Tối đa ${MAX_IMPORT_SCENES} cảnh.`)

  const scenes = data.scenes.map((s, i) => {
    const label = `Cảnh thứ ${i + 1}`
    if (!s || typeof s !== 'object') throw new Error(`${label} không phải object.`)
    const narration = typeof s.narration === 'string' ? s.narration.replace(/\s+/g, ' ').trim() : ''
    const prompt = typeof s.image_prompt === 'string' ? s.image_prompt.replace(/\s+/g, ' ').trim() : ''
    if (!narration) throw new Error(`${label}: thiếu "narration" (lời thoại).`)
    if (!prompt) throw new Error(`${label}: thiếu "image_prompt" (prompt vẽ ảnh).`)
    const n = Number(s.scene_number)
    return { order: Number.isFinite(n) ? n : Infinity, i, narration, image_prompt: prompt }
  })
  scenes.sort((a, b) => a.order - b.order || a.i - b.i)
  const out = scenes.map((s, k) => ({ scene_number: k + 1, narration: s.narration, image_prompt: s.image_prompt }))

  const offLength = out.filter((s) => {
    const w = words(s.narration)
    return w < MIN_WORDS || w > MAX_WORDS
  })
  const notes = offLength.length
    ? `${offLength.length} cảnh có lời thoại ngoài khoảng ${MIN_WORDS}-${MAX_WORDS} từ (cảnh ${offLength
        .map((s) => s.scene_number)
        .join(', ')}). Vẫn nạp được.`
    : null
  const language = ['vi', 'en'].includes(data.language) ? data.language : null
  const sheet = typeof data.character_sheet === 'string' ? data.character_sheet.replace(/\s+/g, ' ').trim() : ''
  return { title, scenes: out, notes, language, character_sheet: sheet || null }
}

export default function ImportScriptModal({ open, onClose, form, styleLabel, hasScript, onImported }) {
  const [text, setText] = useState('')
  const [copied, setCopied] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    if (!open) return
    setError(null)
    const onKey = (e) => e.key === 'Escape' && !saving && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, saving, onClose])

  const parsed = useMemo(() => {
    if (!text.trim()) return null
    try {
      return { ok: true, ...parseScript(text) }
    } catch (e) {
      return { ok: false, error: e.message }
    }
  }, [text])

  if (!open) return null

  const copyPrompt = async () => {
    try {
      await navigator.clipboard.writeText(buildClaudePrompt({ ...form, styleLabel }))
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch {
      setError('Trình duyệt chặn quyền sao chép. Hãy cho phép rồi thử lại.')
    }
  }

  const submit = async () => {
    if (!parsed?.ok) return
    setSaving(true)
    setError(null)
    try {
      const language = parsed.language || form.language || 'vi'
      const res = await api('/api/script/import', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: parsed.title,
          scenes: parsed.scenes,
          language,
          topic: null, // không gửi chữ trong ô Chủ đề: đó có thể là chủ đề của dự án khác
          character_sheet: parsed.character_sheet,
        }),
      })
      if (!res.ok) throw new Error(await apiError(res))
      const data = await res.json()
      onImported({ ...data, language, warning: parsed.notes })
      setText('')
      onClose()
    } catch (e) {
      setError(e.message === 'Failed to fetch' ? 'Không kết nối được máy chủ (cổng 8000).' : e.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="modal-backdrop" onClick={() => !saving && onClose()}>
      <div
        className="panel w-full max-w-3xl max-h-full flex flex-col"
        role="dialog"
        aria-modal="true"
        aria-labelledby="import-script-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="panel-header">
          <h2 id="import-script-title" className="panel-title">
            Nhập kịch bản từ JSON
          </h2>
          <button onClick={onClose} disabled={saving} className="btn btn-sm">
            Đóng
          </button>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-3">
          <div className="flex items-start justify-between gap-4">
            <p>
              Dán kịch bản dạng JSON vào ô bên dưới. Nếu muốn nhờ Claude viết, nhấn "Sao chép prompt mẫu" rồi gửi cho
              Claude. Prompt đã có sẵn chủ đề, số cảnh, ngôn ngữ và phong cách đang chọn.
            </p>
            <button onClick={copyPrompt} className="btn btn-sm shrink-0">
              {copied ? 'Đã sao chép' : 'Sao chép prompt mẫu'}
            </button>
          </div>

          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            disabled={saving}
            autoFocus
            spellCheck={false}
            rows={16}
            aria-label="Nội dung JSON"
            placeholder={'{\n  "title": "Tiêu đề video",\n  "scenes": [\n    { "scene_number": 1, "narration": "...", "image_prompt": "..." }\n  ]\n}'}
            className="input resize-y font-mono !text-xs min-h-64"
          />

          {parsed && !parsed.ok && <div className="notice notice-error">{parsed.error}</div>}
          {parsed?.ok && (
            <div className="notice notice-ok">
              Hợp lệ: "{parsed.title}", {parsed.scenes.length} cảnh,{' '}
              {parsed.character_sheet ? 'có mô tả nhân vật' : 'chưa có mô tả nhân vật'}.
            </div>
          )}
          {parsed?.ok && parsed.notes && <div className="notice">{parsed.notes}</div>}
          {error && (
            <div role="alert" className="notice notice-error">
              {error}
            </div>
          )}
        </div>

        <div className="flex items-center justify-between gap-3 p-3 border-t border-neutral-300 shrink-0">
          <span className="hint">
            {hasScript ? 'Kịch bản đang hiển thị sẽ bị thay bằng kịch bản mới.' : 'Kịch bản sẽ được lưu vào danh sách dự án.'}
          </span>
          <div className="flex gap-2">
            <button onClick={onClose} disabled={saving} className="btn">
              Huỷ
            </button>
            <button onClick={submit} disabled={!parsed?.ok || saving} className="btn btn-primary">
              {saving ? 'Đang lưu...' : 'Nạp kịch bản'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

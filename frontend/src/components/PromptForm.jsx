import { useEffect, useId, useState } from 'react'
import { api } from '../api'
import { parsePrompts } from '../hooks/useJobRunner'

export const MODELS = {
  image: [
    { id: 'cf-flux-schnell', label: 'FLUX.1 Schnell (Cloudflare)' },
    { id: 'hf-space-flux', label: 'FLUX.1 Schnell (Hugging Face Space · miễn phí)' },
    { id: 'flux-schnell', label: 'FLUX.1 Schnell (Hugging Face)' },
    { id: 'mock-image', label: 'Ảnh giả lập (không cần API key)' },
    { id: 'flux-pro', label: 'FLUX Pro (Pollinations)' },
    { id: 'imagen', label: 'Google Imagen' },
    { id: 'sdxl', label: 'Stable Diffusion XL' },
  ],
  video: [
    { id: 'mock-video', label: 'Video giả lập (không cần API key)' },
    { id: 'veo', label: 'Google Veo' },
    { id: 'kling', label: 'Kling AI' },
    { id: 'runway', label: 'Runway Gen' },
  ],
}

const SAMPLE = `Một thành phố tương lai về đêm, đèn neon phản chiếu trên mặt đường ướt, phong cách cyberpunk

Cận cảnh một chú mèo cam đang ngủ bên cửa sổ, nắng sớm chiếu vào, phong cách điện ảnh

Flycam lướt qua ruộng bậc thang Mù Cang Chải mùa lúa chín, bình minh

Phi hành gia đứng trên bề mặt sao Hỏa nhìn về Trái Đất, ánh sáng kịch tính

Quán cà phê nhỏ ở Hà Nội ngày mưa, khói bốc lên từ tách cà phê, tông màu ấm`

/** Nhóm nút radio dùng chung cho các form. */
export function RadioGroup({ legend, value, onChange, options, disabled }) {
  const name = useId()
  return (
    <fieldset disabled={disabled}>
      <legend className="field-label">{legend}</legend>
      <div className="flex flex-wrap gap-x-5 gap-y-1">
        {options.map((o) => (
          <label key={o.value} className="flex items-center gap-1.5">
            <input type="radio" name={name} checked={value === o.value} onChange={() => onChange(o.value)} />
            {o.label}
          </label>
        ))}
      </div>
    </fieldset>
  )
}

/** Thanh trượt kèm nhãn và giá trị hiện tại. */
export function RangeField({ label, value, display = value, onChange, ...props }) {
  return (
    <label className="block">
      <span className="field-label">
        {label}: <span className="tabular-nums">{display}</span>
      </span>
      <input type="range" value={value} onChange={(e) => onChange(Number(e.target.value))} className="w-full" {...props} />
    </label>
  )
}

/** Số neuron Cloudflare đã dùng hôm nay (ước lượng), tải lại khi một lô chạy xong. */
function CloudflareUsage({ refreshKey }) {
  const [u, setU] = useState(null)
  useEffect(() => {
    let alive = true
    api('/api/usage/cloudflare')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => alive && setU(d))
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [refreshKey])
  if (!u || !u.configured) return null
  const pct = Math.min(100, (u.used / u.limit) * 100)
  const full = u.exhausted || u.used + u.per_image > u.limit
  const reset = new Date(u.reset_at).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })
  return (
    <div className="mt-1.5">
      <div className="hint flex justify-between tabular-nums">
        <span>Cloudflare hôm nay: {Math.round(u.used).toLocaleString('vi-VN')} / {u.limit.toLocaleString('vi-VN')} neuron</span>
        <span>{u.images} ảnh</span>
      </div>
      <div className="h-1.5 bg-neutral-200 rounded overflow-hidden mt-0.5">
        <div className={`h-full ${full ? 'bg-red-500' : pct > 75 ? 'bg-amber-500' : 'bg-emerald-500'}`} style={{ width: `${pct}%` }} />
      </div>
      <p className="hint mt-0.5">
        {full ? 'Đã đạt ngưỡng — các ảnh tiếp theo chạy qua Hugging Face Space. ' : ''}Reset lúc {reset}.
      </p>
    </div>
  )
}

export default function PromptForm({ picker, config, setConfig, running, onStart, onStop, usageKey }) {
  const prompts = parsePrompts(config.text)
  const set = (k) => (v) => setConfig((c) => ({ ...c, [k]: v }))

  const changeMediaType = (t) =>
    setConfig((c) => ({ ...c, mediaType: t, model: MODELS[t][0].id }))

  return (
    <section className="panel flex flex-col min-h-0 flex-1">
      <div className="panel-header">
        <span className="panel-title">Thông tin lô</span>
        <span className="text-neutral-600">{prompts.length} prompt</span>
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-4">
        {picker}
        <div>
          <div className="flex items-center justify-between">
            <label htmlFor="batch-prompts" className="field-label">
              Danh sách prompt
            </label>
            <button type="button" disabled={running} onClick={() => set('text')(SAMPLE)} className="link">
              Điền mẫu
            </button>
          </div>
          <textarea
            id="batch-prompts"
            value={config.text}
            onChange={(e) => set('text')(e.target.value)}
            disabled={running}
            rows={11}
            placeholder={'Prompt cảnh 1\n\nPrompt cảnh 2\n\nPrompt cảnh 3'}
            className="input resize-y"
          />
          <p className="hint mt-1">Mỗi prompt cách nhau một dòng trống.</p>
        </div>

        <RadioGroup
          legend="Loại"
          value={config.mediaType}
          onChange={changeMediaType}
          disabled={running}
          options={[
            { value: 'image', label: 'Ảnh' },
            { value: 'video', label: 'Video' },
          ]}
        />

        <label className="block">
          <span className="field-label">Model AI</span>
          <select value={config.model} onChange={(e) => set('model')(e.target.value)} disabled={running} className="input">
            {MODELS[config.mediaType].map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
          {config.model === 'cf-flux-schnell' && <CloudflareUsage refreshKey={`${usageKey}-${running}`} />}
        </label>

        <RadioGroup
          legend="Tỷ lệ khung hình"
          value={config.aspectRatio}
          onChange={set('aspectRatio')}
          disabled={running}
          options={[
            { value: '16:9', label: 'Ngang 16:9' },
            { value: '9:16', label: 'Dọc 9:16' },
          ]}
        />

        <RangeField
          label="Số cảnh chạy cùng lúc"
          min={1}
          max={5}
          value={config.concurrency}
          onChange={set('concurrency')}
          disabled={running}
        />
      </div>

      <div className="p-3 border-t border-neutral-300 flex gap-2 shrink-0">
        <button onClick={onStart} disabled={running || prompts.length === 0} className="btn btn-primary flex-1">
          Bắt đầu
        </button>
        <button onClick={onStop} disabled={!running} className="btn">
          Dừng
        </button>
      </div>
    </section>
  )
}

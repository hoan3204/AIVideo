import { Play, Square, Cpu, Image as ImageIcon, Film, RectangleHorizontal, RectangleVertical, Layers } from 'lucide-react'
import { parsePrompts } from '../hooks/useJobRunner'

export const MODELS = {
  image: [
    { id: 'cf-flux-schnell', label: '☁️ FLUX.1 Schnell (Cloudflare)' },
    { id: 'flux-schnell', label: '⚡ FLUX.1 Schnell (Hugging Face)' },
    { id: 'mock-image', label: 'Mock (Giả lập ảnh)' },
    { id: 'flux-pro', label: 'FLUX Pro (Pollinations)' },
    { id: 'imagen', label: 'Google Imagen' },
    { id: 'sdxl', label: 'Stable Diffusion XL' },
  ],
  video: [
    { id: 'mock-video', label: 'Mock (Giả lập video)' },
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

export function Segmented({ value, onChange, options, disabled }) {
  return (
    <div className="grid grid-flow-col auto-cols-fr gap-1 p-1 bg-zinc-950 border border-zinc-800 rounded-md">
      {options.map(({ value: v, label, icon: Icon }) => (
        <button
          key={v}
          type="button"
          disabled={disabled}
          onClick={() => onChange(v)}
          className={`flex items-center justify-center gap-1.5 py-1.5 rounded text-xs font-medium transition disabled:opacity-50 ${
            value === v ? 'bg-zinc-800 text-zinc-100 shadow' : 'text-zinc-500 hover:text-zinc-300'
          }`}
        >
          {Icon && <Icon className="size-3.5" />}
          {label}
        </button>
      ))}
    </div>
  )
}

export default function PromptForm({ config, setConfig, running, onStart, onStop }) {
  const prompts = parsePrompts(config.text)
  const set = (k) => (v) => setConfig((c) => ({ ...c, [k]: v }))

  const changeMediaType = (t) =>
    setConfig((c) => ({ ...c, mediaType: t, model: MODELS[t][0].id }))

  return (
    <section className="panel flex flex-col min-h-0">
      <div className="panel-header">
        <span className="flex items-center gap-2">
          <Layers className="size-3.5" /> Cấu hình lô
        </span>
        <span className="normal-case tracking-normal font-medium text-violet-400">
          {prompts.length} prompt
        </span>
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-4">
        <div className="flex flex-col">
          <div className="flex items-center justify-between mb-1.5">
            <label className="field-label !mb-0">Danh sách Prompt</label>
            <button
              type="button"
              disabled={running}
              onClick={() => set('text')(SAMPLE)}
              className="text-[11px] text-violet-400 hover:text-violet-300 disabled:opacity-40"
            >
              Điền mẫu
            </button>
          </div>
          <textarea
            value={config.text}
            onChange={(e) => set('text')(e.target.value)}
            disabled={running}
            rows={11}
            placeholder={'Prompt phân cảnh 1...\n\nPrompt phân cảnh 2...\n\nPrompt phân cảnh 3...'}
            className="input resize-none font-mono text-xs leading-relaxed disabled:opacity-60"
          />
          <p className="mt-1 text-[11px] text-zinc-600">Mỗi prompt cách nhau bằng 1 dòng trống.</p>
        </div>

        <div>
          <label className="field-label">Loại media</label>
          <Segmented
            value={config.mediaType}
            onChange={changeMediaType}
            disabled={running}
            options={[
              { value: 'image', label: 'Ảnh', icon: ImageIcon },
              { value: 'video', label: 'Video', icon: Film },
            ]}
          />
        </div>

        <div>
          <label className="field-label flex items-center gap-1.5">
            <Cpu className="size-3.5" /> Model AI
          </label>
          <select
            value={config.model}
            onChange={(e) => set('model')(e.target.value)}
            disabled={running}
            className="input disabled:opacity-60"
          >
            {MODELS[config.mediaType].map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="field-label">Tỷ lệ khung hình</label>
          <Segmented
            value={config.aspectRatio}
            onChange={set('aspectRatio')}
            disabled={running}
            options={[
              { value: '16:9', label: '16:9 Ngang', icon: RectangleHorizontal },
              { value: '9:16', label: '9:16 Dọc', icon: RectangleVertical },
            ]}
          />
        </div>

        <div>
          <label className="field-label flex justify-between">
            <span>Số luồng song song (Concurrency)</span>
            <span className="text-violet-400 font-semibold">{config.concurrency}</span>
          </label>
          <input
            type="range"
            min={1}
            max={5}
            value={config.concurrency}
            onChange={(e) => set('concurrency')(Number(e.target.value))}
            disabled={running}
            className="w-full accent-violet-500"
          />
          <div className="flex justify-between text-[10px] text-zinc-600 px-0.5">
            {[1, 2, 3, 4, 5].map((n) => (
              <span key={n}>{n}</span>
            ))}
          </div>
        </div>
      </div>

      <div className="p-3 border-t border-zinc-800 grid grid-cols-2 gap-2 shrink-0">
        <button
          onClick={onStart}
          disabled={running || prompts.length === 0}
          className="flex items-center justify-center gap-2 h-10 rounded-md bg-violet-600 hover:bg-violet-500 text-white text-sm font-semibold transition disabled:opacity-40 disabled:hover:bg-violet-600"
        >
          <Play className="size-4 fill-current" /> Bắt đầu
        </button>
        <button
          onClick={onStop}
          disabled={!running}
          className="flex items-center justify-center gap-2 h-10 rounded-md bg-zinc-800 hover:bg-red-600/80 text-zinc-200 text-sm font-semibold transition disabled:opacity-40 disabled:hover:bg-zinc-800"
        >
          <Square className="size-3.5 fill-current" /> Dừng
        </button>
      </div>
    </section>
  )
}

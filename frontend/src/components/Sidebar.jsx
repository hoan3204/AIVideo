import { FileText, Images, Mic, Clapperboard, History, Settings, Sparkles } from 'lucide-react'

export const MENU = [
  { id: 'script', label: 'Tạo Kịch Bản AI', icon: FileText },
  { id: 'batch', label: 'Tạo Ảnh/Video Hàng Loạt', icon: Images },
  { id: 'voice', label: 'Tạo Voice', icon: Mic },
  { id: 'edit', label: 'Ghép Video Hậu Kỳ', icon: Clapperboard },
  { id: 'history', label: 'Lịch Sử Dự Án', icon: History },
]

export default function Sidebar({ active, onChange }) {
  return (
    <aside className="w-60 shrink-0 bg-zinc-900/60 border-r border-zinc-800 flex flex-col">
      <div className="h-14 flex items-center gap-2.5 px-4 border-b border-zinc-800">
        <div className="size-8 rounded-lg bg-gradient-to-br from-violet-500 to-fuchsia-600 grid place-items-center shadow-lg shadow-violet-900/40">
          <Sparkles className="size-4 text-white" />
        </div>
        <div className="leading-tight">
          <div className="font-semibold text-sm text-zinc-100">AutoVideo Studio</div>
          <div className="text-[10px] text-zinc-500">AI Batch Production</div>
        </div>
      </div>

      <nav className="flex-1 p-2 space-y-0.5">
        <div className="px-2 pt-2 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-zinc-600">
          Chức năng
        </div>
        {MENU.map(({ id, label, icon: Icon }) => {
          const isActive = active === id
          return (
            <button
              key={id}
              onClick={() => onChange(id)}
              className={`w-full flex items-center gap-3 px-3 py-2 rounded-md text-sm transition text-left ${
                isActive
                  ? 'bg-violet-600/15 text-violet-300 ring-1 ring-inset ring-violet-500/30'
                  : 'text-zinc-400 hover:bg-zinc-800/70 hover:text-zinc-200'
              }`}
            >
              <Icon className="size-4 shrink-0" />
              <span className="truncate">{label}</span>
            </button>
          )
        })}
      </nav>

      <div className="p-2 border-t border-zinc-800">
        <button className="w-full flex items-center gap-3 px-3 py-2 rounded-md text-sm text-zinc-500 hover:bg-zinc-800/70 hover:text-zinc-300 transition">
          <Settings className="size-4" />
          Cài đặt
        </button>
        <div className="px-3 pt-2 text-[10px] text-zinc-600">v0.1.0 · Đồ án tốt nghiệp</div>
      </div>
    </aside>
  )
}

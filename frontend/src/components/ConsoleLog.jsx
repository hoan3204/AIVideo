import { useEffect, useRef } from 'react'
import { Terminal, Trash2 } from 'lucide-react'

const LEVEL_STYLE = {
  info: 'text-sky-400',
  success: 'text-emerald-400',
  warn: 'text-amber-400',
  error: 'text-red-400',
}

const fmtTime = (ts) =>
  new Date(ts).toLocaleTimeString('vi-VN', { hour12: false }) +
  '.' +
  String(new Date(ts).getMilliseconds()).padStart(3, '0')

export default function ConsoleLog({ logs, onClear, running, placeholder = '$ Sẵn sàng. Nhập prompt và nhấn "Bắt đầu" để chạy.' }) {
  const endRef = useRef(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' })
  }, [logs])

  return (
    <section className="panel flex flex-col min-h-0 h-full">
      <div className="panel-header">
        <span className="flex items-center gap-2">
          <Terminal className="size-3.5" /> Console Log
          {running && (
            <span className="flex items-center gap-1.5 normal-case tracking-normal font-medium text-emerald-400">
              <span className="size-1.5 rounded-full bg-emerald-400 animate-pulse" /> đang chạy
            </span>
          )}
        </span>
        <button
          onClick={onClear}
          className="flex items-center gap-1 normal-case tracking-normal font-medium text-zinc-500 hover:text-zinc-200"
        >
          <Trash2 className="size-3.5" /> Xóa
        </button>
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto bg-zinc-950/70 px-3 py-2 font-mono text-[12px] leading-5">
        {logs.length === 0 ? (
          <div className="text-zinc-600">{placeholder}</div>
        ) : (
          logs.map((l) => (
            <div key={l.id} className="flex gap-3 whitespace-pre-wrap">
              <span className="text-zinc-600 shrink-0">{fmtTime(l.ts)}</span>
              <span className={`shrink-0 w-14 uppercase ${LEVEL_STYLE[l.level] ?? 'text-zinc-400'}`}>
                {l.level}
              </span>
              <span className="text-zinc-300">{l.message}</span>
            </div>
          ))
        )}
        <div ref={endRef} />
      </div>
    </section>
  )
}

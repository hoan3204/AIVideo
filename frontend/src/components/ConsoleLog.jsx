import { useEffect, useRef } from 'react'

const LEVEL = {
  info: ['Tin', 'text-neutral-600'],
  success: ['Xong', 'text-primary'],
  warn: ['Chú ý', 'text-neutral-900'],
  error: ['Lỗi', 'text-error font-bold'],
}

const fmtTime = (ts) =>
  new Date(ts).toLocaleTimeString('vi-VN', { hour12: false }) +
  '.' +
  String(new Date(ts).getMilliseconds()).padStart(3, '0')

export default function ConsoleLog({ logs, onClear, running, placeholder = 'Chưa có nhật ký. Nhập prompt rồi nhấn "Bắt đầu".' }) {
  const endRef = useRef(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' })
  }, [logs])

  return (
    <section className="panel flex flex-col min-h-0 h-full">
      <div className="panel-header">
        <span>
          <span className="panel-title">Nhật ký</span>
          {running && <span className="ml-2 text-primary">Đang chạy</span>}
        </span>
        <button onClick={onClear} className="link">
          Xoá nhật ký
        </button>
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto px-3 py-2 font-mono text-xs leading-5">
        {logs.length === 0 ? (
          <div className="text-neutral-600">{placeholder}</div>
        ) : (
          logs.map((l) => {
            const [label, cls] = LEVEL[l.level] ?? [l.level, 'text-neutral-600']
            return (
              <div key={l.id} className="flex gap-3 whitespace-pre-wrap">
                <span className="text-neutral-500 shrink-0">{fmtTime(l.ts)}</span>
                <span className={`shrink-0 w-12 ${cls}`}>{label}</span>
                <span className="min-w-0 break-words">{l.message}</span>
              </div>
            )
          })
        )}
        <div ref={endRef} />
      </div>
    </section>
  )
}

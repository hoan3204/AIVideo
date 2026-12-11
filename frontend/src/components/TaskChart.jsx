import { useState } from 'react'
import { BarChart3, Table2 } from 'lucide-react'

/*
 * Biểu đồ cột chồng: số tác vụ mỗi ngày theo loại.
 * Bảng màu categorical cho nền tối (#18181b) — đã kiểm tra CVD/độ tương phản bằng validator của skill dataviz.
 * Cột có khe 2px giữa các đoạn, bo 4px ở đầu cột, tooltip khi rê chuột, có chế độ xem dạng bảng.
 */
export const SERIES = [
  { key: 'media', label: 'Ảnh/Video', color: '#338ced' },
  { key: 'voice', label: 'Voice', color: '#e76624' },
  { key: 'render', label: 'Ghép video', color: '#00a888' },
]

const dayLabel = (d) => {
  const [, m, day] = d.split('-')
  return `${day}/${m}`
}

export default function TaskChart({ data = [], title = 'Tác vụ theo ngày' }) {
  const [hover, setHover] = useState(null)
  const [asTable, setAsTable] = useState(false)
  const totals = data.map((d) => SERIES.reduce((s, x) => s + (d[x.key] || 0), 0))
  const max = Math.max(1, ...totals)
  const nice = max <= 4 ? 4 : Math.ceil(max / 4) * 4
  const ticks = [0, nice / 4, nice / 2, (3 * nice) / 4, nice]
  const H = 160

  return (
    <section className="panel flex flex-col">
      <div className="panel-header">
        <span className="flex items-center gap-2">
          <BarChart3 className="size-3.5" /> {title}
        </span>
        <div className="flex items-center gap-3 normal-case tracking-normal font-normal">
          {SERIES.map((s) => (
            <span key={s.key} className="flex items-center gap-1.5 text-zinc-400">
              <span className="size-2.5 rounded-sm" style={{ background: s.color }} />
              {s.label}
            </span>
          ))}
          <button
            onClick={() => setAsTable((v) => !v)}
            className="p-1 rounded hover:bg-zinc-800 text-zinc-400"
            aria-label={asTable ? 'Xem biểu đồ' : 'Xem dạng bảng'}
            title={asTable ? 'Xem biểu đồ' : 'Xem dạng bảng'}
          >
            {asTable ? <BarChart3 className="size-3.5" /> : <Table2 className="size-3.5" />}
          </button>
        </div>
      </div>

      {asTable ? (
        <div className="max-h-64 overflow-y-auto">
          <table className="w-full text-xs">
            <thead className="text-zinc-500 sticky top-0 bg-zinc-900">
              <tr>
                <th className="text-left font-medium px-3 py-1.5">Ngày</th>
                {SERIES.map((s) => (
                  <th key={s.key} className="text-right font-medium px-3 py-1.5">{s.label}</th>
                ))}
                <th className="text-right font-medium px-3 py-1.5">Tổng</th>
              </tr>
            </thead>
            <tbody className="text-zinc-300 tabular-nums">
              {data.map((d, i) => (
                <tr key={d.date} className="border-t border-zinc-800/70">
                  <td className="px-3 py-1">{dayLabel(d.date)}</td>
                  {SERIES.map((s) => (
                    <td key={s.key} className="text-right px-3 py-1">{d[s.key] || 0}</td>
                  ))}
                  <td className="text-right px-3 py-1 font-medium">{totals[i]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="p-3 pl-1 flex gap-1">
          {/* trục y */}
          <div className="relative w-7 shrink-0 text-[10px] text-zinc-500 tabular-nums" style={{ height: H }}>
            {ticks.map((t) => (
              <span key={t} className="absolute right-1 -translate-y-1/2" style={{ top: H - (t / nice) * H }}>
                {t}
              </span>
            ))}
          </div>
          <div className="flex-1 min-w-0">
            <div className="relative" style={{ height: H }}>
              {ticks.map((t) => (
                <div key={t} className="absolute inset-x-0 border-t border-zinc-800" style={{ top: H - (t / nice) * H }} />
              ))}
              <div className="absolute inset-0 flex items-end gap-1">
                {data.map((d, i) => (
                  <div
                    key={d.date}
                    className="relative flex-1 h-full flex flex-col justify-end items-center"
                    onMouseEnter={() => setHover(i)}
                    onMouseLeave={() => setHover(null)}
                  >
                    {/* vùng rê chuột rộng hơn cột */}
                    <div className={`absolute inset-0 rounded ${hover === i ? 'bg-zinc-800/50' : ''}`} />
                    <div className="relative w-full max-w-6 flex flex-col-reverse gap-[2px]">
                      {SERIES.map((s, si) => {
                        const v = d[s.key] || 0
                        if (!v) return null
                        const topmost = SERIES.slice(si + 1).every((x) => !(d[x.key] || 0))
                        return (
                          <div
                            key={s.key}
                            style={{ height: Math.max(2, (v / nice) * H - 2), background: s.color }}
                            className={topmost ? 'rounded-t' : ''}
                          />
                        )
                      })}
                    </div>
                    {hover === i && (
                      <div className="absolute bottom-full mb-2 z-10 whitespace-nowrap px-2.5 py-2 rounded-md bg-zinc-950 border border-zinc-700 shadow-xl text-xs">
                        <div className="font-medium text-zinc-200 mb-1">{dayLabel(d.date)} · {totals[i]} tác vụ</div>
                        {SERIES.map((s) => (
                          <div key={s.key} className="flex items-center gap-2 text-zinc-400">
                            <span className="size-2 rounded-sm" style={{ background: s.color }} />
                            <span className="flex-1">{s.label}</span>
                            <span className="text-zinc-200 tabular-nums">{d[s.key] || 0}</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
            <div className="flex gap-1 mt-1 text-[10px] text-zinc-500">
              {data.map((d, i) => (
                <span key={d.date} className="flex-1 text-center truncate">
                  {i % 2 === data.length % 2 ? '' : dayLabel(d.date)}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}
    </section>
  )
}

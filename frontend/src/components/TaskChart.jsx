import { useState } from 'react'

/*
 * Biểu đồ cột chồng: số tác vụ mỗi ngày theo loại.
 * Ba loại dùng ba sắc độ của màu chủ đạo; có chú giải, tooltip khi rê chuột và chế độ xem dạng bảng.
 */
export const SERIES = [
  { key: 'media', label: 'Ảnh/video', color: '#174a79' },
  { key: 'voice', label: 'Giọng đọc', color: '#4a8cc7' },
  { key: 'render', label: 'Ghép video', color: '#86b6de' },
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
    <section className="panel flex flex-col shrink-0">
      <div className="panel-header">
        <span className="panel-title">{title}</span>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          {SERIES.map((s) => (
            <span key={s.key} className="flex items-center gap-1.5 text-neutral-700">
              <span className="size-3" style={{ background: s.color }} />
              {s.label}
            </span>
          ))}
          <button onClick={() => setAsTable((v) => !v)} className="link">
            {asTable ? 'Xem biểu đồ' : 'Xem dạng bảng'}
          </button>
        </div>
      </div>

      {asTable ? (
        <div className="max-h-64 overflow-y-auto">
          <table className="table">
            <thead className="sticky top-0">
              <tr>
                <th>Ngày</th>
                {SERIES.map((s) => (
                  <th key={s.key} className="num">{s.label}</th>
                ))}
                <th className="num">Tổng</th>
              </tr>
            </thead>
            <tbody>
              {data.map((d, i) => (
                <tr key={d.date}>
                  <td>{dayLabel(d.date)}</td>
                  {SERIES.map((s) => (
                    <td key={s.key} className="num">{d[s.key] || 0}</td>
                  ))}
                  <td className="num font-semibold">{totals[i]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="p-3 pt-4 pl-1 flex gap-1">
          {/* trục y */}
          <div className="relative w-7 shrink-0 text-xs text-neutral-600 tabular-nums" style={{ height: H }}>
            {ticks.map((t) => (
              <span key={t} className="absolute right-1 -translate-y-1/2" style={{ top: H - (t / nice) * H }}>
                {t}
              </span>
            ))}
          </div>
          <div className="flex-1 min-w-0">
            <div className="relative" style={{ height: H }}>
              {ticks.map((t) => (
                <div key={t} className="absolute inset-x-0 border-t border-neutral-200" style={{ top: H - (t / nice) * H }} />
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
                    <div className={`absolute inset-0 ${hover === i ? 'bg-neutral-100' : ''}`} />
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
                      <div className={`absolute top-1 ${i < data.length / 2 ? 'left-full' : 'right-full'} z-10 pointer-events-none whitespace-nowrap px-2.5 py-2 rounded bg-white border border-neutral-400 text-xs`}>
                        <div className="font-semibold mb-1">{dayLabel(d.date)}: {totals[i]} tác vụ</div>
                        {SERIES.map((s) => (
                          <div key={s.key} className="flex items-center gap-2 text-neutral-700">
                            <span className="size-2" style={{ background: s.color }} />
                            <span className="flex-1">{s.label}</span>
                            <span className="tabular-nums">{d[s.key] || 0}</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
            <div className="flex gap-1 mt-1 text-xs text-neutral-600">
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

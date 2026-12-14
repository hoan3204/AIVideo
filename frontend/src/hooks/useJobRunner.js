import { useCallback, useEffect, useRef, useState } from 'react'
import { api, wsUrl } from '../api'
import { apiError } from './useTask'

/*
 * Hợp đồng giao tiếp với backend FastAPI (sẽ cài đặt ở bước sau):
 *
 *   POST /api/jobs            body: { prompts, model, media_type, aspect_ratio, concurrency }
 *                             trả về: { job_id }
 *   POST /api/jobs/{id}/stop  dừng job
 *   WS   /ws/jobs/{id}        server đẩy các sự kiện JSON:
 *        { type: 'log',   level: 'info'|'success'|'warn'|'error', message, ts }
 *        { type: 'scene', index, status: 'pending'|'processing'|'done'|'error',
 *                         progress?, media_url?, media_type?, error? }
 *        { type: 'job',   status: 'running'|'done'|'stopped' }
 *
 * Nếu backend chưa chạy, hook tự chuyển sang "mô phỏng cục bộ" trong trình duyệt
 * (cũng giới hạn số luồng song song như asyncio.Semaphore) để test giao diện.
 */

export const STATUS = {
  pending: 'pending',
  processing: 'processing',
  done: 'done',
  error: 'error',
}

const now = () => new Date().toISOString()

export function parsePrompts(text) {
  return text
    .split(/\n\s*\n/)
    .map((p) => p.trim().replace(/\s*\n\s*/g, ' '))
    .filter(Boolean)
}

/* Ảnh mẫu SVG tạo tại chỗ (không cần mạng) cho chế độ mô phỏng */
function mockMedia(index, aspect) {
  const [w, h] = aspect === '9:16' ? [540, 960] : [960, 540]
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">
    <rect width="100%" height="100%" fill="#d4d4d4"/>
    <text x="50%" y="50%" text-anchor="middle" dominant-baseline="middle" font-family="Segoe UI, sans-serif"
      font-size="${Math.min(w, h) * 0.12}" fill="#404040">Cảnh ${index}</text>
    <text x="50%" y="${h * 0.62}" text-anchor="middle" font-family="Segoe UI, sans-serif"
      font-size="${Math.min(w, h) * 0.05}" fill="#525252">Ảnh mô phỏng ${aspect}</text>
  </svg>`
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`
}

export function useJobRunner() {
  const [scenes, setScenes] = useState([])
  const [logs, setLogs] = useState([])
  const [running, setRunning] = useState(false)
  const [backend, setBackend] = useState('checking') // 'online' | 'offline' | 'checking'
  const [jobId, setJobId] = useState(null)
  const [finishedAt, setFinishedAt] = useState(0) // tăng mỗi khi 1 lô kết thúc -> các tab khác làm mới dữ liệu

  const wsRef = useRef(null)
  const jobIdRef = useRef(null)
  const localStopRef = useRef(false)

  const log = useCallback((message, level = 'info', ts = now()) => {
    setLogs((prev) => [...prev.slice(-999), { id: crypto.randomUUID(), ts, level, message }])
  }, [])

  const patchScene = useCallback((index, patch) => {
    setScenes((prev) => prev.map((s) => (s.index === index ? { ...s, ...patch } : s)))
  }, [])

  /* Kiểm tra backend định kỳ */
  useEffect(() => {
    let alive = true
    const check = async () => {
      try {
        const r = await api('/api/health', { signal: AbortSignal.timeout(1500) })
        if (alive) setBackend(r.ok ? 'online' : 'offline')
      } catch {
        if (alive) setBackend('offline')
      }
    }
    check()
    const t = setInterval(check, 5000)
    return () => {
      alive = false
      clearInterval(t)
    }
  }, [])

  /* ---------- Chế độ mô phỏng cục bộ ---------- */
  const runLocalMock = useCallback(
    async (items, { concurrency, aspect_ratio, model }) => {
      localStopRef.current = false
      log(`Backend chưa kết nối — chạy MÔ PHỎNG CỤC BỘ với ${concurrency} luồng song song`, 'warn')
      let cursor = 0
      const worker = async (wid) => {
        while (!localStopRef.current && cursor < items.length) {
          const scene = items[cursor++]
          patchScene(scene.index, { status: STATUS.processing, progress: 0 })
          log(`[Luồng ${wid}] Bắt đầu phân cảnh #${scene.index} (${model})`)
          const total = 2000 + Math.random() * 1500
          const start = performance.now()
          while (performance.now() - start < total) {
            if (localStopRef.current) {
              patchScene(scene.index, { status: STATUS.pending, progress: 0 })
              return
            }
            await new Promise((r) => setTimeout(r, 200))
            patchScene(scene.index, {
              progress: Math.min(99, Math.round(((performance.now() - start) / total) * 100)),
            })
          }
          if (Math.random() < 0.1) {
            patchScene(scene.index, { status: STATUS.error, progress: 0, error: 'Mock: lỗi ngẫu nhiên' })
            log(`[Luồng ${wid}] Phân cảnh #${scene.index} thất bại (lỗi giả lập)`, 'error')
          } else {
            patchScene(scene.index, {
              status: STATUS.done,
              progress: 100,
              media_url: mockMedia(scene.index, aspect_ratio),
              media_type: 'image',
            })
            log(`[Luồng ${wid}] Hoàn thành phân cảnh #${scene.index} sau ${(total / 1000).toFixed(1)}s`, 'success')
          }
        }
      }
      await Promise.all(
        Array.from({ length: Math.min(concurrency, items.length) }, (_, i) => worker(i + 1)),
      )
      log(localStopRef.current ? 'Đã dừng tiến trình.' : 'Đã xử lý xong toàn bộ phân cảnh.', localStopRef.current ? 'warn' : 'success')
      setRunning(false)
    },
    [log, patchScene],
  )

  /* ---------- Chế độ backend thật ---------- */
  const runRemote = useCallback(
    async (payload) => {
      const res = await api('/api/jobs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      // 4xx (chưa đăng nhập, sai dữ liệu, hết hạn mức...) là lỗi thật -> báo người dùng, không lùi về mô phỏng
      if (res.status >= 400 && res.status < 500)
        throw Object.assign(new Error(await apiError(res)), { fatal: true })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const { job_id } = await res.json()
      jobIdRef.current = job_id
      setJobId(job_id)
      log(`Đã tạo job ${job_id}, đang kết nối WebSocket...`)
      const ws = new WebSocket(wsUrl(`/ws/jobs/${job_id}`))
      wsRef.current = ws
      ws.onmessage = (e) => {
        const msg = JSON.parse(e.data)
        if (msg.type === 'log') log(msg.message, msg.level, msg.ts)
        else if (msg.type === 'scene') {
          const { type, index, ...patch } = msg
          patchScene(index, patch)
        } else if (msg.type === 'job' && msg.status !== 'running') {
          setRunning(false)
          setFinishedAt(Date.now())
          ws.close()
        }
      }
      ws.onerror = () => log('Lỗi kết nối WebSocket', 'error')
      ws.onclose = () => {
        wsRef.current = null
        setRunning(false)
      }
    },
    [log, patchScene],
  )

  const start = useCallback(
    async ({ prompts, model, mediaType, aspectRatio, concurrency, script }) => {
      if (running || prompts.length === 0) return
      const items = prompts.map((prompt, i) => ({
        index: i + 1,
        prompt,
        status: STATUS.pending,
        progress: 0,
        media_url: null,
        media_type: null,
        error: null,
      }))
      setScenes(items)
      setRunning(true)
      log(`Bắt đầu: ${prompts.length} phân cảnh · model=${model} · ${mediaType} · ${aspectRatio} · ${concurrency} luồng`)

      const payload = {
        prompts,
        model,
        media_type: mediaType,
        aspect_ratio: aspectRatio,
        concurrency,
        script: script || null,
      }
      // Kiểm tra lại backend ngay lúc bắt đầu (trạng thái định kỳ có thể đã cũ) — chạy mô phỏng cục bộ
      // sẽ KHÔNG tạo project nên các tab Voice / Ghép video không thể dùng lô này.
      let online = backend === 'online'
      if (!online) {
        try {
          online = (await api('/api/health', { signal: AbortSignal.timeout(4000) })).ok
          if (online) setBackend('online')
        } catch {
          online = false
        }
      }
      if (online) {
        try {
          await runRemote(payload)
          return
        } catch (err) {
          if (err.fatal) {
            log(`Backend từ chối yêu cầu: ${err.message}`, 'error')
            setRunning(false)
            return
          }
          log(`Không gọi được backend (${err.message}), chuyển sang mô phỏng`, 'warn')
        }
      }
      log('Lưu ý: chế độ mô phỏng cục bộ không lưu dự án — trang Tạo giọng đọc và Ghép video sẽ không thấy lô này.', 'warn')
      runLocalMock(items, payload)
    },
    [running, backend, log, runRemote, runLocalMock],
  )

  const stop = useCallback(async () => {
    if (!running) return
    log('Đang gửi yêu cầu dừng...', 'warn')
    localStopRef.current = true
    if (wsRef.current && jobIdRef.current) {
      try {
        await api(`/api/jobs/${jobIdRef.current}/stop`, { method: 'POST' })
      } catch {
        wsRef.current?.close()
      }
    }
  }, [running, log])

  const clearLogs = useCallback(() => setLogs([]), [])

  /* Hiển thị lại các phân cảnh của 1 dự án cũ (mở từ Lịch sử) */
  const loadScenes = useCallback(
    (items) => {
      if (running) return
      jobIdRef.current = null
      setScenes(items)
    },
    [running],
  )

  useEffect(() => () => wsRef.current?.close(), [])

  return { scenes, logs, running, backend, jobId, finishedAt, start, stop, clearLogs, loadScenes }
}

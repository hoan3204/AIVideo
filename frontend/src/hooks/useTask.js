import { useCallback, useEffect, useRef, useState } from 'react'

/*
 * Hook chung cho các tác vụ nền của backend (Voice, Ghép video):
 *   POST {url}  -> { job_id, project_id, ... }
 *   WS   /ws/jobs/{job_id} -> sự kiện log / scene / result / job (giống tab Tạo Ảnh/Video)
 */

const now = () => new Date().toISOString()

export async function apiError(res) {
  try {
    const body = await res.json()
    if (Array.isArray(body.detail))
      return body.detail.map((d) => `${(d.loc || []).slice(1).join('.')}: ${d.msg}`).join('; ')
    return body.detail || `HTTP ${res.status}`
  } catch {
    return `HTTP ${res.status}`
  }
}

export function usePersistentState(key, initial) {
  const [value, setValue] = useState(() => {
    try {
      const raw = localStorage.getItem(key)
      return raw != null ? JSON.parse(raw) : initial
    } catch {
      return initial
    }
  })
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(value))
    } catch {
      /* hết dung lượng / chế độ ẩn danh: bỏ qua */
    }
  }, [key, value])
  return [value, setValue]
}

export function useTask() {
  const [scenes, setScenes] = useState([])
  const [logs, setLogs] = useState([])
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState(null)
  const [status, setStatus] = useState(null)
  const wsRef = useRef(null)
  const jobIdRef = useRef(null)

  const log = useCallback((message, level = 'info', ts = now()) => {
    setLogs((prev) => [...prev.slice(-999), { id: crypto.randomUUID(), ts, level, message }])
  }, [])

  const upsertScene = useCallback((index, patch) => {
    setScenes((prev) =>
      prev.some((s) => s.index === index)
        ? prev.map((s) => (s.index === index ? { ...s, ...patch } : s))
        : [...prev, { index, ...patch }].sort((a, b) => a.index - b.index),
    )
  }, [])

  const start = useCallback(
    async (url, payload, initialScenes = []) => {
      if (running) return null
      setScenes(initialScenes)
      setResult(null)
      setStatus('running')
      setRunning(true)
      let data
      try {
        const res = await fetch(url, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        })
        if (!res.ok) throw new Error(await apiError(res))
        data = await res.json()
      } catch (err) {
        log(`Không gọi được backend: ${err.message}`, 'error')
        setRunning(false)
        setStatus('error')
        return null
      }
      jobIdRef.current = data.job_id
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      const ws = new WebSocket(`${proto}://${location.host}/ws/jobs/${data.job_id}`)
      wsRef.current = ws
      ws.onmessage = (e) => {
        const msg = JSON.parse(e.data)
        if (msg.type === 'log') log(msg.message, msg.level, msg.ts)
        else if (msg.type === 'scene') {
          const { type, index, ...patch } = msg
          upsertScene(index, patch)
        } else if (msg.type === 'result') {
          const { type, ...rest } = msg
          setResult(rest)
        } else if (msg.type === 'job' && msg.status !== 'running') {
          setStatus(msg.status)
          setRunning(false)
          ws.close()
        }
      }
      ws.onerror = () => log('Lỗi kết nối WebSocket', 'error')
      ws.onclose = () => {
        wsRef.current = null
        setRunning(false)
      }
      return data
    },
    [running, log, upsertScene],
  )

  const stop = useCallback(async () => {
    if (!running || !jobIdRef.current) return
    log('Đang gửi yêu cầu dừng...', 'warn')
    try {
      await fetch(`/api/jobs/${jobIdRef.current}/stop`, { method: 'POST' })
    } catch {
      wsRef.current?.close()
    }
  }, [running, log])

  const clearLogs = useCallback(() => setLogs([]), [])

  /* Xoá kết quả của lần chạy trước (vd. khi người dùng chuyển sang dự án khác) */
  const reset = useCallback(() => {
    if (running) return
    setScenes([])
    setResult(null)
    setStatus(null)
  }, [running])

  useEffect(() => () => wsRef.current?.close(), [])

  return { scenes, logs, running, result, status, start, stop, log, clearLogs, setScenes, reset }
}

import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'

/* Danh sách dự án từ SQLite (GET /api/projects) — dùng chung cho Voice, Ghép Video, Lịch sử */
export function useProjects() {
  const [projects, setProjects] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const seq = useRef(0)

  const refresh = useCallback(async () => {
    const my = ++seq.current
    setLoading(true)
    try {
      const r = await api('/api/projects')
      if (!r.ok) throw new Error(`HTTP ${r.status}`)
      const data = await r.json()
      if (my === seq.current) {
        setProjects(data)
        setError(null)
      }
    } catch {
      if (my === seq.current) setError('Không tải được danh sách dự án. Kiểm tra lại máy chủ.')
    } finally {
      if (my === seq.current) setLoading(false)
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  return { projects, loading, error, refresh }
}

export async function fetchProject(id) {
  const r = await api(`/api/projects/${id}`)
  if (r.status === 404) return null
  if (!r.ok) throw new Error(`HTTP ${r.status}`)
  return r.json()
}

/** Tên file tải về dễ nhận biết: lấy theo tiêu đề video, bỏ ký tự Windows cấm. */
export function downloadName(title, fallback, ext) {
  const clean = (title || '')
    .normalize('NFC')
    .replace(/[\\/:*?"<>|\u0000-\u001f]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/[. ]+$/, '')
    .slice(0, 80)
    .trim()
  return `${clean || fallback || 'video'}.${ext}`
}

export function fmtDateTime(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  const today = new Date()
  const time = d.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit', hour12: false })
  if (d.toDateString() === today.toDateString()) return `Hôm nay ${time}`
  return `${d.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric' })} ${time}`
}

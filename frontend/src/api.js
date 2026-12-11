/*
 * Gọi API kèm JWT.
 *  - api(url, options): giống fetch() nhưng tự thêm header Authorization: Bearer <token>
 *  - wsUrl(path): URL WebSocket kèm ?token= (trình duyệt không gửi được header khi mở WebSocket)
 * Khi server trả 401 (token hết hạn / bị thu hồi) -> xoá token và phát sự kiện 'avs:logout'.
 */
const TOKEN_KEY = 'avs.token'

export const getToken = () => localStorage.getItem(TOKEN_KEY)

export function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

export async function api(url, options = {}) {
  const token = getToken()
  const headers = new Headers(options.headers || {})
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (options.json !== undefined) {
    headers.set('Content-Type', 'application/json')
    options = { ...options, body: JSON.stringify(options.json) }
  }
  const res = await fetch(url, { ...options, headers })
  if (res.status === 401 && token) {
    setToken(null)
    window.dispatchEvent(new Event('avs:logout'))
  }
  return res
}

export function wsUrl(path) {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${location.host}${path}?token=${encodeURIComponent(getToken() || '')}`
}

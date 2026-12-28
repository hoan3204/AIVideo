/* Đổi mã kỹ thuật (model, giọng đọc, nguồn kịch bản) thành chữ dễ đọc */

const MODEL = {
  'cf-flux-schnell': 'FLUX Schnell',
  'flux-schnell': 'FLUX Schnell',
  'hf-space-flux': 'FLUX Schnell (HF Space)',
  'flux-pro': 'FLUX Pro',
  imagen: 'Google Imagen',
  sdxl: 'Stable Diffusion XL',
  veo: 'Google Veo',
  kling: 'Kling AI',
  runway: 'Runway',
  'mock-image': 'giả lập',
  'mock-video': 'giả lập',
}

const VOICE = {
  'vi-VN-HoaiMyNeural': 'Hoài My',
  'vi-VN-NamMinhNeural': 'Nam Minh',
  'vi-healing-hoaimy': 'Hoài My chữa lành',
  'vi-confide-hoaimy': 'Hoài My tâm sự',
  'vi-meditate-hoaimy': 'Hoài My thiền định',
  'vi-warm-namminh': 'Nam Minh trầm ấm',
  'vi-healing-namminh': 'Nam Minh chữa lành',
  'vi-ava-multi': 'Ava ấm áp',
  'vi-andrew-multi': 'Andrew trầm ấm',
}

const SOURCE = {
  gemini: 'Gemini',
  groq: 'Groq',
  cloudflare: 'Cloudflare AI',
  mock: 'mẫu có sẵn',
  manual: 'nhập tay',
  import: 'nhập từ JSON',
}

const ASPECT = { '16:9': 'Ngang 16:9', '9:16': 'Dọc 9:16' }

// giọng chưa có trong bảng: "en-US-JennyNeural" -> "Jenny"
const voiceName = (id) => VOICE[id] || id.replace(/^[a-z]{2}-[A-Z]{2}-/, '').replace(/Neural$/, '')

/** VD: "Ảnh: FLUX Schnell · Giọng: Nam Minh trầm ấm · Dọc 9:16 · Kịch bản: Gemini" */
export function projectInfo(p) {
  return [
    p.model && `${p.media_type === 'video' ? 'Video' : 'Ảnh'}: ${MODEL[p.model] || p.model}`,
    p.voice && `Giọng: ${voiceName(p.voice)}`,
    p.aspect_ratio && (ASPECT[p.aspect_ratio] || p.aspect_ratio),
    p.script_source && `Kịch bản: ${SOURCE[p.script_source] || p.script_source}`,
  ]
    .filter(Boolean)
    .join(' · ')
}

/** Chủ đề của dự án. Kịch bản nhập từ JSON không có chủ đề riêng nên dùng tên dự án. */
export const projectTopic = (p) => (p.script_source === 'import' ? p.title : p.topic || p.title) || ''

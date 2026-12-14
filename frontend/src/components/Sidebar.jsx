import { useAuth } from '../auth'

export const MENU = [
  { id: 'script', label: 'Tạo kịch bản' },
  { id: 'batch', label: 'Tạo ảnh/video' },
  { id: 'voice', label: 'Tạo giọng đọc' },
  { id: 'edit', label: 'Ghép video' },
  { id: 'history', label: 'Danh sách dự án' },
]

export const ACCOUNT_MENU = [
  { id: 'account', label: 'Tài khoản' },
  { id: 'admin', label: 'Quản trị', admin: true },
]

export const ALL_MENU = [...MENU, ...ACCOUNT_MENU]

function NavButton({ id, label, active, onChange }) {
  const isActive = active === id
  return (
    <button
      onClick={() => onChange(id)}
      aria-current={isActive ? 'page' : undefined}
      className={`block w-full px-3 py-2 rounded text-left ${
        isActive ? 'bg-primary text-white' : 'text-neutral-800 hover:bg-neutral-100'
      }`}
    >
      {label}
    </button>
  )
}

export default function Sidebar({ active, onChange }) {
  const { user, logout } = useAuth()
  return (
    <aside className="w-52 shrink-0 bg-white border-r border-neutral-300 flex flex-col">
      <div className="h-12 flex items-center px-4 border-b border-neutral-300 font-semibold text-neutral-900">
        AutoVideo Studio
      </div>

      <nav className="flex-1 min-h-0 overflow-y-auto p-2">
        {MENU.map((m) => (
          <NavButton key={m.id} {...m} active={active} onChange={onChange} />
        ))}
        <hr className="my-2 border-neutral-300" />
        {ACCOUNT_MENU.filter((m) => !m.admin || user.role === 'admin').map((m) => (
          <NavButton key={m.id} {...m} active={active} onChange={onChange} />
        ))}
      </nav>

      <div className="px-4 py-3 border-t border-neutral-300">
        <div className="break-words font-medium" title={user.email}>
          {user.full_name || user.email}
        </div>
        <div className="hint">{user.role === 'admin' ? 'Quản trị viên' : 'Người dùng'}</div>
        <button onClick={logout} className="link mt-1">
          Đăng xuất
        </button>
        <div className="hint mt-2">v1.0.0 - Đồ án tốt nghiệp</div>
      </div>
    </aside>
  )
}

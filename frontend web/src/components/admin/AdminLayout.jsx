import { useState } from 'react'
import { Link, NavLink, Outlet } from 'react-router-dom'
import { Wheat, Menu, X, LayoutGrid, Users, Sprout, Bug, LineChart, Landmark } from 'lucide-react'

const nav = [
  { to: '/admin', end: true, icon: LayoutGrid, label: 'Overview' },
  { to: '/admin/farmers', icon: Users, label: 'Farmers' },
  { to: '/admin/crops', icon: Sprout, label: 'Crops' },
  { to: '/admin/diseases', icon: Bug, label: 'Diseases' },
  { to: '/admin/market', icon: LineChart, label: 'Market Data' },
  { to: '/admin/schemes', icon: Landmark, label: 'Schemes' },
]

export default function AdminLayout() {
  const [open, setOpen] = useState(false)

  return (
    <div className="bg-app flex min-h-screen">
      {open && <div onClick={() => setOpen(false)} className="fixed inset-0 z-40 bg-ink/30 backdrop-blur-sm lg:hidden" />}

      <aside className={`sidebar-shell fixed inset-y-0 left-0 z-50 flex w-[260px] flex-col border-r transition-transform duration-300 lg:static lg:translate-x-0 ${open ? 'translate-x-0' : '-translate-x-full'}`}>
        <div className="flex items-center justify-between px-5 py-5">
          <Link to="/" className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-white/15 shadow-glow">
              <Wheat className="h-5 w-5 text-white" strokeWidth={2.2} />
            </span>
            <span className="font-display text-base font-bold text-ink">Admin</span>
          </Link>
          <button onClick={() => setOpen(false)} className="rounded-lg p-1.5 text-ink-soft hover:bg-ink/5 lg:hidden">
            <X className="h-4 w-4" />
          </button>
        </div>
        <nav className="flex-1 space-y-1 px-3">
          {nav.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.end}
              onClick={() => setOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors ${
                  isActive ? 'sidebar-nav-link is-active' : 'sidebar-nav-link'
                }`
              }
            >
              <n.icon className="h-4.5 w-4.5" />
              {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="p-4">
          <Link to="/dashboard" className="block rounded-xl border border-white/20 bg-white/10 px-3 py-2.5 text-center text-xs font-semibold text-white/80 hover:bg-white/15 hover:text-white">
            ← Back to Farmer App
          </Link>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="app-topbar sticky top-0 z-30 flex items-center gap-3 border-b px-4 py-3.5 sm:px-6">
          <button
            type="button"
            onClick={() => setOpen(true)}
            aria-label="Toggle admin menu"
            aria-expanded={open}
            className={`hamburger-menu-btn flex h-9 w-9 items-center justify-center rounded-xl lg:hidden ${open ? 'is-active' : ''}`}
          >
            <Menu className="h-5 w-5" />
          </button>
          <p className="font-display text-sm font-bold text-ink sm:text-base">Admin Dashboard</p>
          <span className="ml-auto rounded-full bg-earth/15 px-3 py-1 text-[11px] font-semibold text-agri">Cooperative View</span>
        </header>
        <main className="flex-1 px-4 py-6 sm:px-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

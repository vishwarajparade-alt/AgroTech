import { NavLink } from 'react-router-dom'
import { LayoutGrid, MessageCircle, Bug, LineChart, UserCircle2 } from 'lucide-react'
import { useLanguage } from '../../context/LanguageContext.jsx'

export default function MobileBottomNav() {
  const { lang } = useLanguage()

  const labels = {
    home: lang === 'mr' ? 'मुख्य' : lang === 'hi' ? 'होम' : 'Home',
    ai: lang === 'mr' ? 'एआय' : lang === 'hi' ? 'एआई' : 'AI',
    scan: lang === 'mr' ? 'रोग स्कॅन' : lang === 'hi' ? 'स्कैन' : 'Scan',
    market: lang === 'mr' ? 'बाजार' : lang === 'hi' ? 'मंडी' : 'Market',
    profile: lang === 'mr' ? 'प्रोफाईल' : lang === 'hi' ? 'प्रोफाइल' : 'Profile',
  }

  const items = [
    { to: '/dashboard', icon: LayoutGrid, label: labels.home },
    { to: '/ai-chat', icon: MessageCircle, label: labels.ai },
    { to: '/disease-detection', icon: Bug, label: labels.scan },
    { to: '/market-analysis', icon: LineChart, label: labels.market },
    { to: '/profile', icon: UserCircle2, label: labels.profile },
  ]

  return (
    <nav className="glass-strong fixed inset-x-2 bottom-2 z-40 flex items-center justify-around rounded-2xl px-1 py-2 shadow-pop lg:hidden">
      {items.map(({ to, icon: Icon, label }) => (
        <NavLink
          key={to}
          to={to}
          className={({ isActive }) =>
            `flex flex-col items-center gap-0.5 rounded-xl px-3 py-1.5 text-[10px] font-semibold transition-colors ${
              isActive ? 'text-[var(--app-text)]' : 'text-[var(--app-primary-dark)]'
            }`
          }
        >
          {({ isActive }) => (
            <>
              <span className={`flex h-8 w-8 items-center justify-center rounded-xl ${isActive ? 'bg-[var(--app-bg)]' : ''}`}>
                <Icon className={`h-4 w-4 ${isActive ? 'text-[var(--app-primary)]' : 'text-[var(--app-muted)]'}`} />
              </span>
              {label}
            </>
          )}
        </NavLink>
      ))}
    </nav>
  )
}

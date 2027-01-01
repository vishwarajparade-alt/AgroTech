import { useState } from 'react'
import { Menu, Search, Bell, Languages, ChevronDown, LogOut, Moon, Sun } from 'lucide-react'
import { useLocation, useNavigate } from 'react-router-dom'
import { MODULE_LIST } from '../../data/modules.js'
import { useAuth } from '../../context/AuthContext.jsx'
import { useLanguage } from '../../context/LanguageContext.jsx'
import { t } from '../../data/translations.js'
import { useTheme } from '../../context/ThemeContext.jsx'
import ModeSwitcher from './ModeSwitcher.jsx'

const LANG_OPTIONS = [
  { code: 'en', label: 'English' },
  { code: 'mr', label: 'मराठी' },
  { code: 'hi', label: 'हिंदी' },
]

export default function TopBar({ onMenuClick }) {
  const { pathname } = useLocation()
  const mod = MODULE_LIST.find((m) => m.path === pathname) || MODULE_LIST[0]
  const [langOpen, setLangOpen] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const { user, logout } = useAuth()
  const { lang, setLanguage } = useLanguage()
  const { theme, toggleTheme } = useTheme()
  const navigate = useNavigate()
  const ThemeIcon = theme === 'dark' ? Sun : Moon

  const currentLangLabel = LANG_OPTIONS.find((o) => o.code === lang)?.label || 'English'

  const initials = (user?.name || 'Farmer')
    .split(' ')
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()

  // Translate module title dynamically if translation key exists
  const moduleKeyMap = {
    '/dashboard': 'nav.dashboard',
    '/ai-chat': 'nav.chat',
    '/decision-engine': 'nav.decisionEngine',
    '/crop-recommendation': 'nav.cropRecommendation',
    '/disease-detection': 'nav.diseaseDetection',
    '/weather': 'nav.weather',
    '/crop-intelligence': 'nav.cropIntelligence',
    '/budget': 'nav.budgetOptimizer',
    '/crop-success': 'nav.cropSuccess',
    '/risk-index': 'nav.riskIndex',
    '/seasonal-planner': 'nav.seasonalPlanner',
    '/cultivation-guide': 'nav.cultivationGuide',
    '/harvest-planner': 'nav.harvestPlanner',
    '/market-analysis': 'nav.marketAnalysis',
    '/market-timing': 'nav.marketTiming',
    '/best-buyer': 'nav.bestBuyer',
    '/government-schemes': 'nav.schemes',
    '/history': 'nav.farmHistory',
    '/reports': 'nav.reports',
    '/profile': 'nav.profile',
    '/settings': 'nav.settings',
  }
  const translatedTitle = moduleKeyMap[pathname] ? t(moduleKeyMap[pathname], lang) : mod.label

  return (
    <header className="app-topbar sticky top-0 z-30 flex items-center gap-1.5 border-b px-3 py-2.5 sm:gap-2.5 sm:px-6 sm:py-3">
      <div className="flex shrink-0 items-center gap-2">
        <button
          type="button"
          onClick={onMenuClick}
          aria-label="Open navigation menu"
          className="hamburger-menu-btn flex h-9 w-9 items-center justify-center rounded-xl lg:hidden"
        >
          <Menu className="h-5 w-5" />
        </button>

        <button
          type="button"
          onClick={toggleTheme}
          aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          className="flex h-9 w-9 items-center justify-center rounded-xl border border-border bg-surface text-muted transition-colors hover:bg-tint hover:text-primary"
        >
          <ThemeIcon className="h-4 w-4" />
        </button>
      </div>

      <div className="hidden min-w-0 sm:block">
        <p className="truncate font-display text-sm font-bold text-ink sm:text-base">{translatedTitle}</p>
        <p className="hidden truncate text-xs text-ink-soft sm:block">{mod.description}</p>
      </div>

      <div className="ml-auto flex shrink-0 items-center gap-1.5 sm:gap-3">
        <div className="hidden sm:block">
          <ModeSwitcher />
        </div>
        <div className="sm:hidden">
          <ModeSwitcher compact />
        </div>
        <div className="hidden items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-sm text-ink-soft xl:flex">
          <Search className="h-4 w-4" />
          <input
            placeholder={t('common.search', lang)}
            className="w-48 bg-transparent placeholder:text-muted focus:outline-none lg:w-64"
          />
        </div>

        {/* Global 3-Language Selector */}
        <div className="relative" data-agrotech-no-translate>
          <button
            onClick={() => setLangOpen((o) => !o)}
            className="flex items-center gap-1 rounded-xl border border-agri/30 bg-white px-2 py-1.5 text-[11px] font-bold text-agri shadow-xs transition-all hover:bg-emerald/10 sm:gap-1.5 sm:px-3 sm:py-2 sm:text-xs"
            title="Choose Language (English / मराठी / हिंदी)"
          >
            <Languages className="h-3.5 w-3.5 text-agri sm:h-4 sm:w-4" />
            <span className="hidden sm:inline">{currentLangLabel}</span>
            <span className="uppercase sm:hidden">{lang}</span>
            <ChevronDown className="hidden h-3 w-3 sm:inline" />
          </button>
          {langOpen && (
            <div className="absolute right-0 top-full mt-2 w-36 overflow-hidden rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] shadow-card z-50">
              <div className="border-b border-[var(--app-border)] px-3 py-1.5 text-[10px] font-bold uppercase tracking-wider text-ink-soft">
                भाषा / Language
              </div>
              {LANG_OPTIONS.map((l) => (
                <button
                  key={l.code}
                  onClick={() => {
                    setLanguage(l.code)
                    setLangOpen(false)
                  }}
                  className={`flex items-center justify-between w-full px-3 py-2.5 text-left text-xs font-semibold hover:bg-emerald/10 transition-colors ${
                    lang === l.code ? 'text-agri bg-emerald/5 font-bold' : 'text-ink-soft'
                  }`}
                >
                  <span>{l.label}</span>
                  {lang === l.code && <span className="h-1.5 w-1.5 rounded-full bg-agri" />}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Language & Notifications */}

        <button className="relative hidden rounded-xl border border-border bg-surface p-2.5 text-muted hover:text-primary sm:inline-flex">
          <Bell className="h-4 w-4" />
          <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-agri" />
        </button>

        <div className="relative">
          <button
            onClick={() => setProfileOpen((o) => !o)}
            className="flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-1 sm:py-1.5 sm:pl-1.5 sm:pr-3"
          >
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[var(--app-bg)] text-xs font-bold text-[var(--app-primary)]">
              {initials}
            </span>
            <span className="hidden text-xs font-semibold text-ink sm:inline">{user?.name || 'Farmer'}</span>
          </button>
          {profileOpen && (
            <div className="absolute right-0 top-full mt-2 w-40 overflow-hidden rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] shadow-card z-50">
              <button
                onClick={() => { setProfileOpen(false); navigate('/profile') }}
                className="block w-full px-3 py-2.5 text-left text-xs font-medium text-ink-soft hover:bg-emerald/10"
              >
                {t('common.viewProfile', lang)}
              </button>
              <button
                onClick={() => { logout(); navigate('/') }}
                className="flex w-full items-center gap-1.5 px-3 py-2.5 text-left text-xs font-medium text-danger hover:bg-danger/12"
              >
                <LogOut className="h-3.5 w-3.5" />
                {t('common.logout', lang)}
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  )
}

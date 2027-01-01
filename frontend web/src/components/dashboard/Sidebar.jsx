import { Link, useLocation } from 'react-router-dom'
import { Sprout, X } from 'lucide-react'
import { MODULE_GROUPS, MODULES } from '../../data/modules.js'
import { useLanguage } from '../../context/LanguageContext.jsx'
import { useAppMode } from '../../context/AppModeContext.jsx'
import { t } from '../../data/translations.js'
import ModeSwitcher from './ModeSwitcher.jsx'

// Mapping module group labels to translation keys
const GROUP_KEY_MAP = {
  'Workspace': 'nav.workspace',
  'Farm Intelligence': 'nav.farmIntelligence',
  'Planning & Finance': 'nav.planningFinance',
  'Crop Health': 'nav.cropHealth',
  'Harvest & Market': 'nav.harvestMarket',
  'Support': 'nav.support',
}

// Mapping module IDs to translation keys
const MODULE_KEY_MAP = {
  dashboard: 'nav.dashboard',
  chat: 'nav.chat',
  'decision-engine': 'nav.decisionEngine',
  'crop-recommendation': 'nav.cropRecommendation',
  weather: 'nav.weather',
  'crop-intelligence': 'nav.cropIntelligence',
  'crop-success': 'nav.cropSuccess',
  'risk-index': 'nav.riskIndex',
  'budget-optimizer': 'nav.budgetOptimizer',
  'seasonal-planner': 'nav.seasonalPlanner',
  'cultivation-guide': 'nav.cultivationGuide',
  'disease-detection': 'nav.diseaseDetection',
  'harvest-planner': 'nav.harvestPlanner',
  'market-analysis': 'nav.marketAnalysis',
  'market-timing': 'nav.marketTiming',
  'buyer-recommendation': 'nav.bestBuyer',
  schemes: 'nav.schemes',
  'farm-history': 'nav.farmHistory',
  reports: 'nav.reports',
  profile: 'nav.profile',
  settings: 'nav.settings',
}

const DAILY_USE_GROUPS = [
  {
    label: 'Daily Guide',
    items: ['dashboard', 'chat', 'weather', 'cultivation-guide', 'disease-detection', 'crop-recommendation', 'crop-intelligence', 'market-analysis', 'schemes'],
  },
  {
    label: 'Account & Profile',
    items: ['profile', 'settings'],
  },
]

const MY_FARM_GROUPS = MODULE_GROUPS.map((g) =>
  g.label === 'Workspace' ? { ...g, items: ['dashboard', 'chat', 'profile', 'crop-recommendation', 'decision-engine'] } : g
)

export default function Sidebar({ open, onClose }) {
  const { pathname } = useLocation()
  const { lang } = useLanguage()
  const { isDailyUse } = useAppMode()
  const activeGroups = isDailyUse ? DAILY_USE_GROUPS : MY_FARM_GROUPS

  return (
    <>
      {open && (
        <button
          type="button"
          aria-label="Close sidebar"
          onClick={onClose}
          className="fixed inset-0 z-40 bg-black/20 lg:hidden"
        />
      )}

      <aside
        className={`sidebar-shell fixed inset-y-0 left-0 z-50 flex w-[260px] flex-col border-r transition-transform duration-300 lg:static lg:z-0 lg:translate-x-0 ${
          open ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-center justify-between px-5 py-5">
          <Link to="/" className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-white/15">
              <Sprout className="h-5 w-5 text-white" strokeWidth={2.2} />
            </span>

            <span className="font-display text-base font-bold text-white">
              AgroTech <span className="gradient-text">AI</span>
            </span>
          </Link>

          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-white/70 hover:bg-white/10 lg:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="px-4 pb-4">
          <ModeSwitcher fullWidth />
        </div>

        <nav className="no-scrollbar flex-1 space-y-6 overflow-y-auto px-3 pb-6">
          {activeGroups.map((group) => {
            const groupTitle = GROUP_KEY_MAP[group.label] ? t(GROUP_KEY_MAP[group.label], lang) : group.label
            return (
              <div key={group.label}>
                <p className="sidebar-section-label px-3 pb-2 text-[10px] font-bold uppercase tracking-wider">
                  {groupTitle}
                </p>

                <div className="space-y-1">
                  {group.items.map((id) => {
                    const mod = MODULES[id]
                    if (!mod) return null
                    const active = pathname === mod.path
                    const modLabel = MODULE_KEY_MAP[id] ? t(MODULE_KEY_MAP[id], lang) : mod.label

                    return (
                      <Link
                        key={id}
                        to={mod.path}
                        onClick={onClose}
                        className={`group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors ${
                          active
                            ? 'sidebar-nav-link is-active'
                            : 'sidebar-nav-link'
                        }`}
                      >
                        <mod.icon
                          className={`h-4.5 w-4.5 shrink-0 ${
                            active ? 'text-[var(--app-primary-dark)]' : 'sidebar-nav-icon'
                          }`}
                        />

                        <span className="truncate">{modLabel}</span>
                      </Link>
                    )
                  })}
                </div>
              </div>
            )
          })}
        </nav>

        <div className="sidebar-callout mx-3 mb-5 rounded-2xl p-4">
          <p className="font-display text-sm font-bold">
            {t('nav.decisionEngine', lang)}
          </p>

          <p className="mt-1 text-xs text-white/75">
            {lang === 'mr'
              ? '7 एआय सिग्नल्स एकत्रित करून दिलेला सर्वोत्तम सल्ला.'
              : lang === 'hi'
              ? '7 एआई संकेतों को मिलाकर बनाई गई सर्वश्रेष्ठ सलाह।'
              : 'Fusing 7 AI signals into your next best action.'}
          </p>

          <Link
            to="/decision-engine"
            className="sidebar-cta mt-3 inline-block rounded-lg px-3 py-2 text-xs font-semibold"
          >
            {t('overview.viewEngine', lang)} →
          </Link>
        </div>
      </aside>
    </>
  )
}

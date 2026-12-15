import { motion, useReducedMotion } from 'framer-motion'
import { ArrowUpRight } from 'lucide-react'
import { useLanguage } from '../../context/LanguageContext.jsx'
import { t } from '../../data/translations.js'

const MODULE_KEY_MAP = {
  dashboard: 'nav.dashboard',
  chat: 'nav.chat',
  'decision-engine': 'nav.decisionEngine',
  'crop-recommendation': 'nav.cropRecommendation',
  weather: 'nav.weather',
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

export default function ModuleCard({ module, onClick, delay = 0, as = 'div' }) {
  const Comp = motion[as] || motion.div
  const reduceMotion = useReducedMotion()
  const { lang } = useLanguage()

  const label = MODULE_KEY_MAP[module.id] ? t(MODULE_KEY_MAP[module.id], lang) : module.label

  return (
    <Comp
      initial={reduceMotion ? false : { opacity: 0, y: 18 }}
      whileInView={reduceMotion ? undefined : { opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.16 }}
      transition={{ duration: 0.45, delay, ease: [0.22, 1, 0.36, 1] }}
      whileHover={reduceMotion ? undefined : { y: -4 }}
      onClick={onClick}
      className="glass group relative flex h-full cursor-pointer flex-col overflow-hidden rounded-[18px] border border-[var(--app-border)] p-5 text-left shadow-card transition-colors hover:border-[var(--app-primary-dark)] hover:bg-[var(--app-bg)]"
    >
      <div className="flex items-start justify-between">
        <span className="flex h-11 w-11 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]">
          <module.icon className="h-5 w-5 text-agri" strokeWidth={1.9} />
        </span>
        <ArrowUpRight className="h-4 w-4 text-ink-soft opacity-0 transition-opacity group-hover:opacity-100" />
      </div>
      <h3 className="mt-4 font-display text-sm font-bold leading-snug text-ink">{label}</h3>
      <p className="mt-1.5 flex-1 text-xs leading-relaxed text-ink-soft">{module.description}</p>
    </Comp>
  )
}

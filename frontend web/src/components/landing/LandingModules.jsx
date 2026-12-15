import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import Reveal from '../shared/Reveal.jsx'
import ModuleCard from '../shared/ModuleCard.jsx'
import { MODULES } from '../../data/modules.js'

const featured = [
  'crop-recommendation',
  'disease-detection',
  'weather',
  'market-analysis',
  'budget-optimizer',
  'crop-success',
  'risk-index',
  'seasonal-planner',
  'schemes',
]

export default function LandingModules() {
  const navigate = useNavigate()
  return (
    <section id="modules" className="relative py-24 sm:py-32">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <Reveal className="mx-auto max-w-2xl text-center">
          <span className="inline-flex items-center rounded-full bg-emerald/10 px-4 py-1.5 text-xs font-semibold uppercase tracking-wider text-agri">
            One Workspace, Every Module
          </span>
          <h2 className="mt-4 font-display text-3xl font-bold tracking-tight text-ink sm:text-4xl">
            Everything a modern farm needs, <span className="gradient-text">running on one AI core</span>
          </h2>
          <p className="mt-4 text-base text-ink-soft">
            From soil to sale — 20+ AI modules feed a single Decision Engine so every
            recommendation reflects your whole farm, not just one signal.
          </p>
        </Reveal>

        <div className="mt-14 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-3">
          {featured.map((id, i) => (
            <ModuleCard
              key={id}
              module={MODULES[id]}
              delay={i * 0.05}
              onClick={() => navigate(id === 'crop-recommendation' ? '/crop-recommendation' : `/dashboard/${id}`)}
            />
          ))}
        </div>

        <Reveal className="mt-10 text-center">
          <Link
            to="/dashboard/dashboard"
            className="group inline-flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-6 py-3 text-sm font-semibold text-ink shadow-card transition-colors hover:border-emerald/40 hover:text-agri"
          >
            See all AI modules in the dashboard
            <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
          </Link>
        </Reveal>
      </div>
    </section>
  )
}

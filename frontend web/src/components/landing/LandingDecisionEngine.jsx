import { Link } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import {
  CloudSun, Droplets, Sprout, Wallet, LineChart, Bug,
  BrainCircuit, Gauge, ShieldAlert, CalendarRange, Wheat, Clock3, Sparkles, ArrowRight,
} from 'lucide-react'
import Reveal from '../shared/Reveal.jsx'
import GlassCard from '../shared/GlassCard.jsx'

const inputs = [
  { icon: CloudSun, label: 'Weather' },
  { icon: Droplets, label: 'Soil + Water' },
  { icon: Sprout, label: 'Crop' },
  { icon: Wallet, label: 'Budget' },
  { icon: LineChart, label: 'Market' },
  { icon: Bug, label: 'Disease Risk' },
]

const outputs = [
  { icon: Gauge, label: 'Success Score' },
  { icon: ShieldAlert, label: 'Risk Index' },
  { icon: Wallet, label: 'Budget Plan' },
  { icon: CalendarRange, label: 'Seasonal Plan' },
  { icon: Wheat, label: 'Harvest Plan' },
  { icon: Clock3, label: 'Market Timing' },
  { icon: Sparkles, label: 'Recommendation' },
]

export default function LandingDecisionEngine() {
  const reduceMotion = useReducedMotion()

  return (
    <section id="decision-engine" className="relative py-24 sm:py-32">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <Reveal className="mx-auto max-w-2xl text-center">
          <span className="inline-flex items-center rounded-full bg-emerald/10 px-4 py-1.5 text-xs font-semibold uppercase tracking-wider text-agri">
            The Core Innovation
          </span>
          <h2 className="mt-4 font-display text-3xl font-bold tracking-tight text-ink sm:text-4xl">
            The AgroTech AI <span className="gradient-text">Decision Engine</span>
          </h2>
          <p className="mt-4 text-base text-ink-soft">
            Every module feeds one neural core. Weather, soil, crop, budget, market and
            disease-risk signals are fused into a single, explainable recommendation.
          </p>
        </Reveal>

        <Reveal delay={0.1}>
          <GlassCard className="mt-12 p-6 sm:p-10">
            <div className="flex flex-col items-center gap-8 lg:flex-row lg:justify-between lg:gap-6">
              <div className="grid grid-cols-3 gap-3 sm:grid-cols-6 lg:grid-cols-2">
                {inputs.map((inp) => (
                  <div key={inp.label} className="flex flex-col items-center gap-1.5 text-center">
                    <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-sky to-emerald shadow-sm">
                      <inp.icon className="h-5 w-5 text-white" />
                    </span>
                    <span className="text-[11px] font-medium text-ink-soft">{inp.label}</span>
                  </div>
                ))}
              </div>

              <div className="flex flex-col items-center gap-2">
                <ArrowRight className="hidden h-5 w-5 text-agri/50 lg:block" />
                <motion.span
                  animate={reduceMotion ? undefined : { scale: [1, 1.05, 1] }}
                  transition={{ duration: 3, repeat: Infinity, ease: 'easeInOut' }}
                  className="flex h-24 w-24 items-center justify-center rounded-3xl bg-gradient-to-br from-forest via-emerald to-olive shadow-pop"
                >
                  <BrainCircuit className="h-11 w-11 text-white" />
                </motion.span>
                <span className="max-w-[9rem] text-center font-display text-xs font-bold text-ink">
                  AgroTech AI Decision Engine
                </span>
                <ArrowRight className="hidden h-5 w-5 text-agri/50 lg:block" />
              </div>

              <div className="grid grid-cols-3 gap-3 sm:grid-cols-7 lg:grid-cols-2">
                {outputs.map((out) => (
                  <div key={out.label} className="flex flex-col items-center gap-1.5 text-center">
                    <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-wheat to-earth shadow-sm">
                      <out.icon className="h-5 w-5 text-white" />
                    </span>
                    <span className="text-[11px] font-medium text-ink-soft">{out.label}</span>
                  </div>
                ))}
              </div>
            </div>

            <div className="mt-8 text-center">
              <Link
                to="/decision-engine"
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-6 py-3 text-sm font-semibold text-white shadow-glow transition-colors btn-primary"
              >
                Explore the Decision Engine
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </GlassCard>
        </Reveal>
      </div>
    </section>
  )
}

import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import {
  Database,
  CloudSun,
  Droplets,
  Sprout,
  Wallet,
  LineChart,
  Bug,
  Gauge,
  ShieldAlert,
  Wallet as WalletIcon,
  CalendarRange,
  Wheat,
  Clock3,
  Sparkles,
  ArrowRight,
  Layers,
} from 'lucide-react'

import SectionHeader from '../shared/SectionHeader.jsx'
import GlassCard from '../shared/GlassCard.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { getCropRecommendationHistory, getFarmDashboardSummary } from '../../services/farmerService.js'

const inputs = [
  { icon: Database, label: 'Farm Data' },
  { icon: CloudSun, label: 'Weather + Climate' },
  { icon: Droplets, label: 'Soil + Water' },
  { icon: Sprout, label: 'Crop' },
  { icon: WalletIcon, label: 'Budget' },
  { icon: LineChart, label: 'Market' },
  { icon: Bug, label: 'Disease Risk' },
]

const outputs = [
  { icon: Gauge, label: 'Crop Success Score' },
  { icon: ShieldAlert, label: 'Risk Index' },
  { icon: Wallet, label: 'Budget Plan' },
  { icon: CalendarRange, label: 'Seasonal Plan' },
  { icon: Wheat, label: 'Harvest Plan' },
  { icon: Clock3, label: 'Market Timing' },
  { icon: Sparkles, label: 'Personalized Recommendation' },
]

const W = 1000
const H = 720

const inX = 150
const centerX = 500
const outX = 850

const inYs = inputs.map((_, i) => 45 + i * 90)
const outYs = outputs.map((_, i) => 45 + i * 105)

const centerY = H / 2

function Node({
  x,
  y,
  icon: Icon,
  label,
  tone = 'from-emerald to-forest',
  big = false,
}) {
  return (
    <div
      className="absolute flex -translate-x-1/2 -translate-y-1/2 flex-col items-center gap-1.5"
      style={{
        left: `${(x / W) * 100}%`,
        top: `${(y / H) * 100}%`,
        width: big ? 180 : 140,
      }}
    >
      <motion.span
        initial={{ scale: 0.8, opacity: 0 }}
        whileInView={{ scale: 1, opacity: 1 }}
        viewport={{ once: true }}
        transition={{ duration: 0.5 }}
        className={`flex items-center justify-center rounded-2xl bg-gradient-to-br ${tone} shadow-glow ${
          big ? 'h-20 w-20' : 'h-12 w-12'
        }`}
      >
        <Icon
          className={
            big
              ? 'h-9 w-9 text-white'
              : 'h-5 w-5 text-white'
          }
        />
      </motion.span>

      <span
        className={`text-center text-[11px] font-semibold leading-tight text-ink ${
          big ? 'font-display text-sm' : ''
        }`}
      >
        {label}
      </span>
    </div>
  )
}

function Lines({ from, to, color }) {
  return (
    <>
      {from.map((f, i) => {
        const midX = (f.x + to.x) / 2

        return (
          <path
            key={i}
            d={`M ${f.x} ${f.y} Q ${midX} ${f.y} ${to.x} ${to.y}`}
            fill="none"
            stroke={color}
            strokeWidth={2}
            className="animate-dash"
            opacity={0.5}
          />
        )
      })}
    </>
  )
}

export default function DecisionEngine() {
  const navigate = useNavigate()
  const { user } = useAuth()
  const [farmSummary, setFarmSummary] = useState(null)
  const [latestPlan, setLatestPlan] = useState(null)

  useEffect(() => {
    let active = true
    const hasToken = Boolean(typeof window !== 'undefined' && localStorage.getItem('agrotech_token'))
    if (!user && !hasToken) return undefined
    Promise.all([
      getFarmDashboardSummary().catch(() => null),
      getCropRecommendationHistory().catch(() => []),
    ]).then(([summary, history]) => {
      if (!active) return
      if (summary) setFarmSummary(summary)
      if (Array.isArray(history) && history.length) setLatestPlan(history[0])
    })
    return () => { active = false }
  }, [user])

  return (
    <>
      <SectionHeader
        eyebrow="The Core Innovation"
        title="Unified Farm Intelligence"
        description="Every module feeds one neural core. Weather, soil, crop, budget, market and disease-risk signals are fused into a single, explainable recommendation for your farm."
      />

      {/* Desktop / tablet diagram */}
      <GlassCard className="relative hidden overflow-hidden p-6 lg:block">
        <div
          className="relative mx-auto w-full"
          style={{
            maxWidth: 1000,
            aspectRatio: `${W} / ${H}`,
          }}
        >
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="absolute inset-0 h-full w-full"
          >
            {/* Input connections */}
            <Lines
              from={inYs.map((y) => ({
                x: inX + 60,
                y,
              }))}
              to={{
                x: centerX - 90,
                y: centerY,
              }}
              color="var(--app-primary-dark)"
            />

            {/* Output connections */}
            {outYs.map((y, i) => (
              <path
                key={i}
                d={`M ${centerX + 90} ${centerY} Q ${
                  (centerX + outX) / 2
                } ${centerY} ${outX - 60} ${y}`}
                fill="none"
                stroke="var(--app-primary-dark)"
                strokeWidth={2}
                className="animate-dash"
                opacity={0.5}
              />
            ))}
          </svg>

          {/* Input nodes */}
          {inputs.map((inp, i) => (
            <Node
              key={inp.label}
              x={inX}
              y={inYs[i]}
              icon={inp.icon}
              label={inp.label}
              tone={
                i === 0
                  ? 'from-earth to-olive'
                  : 'from-sky to-emerald'
              }
            />
          ))}

          {/* Farm Intelligence Core */}
          <Node
            x={centerX}
            y={centerY}
            icon={Sprout}
            label="Farm Intelligence Core"
            tone="from-forest via-emerald to-olive"
            big
          />

          {/* Output nodes */}
          {outputs.map((out, i) => (
            <Node
              key={out.label}
              x={outX}
              y={outYs[i]}
              icon={out.icon}
              label={out.label}
              tone="from-wheat to-earth"
            />
          ))}
        </div>
      </GlassCard>

      {/* Mobile flow */}
      <div className="space-y-6 lg:hidden">
        <GlassCard className="p-5">
          <p className="mb-3 text-xs font-bold uppercase tracking-wide text-ink-soft">
            Signals In
          </p>

          <div className="grid grid-cols-2 gap-3">
            {inputs.map((inp) => {
              const Icon = inp.icon

              return (
                <div
                  key={inp.label}
                  className="flex items-center gap-2 rounded-xl bg-[var(--app-surface)] px-3 py-2.5"
                >
                  <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-sky to-emerald">
                    <Icon className="h-4 w-4 text-white" />
                  </span>

                  <span className="text-xs font-medium text-ink">
                    {inp.label}
                  </span>
                </div>
              )
            })}
          </div>
        </GlassCard>

        {/* Center AgroTech AI icon */}
        <div className="flex justify-center">
          <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-forest via-emerald to-olive shadow-glow animate-glow-pulse">
            <Sprout className="h-8 w-8 text-white" />
          </div>
        </div>

        <p className="text-center font-display text-sm font-bold text-ink">
          Farm Intelligence Core
        </p>

        <GlassCard className="p-5">
          <p className="mb-3 text-xs font-bold uppercase tracking-wide text-ink-soft">
            Recommendations Out
          </p>

          <div className="grid grid-cols-2 gap-3">
            {outputs.map((out) => {
              const Icon = out.icon

              return (
                <div
                  key={out.label}
                  className="flex items-center gap-2 rounded-xl bg-[var(--app-surface)] px-3 py-2.5"
                >
                  <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-wheat to-earth">
                    <Icon className="h-4 w-4 text-white" />
                  </span>

                  <span className="text-xs font-medium text-ink">
                    {out.label}
                  </span>
                </div>
              )
            })}
          </div>
        </GlassCard>
      </div>

      {/* Connected Farm Signals & Decision Actions */}
      <GlassCard className="mt-6 p-6">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--app-border)] pb-4">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald/10 text-agri">
              <Layers className="h-5 w-5" />
            </span>
            <div>
              <p className="text-xs font-bold uppercase tracking-wide text-agri">Connected Farm State</p>
              <h3 className="font-display text-base font-bold text-ink">
                {farmSummary
                  ? `${farmSummary.farmerName || 'Farmer'}'s Active Decision Signals`
                  : 'Sign in or launch Smart Crop Recommendation'}
              </h3>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => navigate('/crop-recommendation')}
              className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white shadow-glow"
            >
              Run Smart Crop Recommendation <ArrowRight className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => navigate('/crop-intelligence?tab=compare')}
              className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-4 py-2 text-xs font-semibold text-ink hover:border-emerald/40 hover:text-agri"
            >
              Compare Crops
            </button>
          </div>
        </div>

        {farmSummary ? (
          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3.5">
              <p className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">Available Land</p>
              <p className="mt-1 font-display text-sm font-bold text-ink">
                {farmSummary.remainingAcres != null ? `${farmSummary.remainingAcres} ac free` : 'Set acreage'}
              </p>
              <p className="mt-0.5 text-ink-soft">
                Total: {farmSummary.totalAcres ?? '—'} ac · Plots: {farmSummary.plotCount ?? 0}
              </p>
            </div>
            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3.5">
              <p className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">Soil &amp; Water</p>
              <p className="mt-1 font-display text-sm font-bold text-ink">
                {farmSummary.soilAndWater?.soilType || 'Soil unset'}
              </p>
              <p className="mt-0.5 text-ink-soft">
                {farmSummary.soilAndWater?.irrigationFacilities || farmSummary.soilAndWater?.waterAvailability || 'Water unset'}
              </p>
            </div>
            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3.5">
              <p className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">Location &amp; Season</p>
              <p className="mt-1 font-display text-sm font-bold text-ink">
                {farmSummary.location?.district || 'District unset'}, {farmSummary.location?.state || ''}
              </p>
              <p className="mt-0.5 text-ink-soft">{farmSummary.season || 'Season unset'}</p>
            </div>
            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3.5">
              <p className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">Latest Confirmed Plan</p>
              <p className="mt-1 font-display text-sm font-bold text-ink truncate">
                {latestPlan?.final_plan?.map((i) => i.crop_name).join(', ') || 'No saved plan yet'}
              </p>
              <p className="mt-0.5 text-ink-soft">
                {latestPlan ? `${latestPlan.financial_summary?.allocated_acres ?? '—'} acres planned` : 'Create one in Crop Recommendation'}
              </p>
            </div>
          </div>
        ) : (
          <p className="mt-4 text-xs text-ink-soft">
            Once signed in, your saved plots, remaining acreage, soil, irrigation facilities, and confirmed crop plans feed directly into the recommendation engine.
          </p>
        )}
      </GlassCard>
    </>
  )
}
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid,
} from 'recharts'
import {
  AlertTriangle,
  ArrowRight,
  Check,
  ChevronDown,
  Info,
  RefreshCw,
  Search,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useAppMode } from '../../context/AppModeContext.jsx'
import { getCropNames } from '../../services/knowledgeService.js'
import { getDetailedMarketTiming } from '../../services/marketService.js'
import { API_BASE_URL } from '../../services/api.js'

function resolveImg(src) {
  if (!src) return null
  if (src.startsWith('/static/')) return `${API_BASE_URL}${src}?v=20261012`
  if (src.startsWith('http')) return src
  return src
}

const fmtINR = (n) => (n == null || !Number.isFinite(Number(n)) ? '—' : `₹${Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`)

const EVIDENCE_BADGE = {
  strong_historical_evidence: 'bg-emerald/15 text-agri border-emerald/30',
  limited_historical_evidence: 'bg-sky-50 text-sky-800 border-sky-200',
  stale_market_data: 'bg-amber-50 text-amber-800 border-amber-200',
  insufficient_evidence: 'bg-rose-50 text-rose-800 border-rose-200',
}

function CropSwitcher({ crops, activeCropId, onSelect, isOpen, onClose }) {
  const [search, setSearch] = useState('')
  const filtered = useMemo(
    () =>
      crops.filter(
        (c) =>
          String(c?.name || '').toLowerCase().includes(search.toLowerCase()) ||
          String(c?.id || '').toLowerCase().includes(search.toLowerCase()) ||
          String(c?.local_names || '').toLowerCase().includes(search.toLowerCase())
      ),
    [crops, search]
  )
  const categories = useMemo(() => {
    const map = {}
    filtered.forEach((c) => {
      const cat = c.category || 'Other'
      if (!map[cat]) map[cat] = []
      map[cat].push(c)
    })
    return Object.entries(map).sort(([a], [b]) => a.localeCompare(b))
  }, [filtered])

  if (!isOpen) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm" onClick={onClose}>
      <div className="mx-4 w-full max-w-lg rounded-2xl bg-white shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="border-b border-[var(--app-border)] p-4">
          <p className="text-sm font-bold text-ink">Select Crop for Market Timing</p>
          <div className="mt-3 flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] px-3 py-2">
            <Search className="h-4 w-4 text-ink-soft" />
            <input
              autoFocus
              className="flex-1 bg-transparent text-sm text-ink placeholder:text-ink-soft/60 focus:outline-none"
              placeholder="Search crops…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
        </div>
        <div className="max-h-[360px] overflow-y-auto p-4">
          {categories.map(([cat, items]) => (
            <div key={cat} className="mb-4">
              <p className="mb-2 text-[10px] font-bold uppercase tracking-widest text-ink-soft">{cat}</p>
              <div className="grid grid-cols-2 gap-2">
                {items.map((c) => {
                  const active = c.id === activeCropId
                  return (
                    <button
                      key={c.id}
                      onClick={() => { onSelect(c); onClose() }}
                      className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-left text-xs transition-all ${
                        active ? 'border-agri bg-emerald/8 font-bold text-agri' : 'border-[var(--app-border)] hover:border-agri/40 hover:bg-[var(--app-bg)]'
                      }`}
                    >
                      {c.image && (
                        <img
                          src={resolveImg(c.image)}
                          className="h-7 w-7 rounded-lg object-cover"
                          alt=""
                          onError={(e) => { e.target.style.display = 'none' }}
                        />
                      )}
                      <span className="truncate">{c.name}</span>
                      {active && <Check className="ml-auto h-3.5 w-3.5 text-agri" />}
                    </button>
                  )
                })}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

export default function MarketTimingPage() {
  const { user } = useAuth()
  const { appMode, isDailyUse } = useAppMode()
  const navigate = useNavigate()

  const [allCrops, setAllCrops] = useState([])
  const [selectedCrop, setSelectedCrop] = useState(null)
  const [decisionData, setDecisionData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState('')
  const [switcherOpen, setSwitcherOpen] = useState(false)

  useEffect(() => {
    getCropNames()
      .then((items) => {
        setAllCrops(items)
        const cropName = !isDailyUse ? user?.currentCrop : null
        let match = null
        if (cropName) {
          const norm = cropName.toLowerCase().replace(/[^a-z]/g, '')
          match = items.find((c) => String(c?.name || '').toLowerCase().replace(/[^a-z]/g, '') === norm)
        }
        setSelectedCrop(match || items.find((c) => c.id === 'soybean') || items[0] || { id: 'soybean', name: 'Soybean' })
      })
      .catch(() => {
        setErrorMsg('Could not load full crop catalog from server.')
        setSelectedCrop((prev) => prev || { id: 'soybean', name: 'Soybean' })
      })
  }, [user?.currentCrop, isDailyUse])

  const loadDecision = useCallback(async () => {
    if (!selectedCrop) return
    setLoading(true)
    setErrorMsg('')
    try {
      const res = await getDetailedMarketTiming(selectedCrop.name, {
        state: !isDailyUse ? user?.state : null,
        district: !isDailyUse ? user?.district : null,
        mode: appMode,
      })
      setDecisionData(res)
    } catch (err) {
      setErrorMsg(err?.response?.data?.detail || err?.message || 'Could not load genuine market timing analysis.')
      setDecisionData(null)
    } finally {
      setLoading(false)
    }
  }, [selectedCrop, user?.state, user?.district, appMode, isDailyUse])

  useEffect(() => {
    loadDecision()
  }, [loadDecision])

  if (!selectedCrop) return <PageLoader label="Loading agricultural crop catalog…" />

  const rec = decisionData?.recommendation
  const evQual = decisionData?.evidence_quality
  const evUsed = decisionData?.evidence_used
  const trend = decisionData?.trend
  const harv = decisionData?.harvest_context
  const fin = decisionData?.financial_context

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <SectionHeader
          eyebrow="Session 11 · Evidence-Based Selling Timing"
          title="Market Timing & Selling Decision Reference"
          description="Transparent selling guidance based strictly on verified AGMARKNET historical quotes, data freshness, harvest readiness, and actual recorded finances."
        />
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={loadDecision}
            className="flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] bg-white px-3 py-2 text-xs font-semibold text-ink-soft hover:border-agri hover:text-agri"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>
          <button
            type="button"
            onClick={() => setSwitcherOpen(true)}
            className="flex items-center gap-2 rounded-xl border border-agri/30 bg-emerald/10 px-3.5 py-2 text-xs font-bold text-agri"
          >
            {selectedCrop.name} <ChevronDown className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => navigate('/market-analysis')}
            className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-forest to-emerald px-3.5 py-2 text-xs font-semibold text-white"
          >
            Full Market Workbench <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {loading && !decisionData ? (
        <PageLoader label={`Evaluating verified AGMARKNET records for ${selectedCrop.name}…`} />
      ) : decisionData && (
        <>
          <GlassCard className="border border-emerald/25 p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-full bg-forest px-2.5 py-0.5 text-[11px] font-bold uppercase text-white">
                    {rec?.label || 'Monitor'}
                  </span>
                  {evQual && (
                    <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${EVIDENCE_BADGE[evQual.code] || ''}`}>
                      Evidence: {evQual.label}
                    </span>
                  )}
                </div>
                <p className="mt-2.5 text-sm leading-relaxed text-ink">{rec?.why_recommended}</p>
              </div>
              <div className="rounded-xl bg-[var(--app-bg)] p-3 text-xs">
                <p className="text-[10px] font-bold uppercase text-ink-soft">Observations &amp; Dates</p>
                <p className="mt-0.5 font-bold text-ink">
                  {evUsed?.observation_count ?? 0} quote(s) · {evUsed?.coverage_period?.distinct_dates ?? 0} day(s)
                </p>
                <p className="text-[11px] text-ink-soft">
                  {evUsed?.coverage_period
                    ? `${evUsed.coverage_period.start_date} to ${evUsed.coverage_period.end_date}`
                    : 'No valid date range'}
                </p>
              </div>
            </div>

            <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-xs text-amber-950">
              <p className="font-bold flex items-center gap-1.5">
                <Info className="h-4 w-4 shrink-0 text-amber-700" />
                {rec?.no_guaranteed_outcome_notice}
              </p>
              <ul className="mt-1.5 list-disc pl-5 space-y-0.5 text-[11px]">
                {(rec?.important_risks || []).map((rk, i) => <li key={i}>{rk}</li>)}
              </ul>
            </div>
          </GlassCard>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <GlassCard className="p-4 text-xs">
              <p className="font-bold uppercase text-ink-soft">Observed Trend</p>
              <p className="mt-1 font-display text-lg font-bold text-agri">
                {trend?.price_movement_pct != null ? `${trend.price_movement_pct > 0 ? '+' : ''}${trend.price_movement_pct}%` : 'Insufficient dates'}
              </p>
              <p className="text-[11px] text-ink-soft">Volatility: {trend?.volatility_label || 'insufficient_data'}{trend?.volatility_pct != null ? ` (${trend.volatility_pct}%)` : ''}</p>
            </GlassCard>

            <GlassCard className="p-4 text-xs">
              <p className="font-bold uppercase text-ink-soft">Observed Range</p>
              <p className="mt-1 font-display text-lg font-bold text-ink">
                {trend?.historical_low != null ? `${fmtINR(trend.historical_low)} – ${fmtINR(trend.historical_high)}` : 'Unavailable'}
              </p>
              <p className="text-[11px] text-ink-soft">Latest avg modal: {fmtINR(trend?.latest_avg_modal)}/qtl</p>
            </GlassCard>

            <GlassCard className="p-4 text-xs">
              <p className="font-bold uppercase text-ink-soft">Unsold Harvest Stock</p>
              <p className="mt-1 font-display text-lg font-bold text-ink">
                {harv?.mode === 'my_farm' && harv?.allocation_matched ? `${harv.unsold_harvested_quintals} q` : 'Private / Unlinked'}
              </p>
              <p className="text-[11px] text-ink-soft">
                {harv?.mode === 'my_farm' ? (harv?.readiness_label || 'No farm allocation matched') : 'Hidden in Daily Use'}
              </p>
            </GlassCard>

            <GlassCard className="p-4 text-xs">
              <p className="font-bold uppercase text-ink-soft">Realized Sales vs Potential</p>
              <p className="mt-1 font-display text-lg font-bold text-emerald-700">
                {fin?.actual_realized_sales_revenue_inr != null ? fmtINR(fin.actual_realized_sales_revenue_inr) : 'No Sales Yet'}
              </p>
              <p className="text-[11px] text-ink-soft">
                Potential unsold ref.: {fin?.estimated_potential_unsold_value_inr != null ? fmtINR(fin.estimated_potential_unsold_value_inr) : '—'}
              </p>
            </GlassCard>
          </div>

          <GlassCard className="p-5">
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-2 font-display text-sm font-bold text-ink">
                <TrendingUp className="h-4 w-4 text-agri" /> Observed Historical AGMARKNET Series
              </h3>
              <span className="text-[11px] text-ink-soft">{evUsed?.source_name}</span>
            </div>
            {!trend?.history_available || !(trend?.series?.length) ? (
              <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-6 text-center text-xs text-ink-soft">
                No verified dated series returned for {selectedCrop.name}. AgroTech AI never renders synthetic trend charts.
              </div>
            ) : (
              <div className="mt-4 h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={trend.series} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                    <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip formatter={(val) => `${fmtINR(val)}/qtl`} />
                    <Area
                      type="monotone"
                      dataKey="avg_modal_price_quintal"
                      name="Observed Modal (₹/qtl)"
                      stroke="#10b981"
                      fill="#10b981"
                      fillOpacity={0.18}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
            <p className="mt-3 flex items-center gap-1.5 text-[11px] text-ink-soft">
              <ShieldCheck className="h-3.5 w-3.5 text-agri" /> {trend?.correlation_disclaimer}
            </p>
          </GlassCard>
        </>
      )}

      <CropSwitcher
        crops={allCrops}
        activeCropId={selectedCrop.id}
        onSelect={(crop) => setSelectedCrop(crop)}
        isOpen={switcherOpen}
        onClose={() => setSwitcherOpen(false)}
      />
    </div>
  )
}

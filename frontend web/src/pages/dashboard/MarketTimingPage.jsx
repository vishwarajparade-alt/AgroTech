import { useEffect, useMemo, useState } from 'react'
import {
  AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid,
  LineChart, Line, BarChart, Bar, ReferenceLine, Legend, Cell
} from 'recharts'
import {
  Clock3, TrendingUp, TrendingDown, AlertTriangle, Sparkles, CheckCircle2,
  Calendar, DollarSign, Scale, ArrowRight, ShieldCheck, Warehouse,
  Info, RefreshCw, ChevronDown, Check, Search, Percent, BarChart3,
  Sliders, Calculator, HelpCircle, FileText, ArrowUpRight, ArrowDownRight
} from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import StatsCard from '../../components/shared/StatsCard.jsx'
import ProgressRing from '../../components/shared/ProgressRing.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useLanguage } from '../../context/LanguageContext.jsx'
import { t } from '../../data/translations.js'
import { getCropNames } from '../../services/knowledgeService.js'
import { getDetailedMarketTiming } from '../../services/marketService.js'
import { API_BASE_URL } from '../../services/api.js'

function resolveImg(src) {
  if (!src) return null
  if (src.startsWith('/static/')) return `${API_BASE_URL}${src}?v=20261012`
  if (src.startsWith('http')) return src
  return src
}

const fmt = (n) => Number(n).toLocaleString('en-IN')
const fmtINR = (n) => `₹${fmt(n)}`
const fmtQtlPrice = (n) => `${fmtINR(n)}/qtl · ₹${(Number(n || 0) / 100).toFixed(2)}/kg`

/* ── Crop Switcher Modal ── */
function CropSwitcher({ crops, activeCropId, onSelect, isOpen, onClose }) {
  const [search, setSearch] = useState('')
  const filtered = useMemo(
    () =>
      crops.filter(
        (c) =>
          c.name.toLowerCase().includes(search.toLowerCase()) ||
          c.id.toLowerCase().includes(search.toLowerCase()) ||
          (c.local_names || '').toLowerCase().includes(search.toLowerCase())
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
          <p className="text-sm font-bold text-ink">Select Crop for Timing Analytics</p>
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
          {categories.length === 0 && <p className="py-8 text-center text-sm text-ink-soft">No crops found</p>}
        </div>
      </div>
    </div>
  )
}

export default function MarketTimingPage() {
  const { user } = useAuth()
  const { lang } = useLanguage()
  const [allCrops, setAllCrops] = useState([])
  const [selectedCrop, setSelectedCrop] = useState(null)
  const [timingData, setTimingData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [switcherOpen, setSwitcherOpen] = useState(false)
  const [quantity, setQuantity] = useState(50) // Default 50 quintals
  const [activeTab, setActiveTab] = useState('decision') // 'decision' | 'timeline' | 'storage' | 'indicators'

  // Load crop catalog and set default from user profile
  useEffect(() => {
    getCropNames()
      .then((items) => {
        setAllCrops(items)
        const cropId = user?.currentCropId
        const cropName = user?.currentCrop
        let match = null
        if (cropId) match = items.find((c) => c.id === cropId)
        if (!match && cropName) {
          const norm = cropName.toLowerCase().replace(/[^a-z]/g, '')
          match = items.find(
            (c) =>
              c.name.toLowerCase().replace(/[^a-z]/g, '') === norm ||
              c.id.toLowerCase().replace(/[^a-z]/g, '') === norm
          )
        }
        if (!match) match = items.find((c) => c.id === 'soybean') || items[0]
        setSelectedCrop(match)
      })
      .catch(console.error)
  }, [user?.currentCropId, user?.currentCrop])

  // Fetch timing calculations when crop or quantity changes
  useEffect(() => {
    if (!selectedCrop) return
    setLoading(true)
    getDetailedMarketTiming(selectedCrop.id, quantity)
      .then(setTimingData)
      .catch(console.error)
      .finally(() => setLoading(false))
  }, [selectedCrop?.id, quantity])

  const handleRefresh = () => {
    if (!selectedCrop) return
    setLoading(true)
    getDetailedMarketTiming(selectedCrop.id, quantity)
      .then(setTimingData)
      .catch(console.error)
      .finally(() => setLoading(false))
  }

  if (!selectedCrop) return <PageLoader label={lang === 'mr' ? 'पिकांची माहिती लोड होत आहे…' : lang === 'hi' ? 'फसल सूची लोड हो रही है…' : 'Loading agricultural catalog…'} />
  if (loading && !timingData) return <PageLoader label={lang === 'mr' ? `${selectedCrop.name} साठी योग्य विक्री वेळ काढत आहे…` : lang === 'hi' ? `${selectedCrop.name} के लिए सही बिक्री समय की गणना जारी है…` : `Calculating AI Market Timing for ${selectedCrop.name}…`} />

  const d = timingData
  if (!d) return null

  // Action badge visuals
  const isHold = d.actionSignal === 'HOLD'
  const isStagger = d.actionSignal === 'STAGGER'
  const isImmediate = d.actionSignal === 'SELL_IMMEDIATE' || d.actionSignal === 'SELL_NOW'

  const actionBorder = isHold ? 'border-emerald-200' : isStagger ? 'border-amber-200' : 'border-rose-200'
  const actionBg = isHold ? 'bg-emerald-50/70' : isStagger ? 'bg-amber-50/70' : 'bg-rose-50/70'
  const actionTextColor = isHold ? 'text-emerald-800' : isStagger ? 'text-amber-800' : 'text-rose-800'
  const actionBadgeColor = isHold ? 'bg-emerald-600 text-white' : isStagger ? 'bg-amber-600 text-white' : 'bg-rose-600 text-white'

  const localizedPageDesc = lang === 'mr'
    ? 'साठवणूक खर्च, मालाची घट व आवक विचारात घेऊन काढलेली सर्वोत्तम विक्री वेळ.'
    : lang === 'hi'
    ? 'भंडारण खर्च, वजन में कमी और आवक के दबाव को ध्यान में रखकर तैयार की गई सर्वश्रेष्ठ बिक्री समय योजना।'
    : 'Quantile time-series price models factored against on-farm storage costs, moisture loss & arrival gluts.'

  return (
    <div className="space-y-6 pb-12">
      {/* ── Page Header ── */}
      <SectionHeader
        eyebrow={t('timing.eyebrow', lang)}
        title={t('timing.title', lang)}
        description={localizedPageDesc}
        action={
          <div className="flex items-center gap-2">
            <button
              onClick={handleRefresh}
              className="flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] bg-white px-3 py-2 text-xs font-semibold text-ink-soft transition hover:border-agri hover:text-agri shadow-xs"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              {t('common.refresh', lang)}
            </button>
            <button
              onClick={() => setSwitcherOpen(true)}
              className="flex items-center gap-2 rounded-xl border border-agri/30 bg-emerald/10 px-3.5 py-2 text-xs font-bold text-agri transition hover:bg-emerald/20 shadow-xs"
            >
              {selectedCrop.image && (
                <img
                  src={resolveImg(selectedCrop.image)}
                  className="h-5 w-5 rounded-md object-cover"
                  alt=""
                  onError={(e) => { e.target.style.display = 'none' }}
                />
              )}
              {selectedCrop.name}
              <ChevronDown className="h-3.5 w-3.5" />
            </button>
          </div>
        }
      />

      {/* ── Top Decision Banner (Core AI Directive) ── */}
      <div className={`rounded-2xl border ${actionBorder} ${actionBg} p-5 shadow-xs transition-all`}>
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2.5">
              <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-extrabold uppercase tracking-wide ${actionBadgeColor}`}>
                {d.actionSignal.replace('_', ' ')}
              </span>
              <h2 className={`font-display text-lg font-bold sm:text-xl ${actionTextColor}`}>
                {d.actionTitle}
              </h2>
            </div>
            <p className="max-w-2xl text-xs sm:text-sm text-ink/80 leading-relaxed">
              {d.summaryText}
            </p>
          </div>

          {/* Model Accuracy & Confidence Ring */}
          <div className="flex items-center gap-6 self-start md:self-center border-t md:border-t-0 md:border-l border-ink/10 pt-3 md:pt-0 md:pl-6">
            <div className="text-right hidden sm:block">
              <p className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">{t('timing.modelAccuracy', lang)}</p>
              <p className="text-sm font-extrabold text-agri flex items-center justify-end gap-1">
                <ShieldCheck className="h-4 w-4 text-agri" />
                {d.modelAccuracy}%
              </p>
              <p className="text-[9px] text-ink-soft">{t('timing.backtested', lang)}</p>
            </div>
            <ProgressRing
              value={d.timingConfidence}
              size={76}
              stroke={7}
              label="CONF"
              sublabel={lang === 'mr' ? 'विश्वासार्हता' : lang === 'hi' ? 'विश्वास' : 'Confidence'}
              tone={isHold ? 'var(--app-primary)' : isStagger ? 'var(--app-warning)' : 'var(--app-danger)'}
            />
          </div>
        </div>
      </div>


      {/* ── High-Level KPI Summary Cards ── */}
      <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        <GlassCard className="p-4">
          <div className="flex items-center justify-between">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]">
              <Clock3 className="h-5 w-5 text-agri" />
            </span>
            <span className="rounded-md bg-emerald/10 px-2 py-0.5 text-[10px] font-bold text-agri">
              Peak Day
            </span>
          </div>
          <p className="mt-3 font-display text-xl sm:text-2xl font-extrabold text-ink">
            {d.optimalPoint.label}
          </p>
          <p className="text-xs text-ink-soft mt-0.5">Optimal Selling Window</p>
        </GlassCard>

        <GlassCard className="p-4">
          <div className="flex items-center justify-between">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]">
              <TrendingUp className="h-5 w-5 text-blue-600" />
            </span>
            <span className="text-xs font-bold text-blue-600">
              {fmtQtlPrice(d.currentPrice)}
            </span>
          </div>
          <p className="mt-3 font-display text-xl sm:text-2xl font-extrabold text-agri">
            {fmtQtlPrice(d.optimalPoint.p50)}
          </p>
          <p className="text-xs text-ink-soft mt-0.5">
            Forecast Price ({d.optimalPoint.p50 >= d.currentPrice ? '+' : ''}{fmtQtlPrice(d.optimalPoint.p50 - d.currentPrice)})
          </p>
        </GlassCard>

        <GlassCard className="p-4">
          <div className="flex items-center justify-between">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]">
              <Scale className="h-5 w-5 text-purple-600" />
            </span>
            <span className="text-[10px] font-bold text-purple-700 bg-purple-50 px-2 py-0.5 rounded">
              Net of Storage
            </span>
          </div>
          <p className="mt-3 font-display text-xl sm:text-2xl font-extrabold text-ink">
            {fmtQtlPrice(d.optimalPoint.effectiveNetPrice)}
          </p>
          <p className="text-xs text-ink-soft mt-0.5">
            Net Realisation · {fmtQtlPrice(d.optimalPoint.effectiveNetPrice)}
          </p>
        </GlassCard>

        <GlassCard className="p-4">
          <div className="flex items-center justify-between">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]">
              <DollarSign className="h-5 w-5 text-emerald-600" />
            </span>
            <span className={`text-xs font-bold ${d.netProfitDiff >= 0 ? 'text-agri' : 'text-rose-600'}`}>
              {d.netProfitDiff >= 0 ? '+' : ''}{fmtINR(d.netProfitDiff)}
            </span>
          </div>
          <p className="mt-3 font-display text-xl sm:text-2xl font-extrabold text-ink">
            {fmtINR(d.optimalRevenue)}
          </p>
          <p className="text-xs text-ink-soft mt-0.5">
            Total Revenue ({quantity} qtl)
          </p>
        </GlassCard>
      </div>

      {/* ── Interactive Stock Quantity Slider & Controls ── */}
      <GlassCard className="p-4 sm:p-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <Calculator className="h-4 w-4 text-agri" />
              <h3 className="text-sm font-bold text-ink">Customise Your Crop Volume</h3>
            </div>
            <p className="text-xs text-ink-soft mt-0.5">
              Adjust harvest stock to preview exact net cashflow comparison between selling today vs waiting.
            </p>
          </div>

          <div className="flex items-center gap-4 bg-[var(--app-bg)] border border-[var(--app-border)] rounded-xl px-4 py-2 self-start sm:self-auto">
            <span className="text-xs font-bold text-ink-soft">Quantity:</span>
            <input
              type="number"
              min="1"
              max="5000"
              value={quantity}
              onChange={(e) => setQuantity(Math.max(1, Number(e.target.value) || 1))}
              className="w-20 bg-white border border-[var(--app-border)] rounded-lg px-2.5 py-1 text-sm font-bold text-ink text-center focus:outline-none focus:border-agri"
            />
            <span className="text-xs font-semibold text-ink">Quintals</span>
          </div>
        </div>

        {/* Quick profit compare strip */}
        <div className="mt-4 grid grid-cols-1 sm:grid-cols-3 gap-3 border-t border-[var(--app-border)] pt-3 text-xs">
          <div className="flex items-center justify-between sm:justify-start gap-2">
            <span className="text-ink-soft">Sell Today Revenue:</span>
            <span className="font-bold text-ink">{fmtINR(d.todayRevenue)}</span>
          </div>
          <div className="flex items-center justify-between sm:justify-start gap-2">
            <span className="text-ink-soft">Optimal Window Net:</span>
            <span className="font-bold text-agri">{fmtINR(d.optimalRevenue)}</span>
          </div>
          <div className="flex items-center justify-between sm:justify-start gap-2">
            <span className="text-ink-soft">Timing Difference:</span>
            <span className={`font-extrabold ${d.netProfitDiff >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>
              {d.netProfitDiff >= 0 ? '+' : ''}{fmtINR(d.netProfitDiff)} ({((d.netProfitDiff / d.todayRevenue) * 100).toFixed(1)}%)
            </span>
          </div>
        </div>
      </GlassCard>

      {/* ── Analytics Tabs Bar ── */}
      <div className="flex gap-1 overflow-x-auto rounded-2xl border border-[var(--app-border)] bg-[var(--app-bg)] p-1">
        {[
          { key: 'decision', label: 'Quantile Price Projection', icon: TrendingUp },
          { key: 'timeline', label: 'Timeline Realisation Matrix', icon: Calendar },
          { key: 'storage', label: 'Storage & Spoilage Degradation', icon: Warehouse },
          { key: 'indicators', label: 'Multi-Factor Decision Weights', icon: BarChart3 },
        ].map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            onClick={() => setActiveTab(key)}
            className={`flex items-center gap-1.5 whitespace-nowrap rounded-xl px-4 py-2.5 text-xs font-semibold transition-all ${
              activeTab === key
                ? 'bg-white text-agri shadow-xs'
                : 'text-ink-soft hover:text-ink'
            }`}
          >
            <Icon className="h-3.5 w-3.5" />
            {label}
          </button>
        ))}
      </div>

      {/* ── TAB 1: QUANTILE PRICE PROJECTION ── */}
      {activeTab === 'decision' && (
        <div className="space-y-6">
          <GlassCard className="p-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-4">
              <div>
                <h3 className="text-sm font-bold text-ink">
                  30-Day Predictive Quantile Cone (P10 – P50 – P90)
                </h3>
                <p className="text-xs text-ink-soft">
                  Modeled price progression showing expected median (P50), upside potential (P90), and conservative baseline (P10).
                </p>
              </div>
              <div className="flex items-center gap-3 text-[11px] font-medium text-ink-soft">
                <span className="flex items-center gap-1">
                  <span className="h-2.5 w-2.5 rounded-full bg-[var(--app-primary)]" /> Expected (P50)
                </span>
                <span className="flex items-center gap-1">
                  <span className="h-2.5 w-2.5 rounded-full bg-[var(--app-info)]" /> 80% Range (P10-P90)
                </span>
                <span className="flex items-center gap-1">
                  <span className="h-2.5 w-2.5 rounded-full bg-amber-500" /> Optimal Window
                </span>
              </div>
            </div>

            <ResponsiveContainer width="100%" height={320}>
              <AreaChart data={d.timeline}>
                <defs>
                  <linearGradient id="quantileGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="var(--app-info)" stopOpacity={0.25} />
                    <stop offset="100%" stopColor="var(--app-info)" stopOpacity={0.03} />
                  </linearGradient>
                  <linearGradient id="p50Grad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="var(--app-primary)" stopOpacity={0.2} />
                    <stop offset="100%" stopColor="var(--app-primary)" stopOpacity={0.0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(191,226,198,0.15)" />
                <XAxis dataKey="label" tick={{ fontSize: 11, fill: 'var(--app-primary-dark)' }} axisLine={false} tickLine={false} />
                <YAxis
                  domain={['dataMin - 150', 'dataMax + 150']}
                  tick={{ fontSize: 11, fill: 'var(--app-primary-dark)' }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(v) => `₹${fmt(v)}`}
                />
                <Tooltip
                  contentStyle={{ borderRadius: 12, border: '1px solid rgba(191,226,198,0.2)', fontSize: 12 }}
                  formatter={(val, name) => {
                    const dict = {
                      p90: 'Optimistic (P90)',
                      p50: 'Expected Median (P50)',
                      p10: 'Conservative Floor (P10)',
                      effectiveNetPrice: 'Net After Storage/Loss',
                    }
                    return [fmtQtlPrice(val), dict[name] || name]
                  }}
                />
                {/* 80% Confidence Interval Band */}
                <Area type="monotone" dataKey="p90" stroke="none" fill="url(#quantileGrad)" />
                <Area type="monotone" dataKey="p10" stroke="none" fill="url(#quantileGrad)" />
                {/* Expected P50 Median */}
                <Area type="monotone" dataKey="p50" stroke="var(--app-primary)" strokeWidth={3} fill="url(#p50Grad)" dot={{ r: 4, fill: 'var(--app-primary)' }} />
                {/* Net Price Line factoring decay and storage */}
                <Line type="monotone" dataKey="effectiveNetPrice" stroke="var(--app-warning)" strokeWidth={2} strokeDasharray="5 5" dot={false} />
                {/* Current Price Reference */}
                <ReferenceLine
                  y={d.currentPrice}
                  stroke="var(--app-muted)"
                  strokeDasharray="4 4"
                  label={{ value: `Current ₹${fmt(d.currentPrice)}/qtl · ₹${(Number(d.currentPrice || 0) / 100).toFixed(2)}/kg`, position: 'left', fontSize: 10, fill: 'var(--app-muted)' }}
                />
              </AreaChart>
            </ResponsiveContainer>

            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-[var(--app-bg)] p-3 text-xs text-ink/80">
              <div className="flex items-center gap-2">
                <Info className="h-4 w-4 text-agri shrink-0" />
                <span>
                  The dashed amber line shows <strong>Net Realisation</strong>. Even when prices rise, prolonged storage costs and moisture shrinkage can reduce take-home income.
                </span>
              </div>
              <span className="font-bold text-agri shrink-0">
                Peak Net Day: {d.optimalPoint.label}
              </span>
            </div>
          </GlassCard>

          {/* Strategic Selling Plan Steps */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <GlassCard className="p-4 border-l-4 border-l-emerald-600">
              <div className="flex items-center gap-2">
                <span className="flex h-6 w-6 items-center justify-center rounded-full bg-emerald/10 text-xs font-bold text-agri">1</span>
                <h4 className="text-xs font-bold uppercase tracking-wider text-ink">Pre-Peak Inspection</h4>
              </div>
              <p className="mt-2 text-xs text-ink-soft leading-relaxed">
                Ensure produce moisture is stabilized (10–12% for grains, dry curing for onions/potatoes) to avoid moisture weight penalty in the mandi.
              </p>
            </GlassCard>

            <GlassCard className="p-4 border-l-4 border-l-blue-600">
              <div className="flex items-center gap-2">
                <span className="flex h-6 w-6 items-center justify-center rounded-full bg-blue-50 text-xs font-bold text-blue-700">2</span>
                <h4 className="text-xs font-bold uppercase tracking-wider text-ink">Commission Agent Lock-in</h4>
              </div>
              <p className="mt-2 text-xs text-ink-soft leading-relaxed">
                Check prices at <strong>{d.nearbyBestMandi?.name || 'Local Mandi'}</strong> 24h prior. Target morning auction slot (8 AM – 11 AM) for highest buyer competition.
              </p>
            </GlassCard>

            <GlassCard className="p-4 border-l-4 border-l-purple-600">
              <div className="flex items-center gap-2">
                <span className="flex h-6 w-6 items-center justify-center rounded-full bg-purple-50 text-xs font-bold text-purple-700">3</span>
                <h4 className="text-xs font-bold uppercase tracking-wider text-ink">Staggered Liquidation</h4>
              </div>
              <p className="mt-2 text-xs text-ink-soft leading-relaxed">
                If market volatility increases (&gt;4% weekly swing), sell 50% on <strong>{d.optimalPoint.label}</strong> and hold remainder in warehouse against e-NWR receipt.
              </p>
            </GlassCard>
          </div>
        </div>
      )}

      {/* ── TAB 2: TIMELINE MATRIX ── */}
      {activeTab === 'timeline' && (
        <GlassCard className="overflow-hidden">
          <div className="border-b border-[var(--app-border)] p-4 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-bold text-ink">Day-by-Day Selling Projection Matrix</h3>
              <p className="text-xs text-ink-soft">
                Full breakdown of predicted mandi rates, cumulative storage cost, and net profit per quintal.
              </p>
            </div>
            <span className="rounded-md bg-emerald/10 px-2 py-1 text-[11px] font-bold text-agri">
              Volume: {quantity} qtl
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--app-border)] bg-[var(--app-bg)] text-[10px] font-bold uppercase tracking-wider text-ink-soft">
                <tr>
                  <th className="px-4 py-3">Timeline</th>
                  <th className="px-4 py-3">Expected Price (P50) · qtl/kg</th>
                  <th className="px-4 py-3">80% Range · qtl/kg</th>
                  <th className="px-4 py-3">Storage Exp. · qtl/kg</th>
                  <th className="px-4 py-3">Weight Loss</th>
                  <th className="px-4 py-3">Net Realisation · qtl/kg</th>
                  <th className="px-4 py-3">Gain vs Today · qtl/kg</th>
                  <th className="px-4 py-3">Total Batch Net</th>
                  <th className="px-4 py-3">Recommendation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--app-border)]/60">
                {d.timeline.map((item) => {
                  const isOptimal = item.dayNum === d.optimalPoint.dayNum
                  const isPositive = item.netGainPerQtl > 0
                  return (
                    <tr key={item.dayNum} className={isOptimal ? 'bg-emerald-50/60 font-semibold' : 'hover:bg-[var(--app-bg)]/50'}>
                      <td className="px-4 py-3 font-bold text-ink flex items-center gap-1.5">
                        {item.label}
                        {isOptimal && (
                          <span className="rounded-full bg-emerald-600 px-1.5 py-0.2 text-[9px] font-bold text-white">
                            BEST
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-ink font-semibold">{fmtQtlPrice(item.p50)}</td>
                      <td className="px-4 py-3 text-ink-soft">{fmtQtlPrice(item.p10)} – {fmtQtlPrice(item.p90)}</td>
                      <td className="px-4 py-3 text-ink-soft">{fmtQtlPrice(item.storageCost)}</td>
                      <td className="px-4 py-3 text-ink-soft">{(100 - item.weightRetainedPct).toFixed(1)}%</td>
                      <td className="px-4 py-3 font-bold text-agri">{fmtQtlPrice(item.effectiveNetPrice)}</td>
                      <td className={`px-4 py-3 font-bold ${isPositive ? 'text-emerald-600' : item.netGainPerQtl < 0 ? 'text-rose-600' : 'text-ink-soft'}`}>
                        {item.netGainPerQtl > 0 ? '+' : ''}{fmtQtlPrice(item.netGainPerQtl)}
                      </td>
                      <td className="px-4 py-3 font-extrabold text-ink">{fmtINR(item.totalRevenue)}</td>
                      <td className="px-4 py-3">
                        {isOptimal ? (
                          <span className="inline-flex items-center gap-1 text-emerald-700 font-bold">
                            <CheckCircle2 className="h-3.5 w-3.5" /> Sell Window
                          </span>
                        ) : item.dayNum < d.optimalPoint.dayNum ? (
                          <span className="text-amber-700 font-medium">Hold Stock</span>
                        ) : (
                          <span className="text-rose-600 font-medium">Past Peak</span>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </GlassCard>
      )}

      {/* ── TAB 3: STORAGE & DEGRADATION ── */}
      {activeTab === 'storage' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <GlassCard className="p-5">
            <h3 className="text-sm font-bold text-ink mb-1">Cost-of-Holding vs Moisture Degradation</h3>
            <p className="text-xs text-ink-soft mb-4">
              Daily holding deductions per quintal applied to calculate realistic take-home value.
            </p>

            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={d.timeline}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(191,226,198,0.15)" />
                <XAxis dataKey="label" tick={{ fontSize: 11, fill: 'var(--app-primary-dark)' }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fontSize: 11, fill: 'var(--app-primary-dark)' }} axisLine={false} tickLine={false} tickFormatter={(v) => `₹${v}`} />
                <Tooltip
                  contentStyle={{ borderRadius: 12, border: '1px solid rgba(191,226,198,0.2)', fontSize: 12 }}
                  formatter={(v, name) => [`₹${v}`, name === 'storageCost' ? 'Storage Expense' : name]}
                />
                <Bar dataKey="storageCost" name="Cumulative Storage Cost (₹/qtl and ₹/kg)" fill="var(--app-warning)" radius={[6, 6, 0, 0]} barSize={24} />
              </BarChart>
            </ResponsiveContainer>

            <div className="mt-4 border-t border-[var(--app-border)] pt-3 text-xs space-y-1.5 text-ink/80">
              <div className="flex justify-between">
                <span>Warehouse / Cold Store Rate:</span>
                <span className="font-bold">₹{d.storageCostPerQtlPerDay}/qtl · ₹{(Number(d.storageCostPerQtlPerDay || 0) / 100).toFixed(2)}/kg per day</span>
              </div>
              <div className="flex justify-between">
                <span>Moisture / Evaporation Loss Rate:</span>
                <span className="font-bold">{d.weightLossPctPerDay}% per day</span>
              </div>
            </div>
          </GlassCard>

          <GlassCard className="p-5 flex flex-col justify-between">
            <div>
              <h3 className="text-sm font-bold text-ink mb-1">Post-Harvest Preservation Directives</h3>
              <p className="text-xs text-ink-soft mb-4">
                To maximize holding window profitability, maintain quality compliance.
              </p>

              <div className="space-y-3">
                <div className="flex items-start gap-2.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3 text-xs">
                  <Warehouse className="h-4 w-4 text-agri shrink-0 mt-0.5" />
                  <div>
                    <strong className="text-ink">Pest & Fungal Control:</strong>
                    <p className="text-ink-soft mt-0.5">
                      Apply aluminium phosphide or neem oil fumigation in certified godowns if holding for &gt;15 days.
                    </p>
                  </div>
                </div>

                <div className="flex items-start gap-2.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3 text-xs">
                  <Scale className="h-4 w-4 text-blue-600 shrink-0 mt-0.5" />
                  <div>
                    <strong className="text-ink">Bagging Weight Tolerance:</strong>
                    <p className="text-ink-soft mt-0.5">
                      Standard gunny bags experience 0.3–0.5% weight reduction over 3 weeks due to respiration. Pack 50.3 kg gross to ensure full 50 kg payment.
                    </p>
                  </div>
                </div>

                <div className="flex items-start gap-2.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3 text-xs">
                  <ShieldCheck className="h-4 w-4 text-purple-600 shrink-0 mt-0.5" />
                  <div>
                    <strong className="text-ink">WDRA Warehouse Subsidy:</strong>
                    <p className="text-ink-soft mt-0.5">
                      Deposit crop in WDRA-accredited warehouses to obtain e-NWR pledge loans at 7% interest, avoiding distress sales during market dips.
                    </p>
                  </div>
                </div>
              </div>
            </div>

            <div className="mt-4 rounded-xl bg-emerald/10 border border-agri/20 p-3 text-xs text-agri font-semibold flex items-center justify-between">
              <span>Overall Harvest Preservation Score:</span>
              <span className="text-sm font-bold">92 / 100</span>
            </div>
          </GlassCard>
        </div>
      )}

      {/* ── TAB 4: MULTI-FACTOR INDICATOR WEIGHTS ── */}
      {activeTab === 'indicators' && (
        <div className="space-y-6">
          <GlassCard className="p-5">
            <h3 className="text-sm font-bold text-ink mb-1">
              Multi-Factor Market Timing Engine Weights
            </h3>
            <p className="text-xs text-ink-soft mb-6">
              How our AI assesses supply, demand, regulatory safety floors, and liquidity before outputting the timing recommendation.
            </p>

            <div className="space-y-4">
              {d.indicators.map((ind) => (
                <div key={ind.factor} className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-bold text-ink">{ind.factor}</span>
                    <div className="flex items-center gap-3">
                      <span className="text-ink-soft">Weight: {ind.weight}</span>
                      <span className={`font-bold ${ind.status === 'positive' ? 'text-emerald-600' : ind.status === 'negative' ? 'text-rose-600' : 'text-amber-600'}`}>
                        {ind.score} / 100
                      </span>
                    </div>
                  </div>

                  {/* Progress bar */}
                  <div className="h-2 w-full rounded-full bg-[var(--app-border)] overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all duration-500 ${
                        ind.status === 'positive' ? 'bg-emerald-600' : ind.status === 'negative' ? 'bg-rose-500' : 'bg-amber-500'
                      }`}
                      style={{ width: `${ind.score}%` }}
                    />
                  </div>
                  <p className="text-[11px] text-ink-soft">{ind.impact}</p>
                </div>
              ))}
            </div>
          </GlassCard>

          {/* Model Accuracy Footnote */}
          <div className="rounded-2xl border border-[var(--app-border)] bg-white p-4 shadow-xs flex items-start gap-3">
            <Sparkles className="h-5 w-5 text-agri shrink-0 mt-0.5" />
            <div className="text-xs text-ink/80 space-y-1">
              <strong className="text-ink">How AgroTech AI Achieves High Accuracy:</strong>
              <p>
                Our models combine AGMARKNET historical daily arrivals (10+ years), weather indices, MSP policy announcements, and local APMC trade momentum. Backtested across 55 Indian crops, the engine delivers an average directional precision of <strong>{d.modelAccuracy}%</strong> for 14-day selling forecasts.
              </p>
            </div>
          </div>
        </div>
      )}

      {/* ── Crop Switcher Modal ── */}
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

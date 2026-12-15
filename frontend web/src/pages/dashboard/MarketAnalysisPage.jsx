import { useEffect, useMemo, useState } from 'react'
import {
  LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid,
  BarChart, Bar, AreaChart, Area, Cell, ReferenceLine, Legend,
  RadarChart, Radar, PolarGrid, PolarAngleAxis, PolarRadiusAxis,
} from 'recharts'
import {
  TrendingUp, TrendingDown, BarChart3, MapPin, Clock3, ShieldCheck,
  AlertTriangle, ArrowUpRight, ArrowDownRight, RefreshCw, Search,
  ChevronDown, Check, DollarSign, Scale, Store, Truck, Package,
  Sparkles, Eye, Info, Wheat, CircleDot, ArrowRight, Activity,
  IndianRupee, Landmark, Users, Boxes, Target,
} from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import StatsCard from '../../components/shared/StatsCard.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useLanguage } from '../../context/LanguageContext.jsx'
import { t } from '../../data/translations.js'
import { getCropNames, getFarmerCropGuide } from '../../services/knowledgeService.js'
import { getFullMarketAnalysis, getCropPriceComparison } from '../../services/marketService.js'
import { CROP_MARKET_BENCHMARKS } from '../../services/harvestService.js'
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

/* ── Action-badge colours ── */
const ACTION_STYLES = {
  HOLD: { bg: 'bg-amber-50', border: 'border-amber-200', text: 'text-amber-700', label: '⏳ HOLD — Wait for Better Price' },
  HOLD_SHORT: { bg: 'bg-yellow-50', border: 'border-yellow-200', text: 'text-yellow-700', label: '⏱ HOLD SHORT — Monitor 2–3 Days' },
  SELL: { bg: 'bg-emerald-50', border: 'border-emerald-200', text: 'text-emerald-700', label: '✅ SELL NOW — Market Favourable' },
  SELL_GOVT: { bg: 'bg-blue-50', border: 'border-blue-200', text: 'text-blue-700', label: '🏛 SELL AT GOVT CENTER — MSP Guaranteed' },
}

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
          <p className="text-sm font-bold text-ink">Switch Crop for Market Analysis</p>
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

/* ══════════════════════════════════════════════════════════════════
   MAIN PAGE COMPONENT
   ══════════════════════════════════════════════════════════════════ */
export default function MarketAnalysisPage() {
  const { user } = useAuth()
  const { lang } = useLanguage()

  // ── State ──
  const [allCrops, setAllCrops] = useState([])
  const [selectedCrop, setSelectedCrop] = useState(null) // {id, name, image, category}
  const [marketData, setMarketData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [switcherOpen, setSwitcherOpen] = useState(false)
  const [activeTab, setActiveTab] = useState('overview') // overview | mandis | forecast | compare

  // ── Load crop catalog on mount ──
  useEffect(() => {
    getCropNames()
      .then((items) => {
        setAllCrops(items)
        return items
      })
      .then(async (items) => {
        // Resolve farmer's crop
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

  // ── Fetch market data when crop changes ──
  useEffect(() => {
    if (!selectedCrop) return
    setLoading(true)
    getFullMarketAnalysis(selectedCrop.id)
      .then(setMarketData)
      .catch(console.error)
      .finally(() => setLoading(false))
  }, [selectedCrop?.id])

  const handleCropSwitch = (crop) => {
    setSelectedCrop(crop)
    setActiveTab('overview')
  }

  const handleRefresh = () => {
    if (!selectedCrop) return
    setLoading(true)
    getFullMarketAnalysis(selectedCrop.id)
      .then(setMarketData)
      .catch(console.error)
      .finally(() => setLoading(false))
  }

  // ── Loading states ──
  if (!selectedCrop) return <PageLoader label={lang === 'mr' ? 'पिकांची माहिती लोड होत आहे…' : lang === 'hi' ? 'फसल सूची लोड हो रही है…' : 'Loading crop catalog…'} />
  if (loading && !marketData) return <PageLoader label={lang === 'mr' ? `${selectedCrop.name} चे बाजार भाव मिळवत आहे…` : lang === 'hi' ? `${selectedCrop.name} के मंडी भाव प्राप्त किए जा रहे हैं…` : `Fetching market intelligence for ${selectedCrop.name}…`} />

  const d = marketData
  if (!d) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <AlertTriangle className="mb-4 h-10 w-10 text-amber-500" />
        <p className="text-lg font-bold text-ink">{lang === 'mr' ? 'बाजार माहिती उपलब्ध नाही' : lang === 'hi' ? 'मंडी आंकड़े उपलब्ध नहीं हैं' : 'No market data available'}</p>
        <p className="mt-1 text-sm text-ink-soft">{selectedCrop.name} साठी बाजार माहिती लवकरच उपलब्ध होईल.</p>
      </div>
    )
  }

  const actionStyle = ACTION_STYLES[d.recommendation?.action] || ACTION_STYLES.HOLD
  const trendColor = d.monthlyChange >= 0 ? 'text-emerald-600' : 'text-red-500'
  const trendIcon = d.monthlyChange >= 0 ? <TrendingUp className="h-4 w-4" /> : <TrendingDown className="h-4 w-4" />

  const TABS = [
    { key: 'overview', label: lang === 'mr' ? 'विहंगावलोकन' : lang === 'hi' ? 'अवलोकन' : 'Overview', icon: BarChart3 },
    { key: 'mandis', label: t('market.nearbyMandis', lang), icon: MapPin },
    { key: 'forecast', label: lang === 'mr' ? 'किंमत अंदाज' : lang === 'hi' ? 'मूल्य पूर्वानुमान' : 'Price Forecast', icon: TrendingUp },
    { key: 'compare', label: lang === 'mr' ? 'पीक तुलना' : lang === 'hi' ? 'फसल तुलना' : 'Crop Comparison', icon: Scale },
  ]

  const localizedPageDesc = lang === 'mr'
    ? 'थेट बाजार समिती भाव, कल विश्लेषण, किंमत अंदाज आणि एआय विक्री सल्ला.'
    : lang === 'hi'
    ? 'लाइव मंडी भाव, रुझान विश्लेषण, मूल्य पूर्वानुमान और एआई बिक्री सलाह।'
    : 'Live mandi prices, trend analysis, forecasting, and AI selling recommendations.'

  return (
    <div>
      {/* ── Header with crop banner ── */}
      <SectionHeader
        eyebrow={t('market.marketPriceAnalysis', lang)}
        title={`${selectedCrop.name} — ${t('market.priceIntelligence', lang)}`}
        description={localizedPageDesc}
        action={
          <div className="flex items-center gap-2">
            <button
              onClick={handleRefresh}
              className="flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] bg-white px-3 py-2 text-xs font-medium text-ink-soft transition hover:border-agri hover:text-agri"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              {t('common.refresh', lang)}
            </button>

            <button
              onClick={() => setSwitcherOpen(true)}
              className="flex items-center gap-1.5 rounded-xl border border-agri/30 bg-emerald/8 px-3 py-2 text-xs font-bold text-agri transition hover:bg-emerald/15"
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

      {/* ── AI Recommendation Banner ── */}
      {d.recommendation && (
        <div className={`mb-6 rounded-2xl border ${actionStyle.border} ${actionStyle.bg} p-4`}>
          <div className="flex items-start gap-3">
            <Sparkles className={`mt-0.5 h-5 w-5 ${actionStyle.text}`} />
            <div className="flex-1">
              <p className={`text-sm font-bold ${actionStyle.text}`}>{actionStyle.label}</p>
              <p className="mt-1 text-xs leading-relaxed text-ink/70">{d.recommendation.reasoning}</p>
              <p className="mt-2 text-[10px] font-medium text-ink-soft">
                AI Confidence: {d.recommendation.confidence}% · Based on historical patterns & market indicators
              </p>
            </div>
          </div>
        </div>
      )}

      {/* ── Quick Stats Row ── */}
      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-5">
        <GlassCard className="p-4">
          <div className="flex items-center gap-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]">
              <IndianRupee className="h-4 w-4 text-agri" />
            </span>
            <div>
              <p className="text-lg font-bold text-agri">{fmtINR(d.currentPrice)}</p>
              <p className="text-[10px] text-ink-soft">{fmtQtlPrice(d.currentPrice)}</p>
            </div>
          </div>
          <div className={`mt-2 flex items-center gap-1 text-xs font-semibold ${trendColor}`}>
            {trendIcon}
            {d.monthlyChange > 0 ? '+' : ''}{d.monthlyChange}% this month
          </div>
        </GlassCard>

        <GlassCard className="p-4">
          <div className="flex items-center gap-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]">
              <MapPin className="h-4 w-4 text-blue-500" />
            </span>
            <div>
              <p className="text-lg font-bold text-ink">{fmtINR(d.bestMandi.price)}</p>
              <p className="text-[10px] text-ink-soft">{fmtQtlPrice(d.bestMandi.price)} · Best Mandi: {d.bestMandi.name}</p>
            </div>
          </div>
          <p className="mt-2 text-[10px] text-ink-soft">{d.bestMandi.distKm} km away</p>
        </GlassCard>

        {d.mspAnalysis?.hasMSP && (
          <GlassCard className="p-4">
            <div className="flex items-center gap-2">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]">
                <Landmark className="h-4 w-4 text-purple-500" />
              </span>
              <div>
                <p className="text-lg font-bold text-ink">{fmtINR(d.mspAnalysis.msp)}</p>
                <p className="text-[10px] text-ink-soft">MSP (Govt) · {fmtQtlPrice(d.mspAnalysis.msp)}</p>
              </div>
            </div>
            <div className={`mt-2 flex items-center gap-1 text-xs font-semibold ${d.mspAnalysis.premium >= 0 ? 'text-emerald-600' : 'text-red-500'}`}>
              {d.mspAnalysis.premium >= 0 ? <ArrowUpRight className="h-3.5 w-3.5" /> : <ArrowDownRight className="h-3.5 w-3.5" />}
              {d.mspAnalysis.premium >= 0 ? '+' : ''}{fmtINR(d.mspAnalysis.premium)} ({d.mspAnalysis.premiumPct}%)
            </div>
          </GlassCard>
        )}

        <GlassCard className="p-4">
          <div className="flex items-center gap-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]">
              <Activity className="h-4 w-4 text-orange-500" />
            </span>
            <div>
              <p className="text-lg font-bold text-ink">{fmtINR(d.priceSpread)}</p>
              <p className="text-[10px] text-ink-soft">Spread · {fmtQtlPrice(d.priceSpread)}</p>
            </div>
          </div>
          <p className="mt-2 text-[10px] text-ink-soft">Across {d.marketStats.totalMandis} mandis</p>
        </GlassCard>

        <GlassCard className="p-4">
          <div className="flex items-center gap-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]">
              <Target className="h-4 w-4 text-teal-500" />
            </span>
            <div>
              <p className="text-lg font-bold text-ink">{fmtINR(d.forecast.peakPrice)}</p>
              <p className="text-[10px] text-ink-soft">Forecast · {fmtQtlPrice(d.forecast.peakPrice)}</p>
            </div>
          </div>
          <p className="mt-2 text-[10px] text-ink-soft">Expected by {d.forecast.peakDay}</p>
        </GlassCard>
      </div>

      {/* ── Tab Navigation ── */}
      <div className="mb-6 flex gap-1 overflow-x-auto rounded-2xl border border-[var(--app-border)] bg-[var(--app-bg)] p-1">
        {TABS.map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            onClick={() => setActiveTab(key)}
            className={`flex items-center gap-1.5 whitespace-nowrap rounded-xl px-4 py-2.5 text-xs font-semibold transition-all ${
              activeTab === key
                ? 'bg-white text-agri shadow-sm'
                : 'text-ink-soft hover:text-ink'
            }`}
          >
            <Icon className="h-3.5 w-3.5" />
            {label}
          </button>
        ))}
      </div>

      {/* ── Tab Content ── */}
      {activeTab === 'overview' && <OverviewTab data={d} cropName={selectedCrop.name} />}
      {activeTab === 'mandis' && <MandisTab data={d} cropName={selectedCrop.name} />}
      {activeTab === 'forecast' && <ForecastTab data={d} cropName={selectedCrop.name} />}
      {activeTab === 'compare' && <CompareTab currentCropId={d.cropId} allCrops={allCrops} />}

      {/* ── Crop Switcher Modal ── */}
      <CropSwitcher
        crops={allCrops}
        activeCropId={selectedCrop.id}
        onSelect={handleCropSwitch}
        isOpen={switcherOpen}
        onClose={() => setSwitcherOpen(false)}
      />
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════
   TAB: OVERVIEW
   ═══════════════════════════════════════════════════════════════ */
function OverviewTab({ data, cropName }) {
  return (
    <div className="space-y-6">
      {/* ── Price Trend Chart + Supply-Demand ── */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <GlassCard className="p-5 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <p className="text-sm font-bold text-ink">7-Month Price Trend — {cropName} (₹/quintal and ₹/kg)</p>
            <span className="rounded-lg bg-[var(--app-bg)] px-2 py-1 text-[10px] font-medium text-ink-soft">
              Updated {new Date(data.lastUpdated).toLocaleDateString('en-IN')}
            </span>
          </div>
          <ResponsiveContainer width="100%" height={280}>
            <AreaChart data={data.priceTrend}>
              <defs>
                <linearGradient id="trendGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="var(--app-primary)" stopOpacity={0.3} />
                  <stop offset="100%" stopColor="var(--app-primary)" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(191,226,198,0.15)" />
              <XAxis dataKey="month" tick={{ fontSize: 12, fill: 'var(--app-primary-dark)' }} axisLine={false} tickLine={false} />
              <YAxis
                domain={['dataMin - 100', 'dataMax + 100']}
                tick={{ fontSize: 11, fill: 'var(--app-primary-dark)' }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(v) => `₹${fmt(v)}`}
              />
              <Tooltip
                contentStyle={{ borderRadius: 12, border: '1px solid rgba(191,226,198,0.2)', fontSize: 12 }}
                formatter={(value) => [fmtQtlPrice(value), 'Price']}
              />
              {data.mspAnalysis?.hasMSP && (
                <ReferenceLine
                  y={data.mspAnalysis.msp}
                  stroke="var(--app-violet)"
                  strokeDasharray="6 4"
                  strokeWidth={1.5}
                  label={{ value: `MSP ₹${fmt(data.mspAnalysis.msp)}`, position: 'right', fontSize: 10, fill: 'var(--app-violet)' }}
                />
              )}
              <Area type="monotone" dataKey="price" stroke="var(--app-primary)" strokeWidth={2.5} fill="url(#trendGradient)" dot={{ r: 4, fill: 'var(--app-primary)' }} />
            </AreaChart>
          </ResponsiveContainer>
        </GlassCard>

        {/* Supply-Demand Indicators */}
        <GlassCard className="p-5">
          <p className="mb-4 text-sm font-bold text-ink">Supply & Demand</p>
          <div className="space-y-4">
            {[
              { label: 'Arrivals', value: data.supplyDemand.arrivalStatus, icon: Truck, color: 'text-blue-500' },
              { label: 'Demand', value: data.supplyDemand.demandLevel, icon: Users, color: 'text-emerald-500' },
              { label: 'Stock', value: data.supplyDemand.stockPosition, icon: Boxes, color: 'text-amber-500' },
              { label: 'Export', value: data.supplyDemand.exportOutlook, icon: ArrowUpRight, color: 'text-purple-500' },
              { label: 'Govt', value: data.supplyDemand.govtProcurement, icon: Landmark, color: 'text-indigo-500' },
            ].map((item) => (
              <div key={item.label} className="flex items-start gap-2.5">
                <span className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-[var(--app-border)] bg-[var(--app-bg)]`}>
                  <item.icon className={`h-3.5 w-3.5 ${item.color}`} />
                </span>
                <div>
                  <p className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">{item.label}</p>
                  <p className="text-xs leading-snug text-ink">{item.value}</p>
                </div>
              </div>
            ))}
          </div>
        </GlassCard>
      </div>

      {/* ── Price by Market Location (Bar Chart) ── */}
      <GlassCard className="p-5">
        <p className="mb-4 text-sm font-bold text-ink">Price Comparison Across Mandis — {cropName}</p>
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={data.nearbyMandis} layout="vertical">
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(191,226,198,0.12)" horizontal={false} />
            <XAxis
              type="number"
              tick={{ fontSize: 11, fill: 'var(--app-primary-dark)' }}
              axisLine={false}
              tickLine={false}
              tickFormatter={(v) => `₹${fmt(v)}`}
            />
            <YAxis
              type="category"
              dataKey="name"
              tick={{ fontSize: 11, fill: 'var(--app-primary-dark)' }}
              axisLine={false}
              tickLine={false}
              width={110}
            />
            <Tooltip
              contentStyle={{ borderRadius: 12, border: '1px solid rgba(191,226,198,0.2)', fontSize: 12 }}
              formatter={(value) => [fmtQtlPrice(value), 'Price']}
            />
            <Bar dataKey="price" radius={[0, 8, 8, 0]} barSize={24}>
              {data.nearbyMandis.map((entry, idx) => (
                <Cell key={idx} fill={idx === 0 ? 'var(--app-primary)' : idx === data.nearbyMandis.length - 1 ? 'var(--app-danger)' : 'var(--app-info)'} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
        <div className="mt-3 flex items-center gap-4 text-[10px] text-ink-soft">
          <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded bg-[var(--app-primary)]" /> Best Price</span>
          <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded bg-[var(--app-info)]" /> Other Mandis</span>
          <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded bg-[var(--app-danger)]" /> Lowest</span>
        </div>
      </GlassCard>

      {/* ── MSP Analysis Card ── */}
      {data.mspAnalysis && (
        <GlassCard className="p-5">
          <div className="flex items-center gap-2">
            <Landmark className="h-4.5 w-4.5 text-purple-500" />
            <p className="text-sm font-bold text-ink">MSP vs Market Price Analysis</p>
          </div>
          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3 text-center">
              <p className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">Market Price</p>
              <p className="mt-1 text-xl font-bold text-agri">{fmtINR(data.mspAnalysis.currentPrice)}</p>
              <p className="text-[10px] text-ink-soft">{fmtQtlPrice(data.mspAnalysis.currentPrice)}</p>
            </div>
            {data.mspAnalysis.hasMSP ? (
              <>
                <div className="rounded-xl border border-purple-100 bg-purple-50/50 p-3 text-center">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-purple-600">MSP (Govt)</p>
                  <p className="mt-1 text-xl font-bold text-purple-600">{fmtINR(data.mspAnalysis.msp)}</p>
                  <p className="text-[10px] text-purple-400">{fmtQtlPrice(data.mspAnalysis.msp)} · guaranteed price</p>
                </div>
                <div className={`rounded-xl border p-3 text-center ${data.mspAnalysis.premium >= 0 ? 'border-emerald-100 bg-emerald-50/50' : 'border-red-100 bg-red-50/50'}`}>
                  <p className={`text-[10px] font-bold uppercase tracking-wider ${data.mspAnalysis.premium >= 0 ? 'text-emerald-600' : 'text-red-600'}`}>
                    Premium / Discount
                  </p>
                  <p className={`mt-1 text-xl font-bold ${data.mspAnalysis.premium >= 0 ? 'text-emerald-600' : 'text-red-600'}`}>
                    {data.mspAnalysis.premium >= 0 ? '+' : ''}{fmtINR(data.mspAnalysis.premium)}
                  </p>
                  <p className={`text-[10px] ${data.mspAnalysis.premium >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                    {data.mspAnalysis.premiumPct}%
                  </p>
                </div>
              </>
            ) : (
              <div className="col-span-2 flex items-center justify-center rounded-xl border border-amber-100 bg-amber-50/50 p-3">
                <p className="text-xs text-amber-600">{data.mspAnalysis.message}</p>
              </div>
            )}
          </div>
          {data.mspAnalysis.hasMSP && (
            <p className="mt-3 text-xs leading-relaxed text-ink/70">{data.mspAnalysis.verdict}</p>
          )}
        </GlassCard>
      )}

      {/* ── Market Stats Summary ── */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <GlassCard className="p-4 text-center">
          <Store className="mx-auto h-5 w-5 text-agri" />
          <p className="mt-2 text-lg font-bold text-ink">{data.marketStats.totalMandis}</p>
          <p className="text-[10px] text-ink-soft">Mandis Tracked</p>
        </GlassCard>
        <GlassCard className="p-4 text-center">
          <Scale className="mx-auto h-5 w-5 text-blue-500" />
          <p className="mt-2 text-lg font-bold text-ink">{fmtINR(data.marketStats.avgPrice)}</p>
          <p className="text-[10px] text-ink-soft">Avg · {fmtQtlPrice(data.marketStats.avgPrice)}</p>
        </GlassCard>
        <GlassCard className="p-4 text-center">
          <Package className="mx-auto h-5 w-5 text-amber-500" />
          <p className="mt-2 text-lg font-bold text-ink">{fmt(data.marketStats.totalArrivals)}</p>
          <p className="text-[10px] text-ink-soft">Daily Arrivals (qtl)</p>
        </GlassCard>
        <GlassCard className="p-4 text-center">
          <Users className="mx-auto h-5 w-5 text-purple-500" />
          <p className="mt-2 text-lg font-bold text-ink">{data.marketStats.activeTradersTotal}</p>
          <p className="text-[10px] text-ink-soft">Active Traders</p>
        </GlassCard>
      </div>
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════
   TAB: NEARBY MANDIS
   ═══════════════════════════════════════════════════════════════ */
function MandisTab({ data, cropName }) {
  const mandis = data.nearbyMandis || []

  return (
    <div className="space-y-6">
      <GlassCard className="overflow-hidden">
        <div className="border-b border-[var(--app-border)] px-5 py-3">
          <p className="text-sm font-bold text-ink">Nearby APMC Mandis — {cropName}</p>
          <p className="mt-0.5 text-[10px] text-ink-soft">Sorted by highest price. Sell at the top mandi for maximum returns.</p>
        </div>

        {/* Table header */}
        <div className="hidden border-b border-[var(--app-border)] bg-[var(--app-bg)] px-5 py-2 sm:grid sm:grid-cols-7 sm:gap-2">
          {['Mandi', 'State', 'Distance', 'Price/qtl · kg', 'Weekly Δ', 'Arrivals', 'Traders'].map((h) => (
            <p key={h} className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">{h}</p>
          ))}
        </div>

        {/* Rows */}
        {mandis.map((m, idx) => {
          const isTop = idx === 0
          return (
            <div
              key={m.name}
              className={`grid grid-cols-2 gap-2 border-b border-[var(--app-border)]/50 px-5 py-3 sm:grid-cols-7 ${isTop ? 'bg-emerald/5' : ''}`}
            >
              <div className="flex items-center gap-2">
                <MapPin className={`h-3.5 w-3.5 ${isTop ? 'text-agri' : 'text-ink-soft'}`} />
                <p className={`text-xs ${isTop ? 'font-bold text-agri' : 'font-medium text-ink'}`}>
                  {m.name}
                  {isTop && <span className="ml-1 text-[9px] font-medium text-emerald-500">★ BEST</span>}
                </p>
              </div>
              <p className="text-xs text-ink-soft">{m.state}</p>
              <p className="text-xs text-ink">{m.distKm} km</p>
              <div><p className={`text-xs font-bold ${isTop ? 'text-agri' : 'text-ink'}`}>{fmtINR(m.price)}/qtl</p><p className="text-[10px] text-ink-soft">₹{(Number(m.price || 0) / 100).toFixed(2)}/kg</p></div>
              <p className={`flex items-center gap-0.5 text-xs font-semibold ${m.weeklyChange >= 0 ? 'text-emerald-600' : 'text-red-500'}`}>
                {m.weeklyChange >= 0 ? <ArrowUpRight className="h-3 w-3" /> : <ArrowDownRight className="h-3 w-3" />}
                {m.weeklyChange >= 0 ? '+' : ''}{m.weeklyChange}%
              </p>
              <p className="text-xs text-ink">{fmt(m.arrivals)} qtl</p>
              <p className="text-xs text-ink">{m.tradersActive}</p>
            </div>
          )
        })}
      </GlassCard>

      {/* Revenue impact calculator */}
      <GlassCard className="p-5">
        <p className="mb-3 text-sm font-bold text-ink">💡 Revenue Impact — Choosing the Right Mandi</p>
        {mandis.length >= 2 && (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div className="rounded-xl border border-emerald-100 bg-emerald-50/50 p-3 text-center">
              <p className="text-[10px] font-bold uppercase text-emerald-600">Sell at {mandis[0].name}</p>
              <p className="mt-1 text-lg font-bold text-emerald-600">{fmtINR(mandis[0].price * 10)}</p>
              <p className="text-[10px] text-emerald-400">Revenue per 10 qtl</p>
            </div>
            <div className="rounded-xl border border-red-100 bg-red-50/50 p-3 text-center">
              <p className="text-[10px] font-bold uppercase text-red-600">Sell at {mandis[mandis.length - 1].name}</p>
              <p className="mt-1 text-lg font-bold text-red-600">{fmtINR(mandis[mandis.length - 1].price * 10)}</p>
              <p className="text-[10px] text-red-400">Revenue per 10 qtl</p>
            </div>
            <div className="rounded-xl border border-blue-100 bg-blue-50/50 p-3 text-center">
              <p className="text-[10px] font-bold uppercase text-blue-600">You Save</p>
              <p className="mt-1 text-lg font-bold text-blue-600">{fmtINR((mandis[0].price - mandis[mandis.length - 1].price) * 10)}</p>
              <p className="text-[10px] text-blue-400">Extra per 10 qtl by choosing best mandi</p>
            </div>
          </div>
        )}
      </GlassCard>

      {/* Transport tip */}
      <div className="flex items-start gap-2.5 rounded-2xl bg-[var(--app-bg)] px-4 py-3 text-xs text-ink/70">
        <Truck className="mt-0.5 h-4 w-4 shrink-0 text-ink-soft" />
        <span>
          <strong className="text-ink">Transport Tip:</strong> For mandis beyond 30 km, use a shared-truck or FPO aggregation
          to reduce freight cost. Factor ₹15–25/qtl/km when comparing net realisation.
        </span>
      </div>
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════
   TAB: PRICE FORECAST
   ═══════════════════════════════════════════════════════════════ */
function ForecastTab({ data, cropName }) {
  const fc = data.forecast
  if (!fc) return null

  const trendLabel = fc.trendDirection === 'rising' ? '📈 Rising' : fc.trendDirection === 'falling' ? '📉 Falling' : '➡️ Stable'
  const trendColor = fc.trendDirection === 'rising' ? 'text-emerald-600' : fc.trendDirection === 'falling' ? 'text-red-500' : 'text-amber-600'

  return (
    <div className="space-y-6">
      {/* Disclaimer */}
      <div className="flex items-start gap-2 rounded-2xl bg-amber-50 px-4 py-3 text-xs font-medium text-amber-700">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
        AI-modeled forecast. Actual prices depend on weather, govt policy, and real-time supply. Use as directional guidance.
      </div>

      {/* Forecast KPIs */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <GlassCard className="p-4 text-center">
          <p className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">Current Price</p>
          <p className="mt-1 text-xl font-bold text-ink">{fmtQtlPrice(data.currentPrice)}</p>
        </GlassCard>
        <GlassCard className="p-4 text-center">
          <p className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">Peak Forecast</p>
          <p className="mt-1 text-xl font-bold text-agri">{fmtQtlPrice(fc.peakPrice)}</p>
        </GlassCard>
        <GlassCard className="p-4 text-center">
          <p className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">Expected By</p>
          <p className="mt-1 text-xl font-bold text-ink">{fc.peakDay}</p>
        </GlassCard>
        <GlassCard className="p-4 text-center">
          <p className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">Trend Direction</p>
          <p className={`mt-1 text-xl font-bold ${trendColor}`}>{trendLabel}</p>
        </GlassCard>
      </div>

      {/* Forecast Chart with confidence band */}
      <GlassCard className="p-5">
        <p className="mb-4 text-sm font-bold text-ink">15-Day Price Forecast — {cropName}</p>
        <ResponsiveContainer width="100%" height={320}>
          <AreaChart data={fc.forecast}>
            <defs>
              <linearGradient id="fcHigh" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--app-primary)" stopOpacity={0.15} />
                <stop offset="100%" stopColor="var(--app-primary)" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="fcBand" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--app-info)" stopOpacity={0.1} />
                <stop offset="100%" stopColor="var(--app-info)" stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(191,226,198,0.12)" />
            <XAxis dataKey="day" tick={{ fontSize: 12, fill: 'var(--app-primary-dark)' }} axisLine={false} tickLine={false} />
            <YAxis
              domain={['dataMin - 150', 'dataMax + 150']}
              tick={{ fontSize: 11, fill: 'var(--app-primary-dark)' }}
              axisLine={false}
              tickLine={false}
              tickFormatter={(v) => `₹${fmt(v)}`}
            />
            <Tooltip
              contentStyle={{ borderRadius: 12, border: '1px solid rgba(191,226,198,0.2)', fontSize: 12 }}
              formatter={(value, name) => {
                const labels = { predicted: 'Predicted', high: 'High Estimate', low: 'Low Estimate' }
                return [fmtQtlPrice(value), labels[name] || name]
              }}
            />
            {/* Confidence band */}
            <Area type="monotone" dataKey="high" stroke="none" fill="url(#fcBand)" />
            <Area type="monotone" dataKey="low" stroke="none" fill="url(#fcBand)" />
            {/* Main predicted line */}
            <Area
              type="monotone"
              dataKey="predicted"
              stroke="var(--app-primary)"
              strokeWidth={2.5}
              fill="url(#fcHigh)"
              dot={{ r: 5, fill: 'var(--app-primary)', strokeWidth: 2, stroke: 'var(--app-surface)' }}
            />
            {/* Confidence bounds as lines */}
            <Line type="monotone" dataKey="high" stroke="var(--app-info)" strokeWidth={1} strokeDasharray="4 4" dot={false} />
            <Line type="monotone" dataKey="low" stroke="var(--app-accent)" strokeWidth={1} strokeDasharray="4 4" dot={false} />
            <ReferenceLine
              y={data.currentPrice}
              stroke="var(--app-danger)"
              strokeDasharray="6 4"
              strokeWidth={1}
              label={{ value: 'Current', position: 'right', fontSize: 10, fill: 'var(--app-danger)' }}
            />
          </AreaChart>
        </ResponsiveContainer>
        <div className="mt-3 flex flex-wrap items-center gap-4 text-[10px] text-ink-soft">
          <span className="flex items-center gap-1"><span className="h-0.5 w-4 bg-[var(--app-primary)]" /> Predicted Price</span>
          <span className="flex items-center gap-1"><span className="h-0.5 w-4 border-t-2 border-dashed border-[var(--app-info)]" /> Upper Bound</span>
          <span className="flex items-center gap-1"><span className="h-0.5 w-4 border-t-2 border-dashed border-[var(--app-accent)]" /> Lower Bound</span>
          <span className="flex items-center gap-1"><span className="h-0.5 w-4 border-t-2 border-dashed border-red-500" /> Current Price</span>
        </div>
      </GlassCard>

      {/* Potential gain card */}
      {fc.peakGain > 0 && (
        <GlassCard className="border-emerald-100 bg-emerald-50/30 p-5">
          <div className="flex items-center gap-3">
            <TrendingUp className="h-6 w-6 text-emerald-600" />
            <div>
              <p className="text-sm font-bold text-emerald-700">
                Potential +{fc.peakGain}% gain by holding until {fc.peakDay}
              </p>
              <p className="mt-0.5 text-xs text-emerald-600/70">
                From {fmtQtlPrice(data.currentPrice)} → {fmtQtlPrice(fc.peakPrice)}.
                On 10 quintals, that's an extra {fmtINR((fc.peakPrice - data.currentPrice) * 10)}.
              </p>
            </div>
          </div>
        </GlassCard>
      )}
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════
   TAB: CROP COMPARISON
   ═══════════════════════════════════════════════════════════════ */
function CompareTab({ currentCropId, allCrops }) {
  const [comparison, setComparison] = useState(null)
  const [loading, setLoading] = useState(true)

  // Compare with 8 top-traded crops + current crop
  const COMPARE_IDS = useMemo(() => {
    const defaults = ['soybean', 'wheat', 'rice', 'cotton', 'chickpea', 'onion', 'tomato', 'groundnut', 'sugarcane', 'turmeric']
    if (!defaults.includes(currentCropId)) defaults.unshift(currentCropId)
    return defaults.slice(0, 10)
  }, [currentCropId])

  useEffect(() => {
    setLoading(true)
    getCropPriceComparison(COMPARE_IDS)
      .then(setComparison)
      .catch(console.error)
      .finally(() => setLoading(false))
  }, [COMPARE_IDS])

  if (loading) return <PageLoader label="Comparing crop prices…" />
  if (!comparison?.length) return <p className="py-10 text-center text-sm text-ink-soft">No comparison data available.</p>

  // Normalize prices for radar chart (scale to 0-100)
  const maxPrice = Math.max(...comparison.map((c) => c.price))
  const radarData = comparison.map((c) => ({
    crop: c.name,
    price: Math.round((c.price / maxPrice) * 100),
    rawPrice: c.price,
  }))

  return (
    <div className="space-y-6">
      {/* Bar chart comparison */}
      <GlassCard className="p-5">
        <p className="mb-4 text-sm font-bold text-ink">Price Comparison — Top Crops (₹/quintal and ₹/kg)</p>
        <ResponsiveContainer width="100%" height={340}>
          <BarChart data={comparison}>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(191,226,198,0.12)" />
            <XAxis
              dataKey="name"
              tick={{ fontSize: 10, fill: 'var(--app-primary-dark)' }}
              axisLine={false}
              tickLine={false}
              interval={0}
              angle={-30}
              textAnchor="end"
              height={60}
            />
            <YAxis
              tick={{ fontSize: 11, fill: 'var(--app-primary-dark)' }}
              axisLine={false}
              tickLine={false}
              tickFormatter={(v) => `₹${fmt(v)}`}
            />
            <Tooltip
              contentStyle={{ borderRadius: 12, border: '1px solid rgba(191,226,198,0.2)', fontSize: 12 }}
              formatter={(value, name) => {
                if (name === 'price') return [fmtQtlPrice(value), 'Market Price']
                if (name === 'msp') return [value ? fmtQtlPrice(value) : 'No MSP', 'MSP']
                return [value, name]
              }}
            />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Bar dataKey="price" name="Market Price" radius={[6, 6, 0, 0]} barSize={28}>
              {comparison.map((entry) => (
                <Cell
                  key={entry.cropId}
                  fill={entry.cropId === currentCropId ? 'var(--app-primary)' : 'var(--app-info)'}
                />
              ))}
            </Bar>
            <Bar dataKey="msp" name="MSP" radius={[6, 6, 0, 0]} fill="var(--app-violet)" barSize={28} opacity={0.6} />
          </BarChart>
        </ResponsiveContainer>
      </GlassCard>

      {/* Premium analysis table */}
      <GlassCard className="overflow-hidden">
        <div className="border-b border-[var(--app-border)] px-5 py-3">
          <p className="text-sm font-bold text-ink">MSP Premium / Discount Analysis</p>
        </div>
        <div className="hidden border-b border-[var(--app-border)] bg-[var(--app-bg)] px-5 py-2 sm:grid sm:grid-cols-5 sm:gap-2">
          {['Crop', 'Market Price (qtl/kg)', 'MSP (qtl/kg)', 'Premium', 'Status'].map((h) => (
            <p key={h} className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">{h}</p>
          ))}
        </div>
        {comparison.map((c) => {
          const isCurrent = c.cropId === currentCropId
          return (
            <div
              key={c.cropId}
              className={`grid grid-cols-2 gap-2 border-b border-[var(--app-border)]/50 px-5 py-2.5 sm:grid-cols-5 ${isCurrent ? 'bg-emerald/5' : ''}`}
            >
              <p className={`text-xs ${isCurrent ? 'font-bold text-agri' : 'font-medium text-ink'}`}>
                {c.name} {isCurrent && '←'}
              </p>
              <p className="text-xs font-semibold text-ink">{fmtINR(c.price)}/qtl</p><p className="text-[10px] text-ink-soft">₹{(Number(c.price || 0) / 100).toFixed(2)}/kg</p>
              <div><p className="text-xs text-ink-soft">{c.msp ? `${fmtINR(c.msp)}/qtl` : '—'}</p>{c.msp && <p className="text-[10px] text-ink-soft">₹{(Number(c.msp) / 100).toFixed(2)}/kg</p>}</div>
              <p className={`text-xs font-semibold ${c.premium > 0 ? 'text-emerald-600' : c.premium < 0 ? 'text-red-500' : 'text-ink-soft'}`}>
                {c.premium != null ? `${c.premium > 0 ? '+' : ''}${c.premium}%` : '—'}
              </p>
              <p className="text-xs text-ink-soft">
                {c.premium == null ? 'No MSP' : c.premium > 0 ? '✅ Above MSP' : c.premium === 0 ? '⚖️ At MSP' : '⚠️ Below MSP'}
              </p>
            </div>
          )
        })}
      </GlassCard>

      {/* Diversification advice */}
      <div className="flex items-start gap-2.5 rounded-2xl bg-[var(--app-bg)] px-4 py-3 text-xs text-ink/70">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-ink-soft" />
        <span>
          <strong className="text-ink">Diversification Tip:</strong> Compare net returns (price × yield/acre)
          rather than just price/quintal. High-value spices earn more per quintal but yield less per acre.
          Consult your local KVK for district-specific crop economics.
        </span>
      </div>
    </div>
  )
}

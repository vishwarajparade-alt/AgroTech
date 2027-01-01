import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  ArrowRight,
  BookOpenText,
  BrainCircuit,
  Bug,
  CalendarCheck,
  Check,
  CloudSun,
  Droplets,
  FileBarChart,
  Info,
  Landmark,
  Layers,
  LineChart,
  Lock,
  MapPin,
  MessageCircle,
  RefreshCw,
  Sprout,
  Tractor,
  Wallet,
  Wheat,
} from 'lucide-react'
import SectionHeader from '../shared/SectionHeader.jsx'
import StatsCard from '../shared/StatsCard.jsx'
import ModuleCard from '../shared/ModuleCard.jsx'
import GlassCard from '../shared/GlassCard.jsx'
import ModeSwitcher from './ModeSwitcher.jsx'
import { MODULES } from '../../data/modules.js'
import { useAuth } from '../../context/AuthContext.jsx'
import { useLanguage } from '../../context/LanguageContext.jsx'
import { APP_MODES, useAppMode } from '../../context/AppModeContext.jsx'
import { t } from '../../data/translations.js'
import { getCurrentWeather, getForecast } from '../../services/weatherService.js'
import { getFarmDashboardSummary } from '../../services/farmerService.js'
import { getSeasonalPlanners, updateFarmingTask } from '../../services/seasonalService.js'
import { getDiseaseHistory } from '../../services/diseaseService.js'
import { getHarvestPlanners } from '../../services/harvestService.js'
import { getBudgetHistory } from '../../services/budgetService.js'
import { getFinancialDashboard } from '../../services/reportService.js'
import { getMarketWatchlist } from '../../services/marketService.js'
import { getSchemes } from '../../services/schemeService.js'

const DAILY_USE_SHORTCUTS = [
  {
    id: 'daily-chat',
    path: '/ai-chat',
    label: 'AgroTech Guide Chat',
    icon: MessageCircle,
    description: 'Ask everyday farming questions — crops, pests, fertilizers, irrigation, and schemes.',
  },
  {
    id: 'daily-weather',
    path: '/weather',
    label: 'Weather & Forecast',
    icon: CloudSun,
    description: 'Check local temperature, rainfall chances, wind, and spraying suitability.',
  },
  {
    id: 'daily-cultivation',
    path: '/cultivation-guide',
    label: 'Crop Cultivation Guide',
    icon: BookOpenText,
    description: 'Step-by-step sowing, fertilizer, and irrigation reference guides for Indian crops.',
  },
  {
    id: 'daily-disease',
    path: '/disease-detection',
    label: 'Disease & Pest Help',
    icon: Bug,
    description: 'Upload a crop leaf photo or describe symptoms for screening and preventive care.',
  },
  {
    id: 'daily-recommend',
    path: '/crop-recommendation',
    label: 'General Crop Advice',
    icon: Sprout,
    description: 'Explore suitable crops for soil type, season, and water availability.',
  },
  {
    id: 'daily-intelligence',
    path: '/crop-intelligence',
    label: 'Crop Intelligence',
    icon: BrainCircuit,
    description: 'Check crop water needs, nutrient basics, and general farming suitability.',
  },
  {
    id: 'daily-market',
    path: '/market-analysis',
    label: 'Market Prices & Mandis',
    icon: LineChart,
    description: 'Check mandi price references, units (₹/q vs ₹/kg), and selling options.',
  },
  {
    id: 'daily-schemes',
    path: '/government-schemes',
    label: 'Government Schemes',
    icon: Landmark,
    description: 'PM-KISAN, PMFBY, KCC, Soil Health Card, e-NAM, and verified subsidy info.',
  },
]

const MY_FARM_MODULE_IDS = [
  'profile',
  'crop-recommendation',
  'crop-intelligence',
  'budget-optimizer',
  'seasonal-planner',
  'disease-detection',
  'harvest-planner',
  'market-analysis',
  'market-timing',
  'reports',
  'chat',
]

function formatInr(val) {
  if (val == null || Number.isNaN(Number(val))) return '—'
  return `₹${Math.round(Number(val)).toLocaleString('en-IN')}`
}

export default function Overview() {
  const navigate = useNavigate()
  const { user } = useAuth()
  const { lang } = useLanguage()
  const { isDailyUse, setAppMode } = useAppMode()

  const [currentWeather, setCurrentWeather] = useState(null)
  const [rainProbability, setRainProbability] = useState(null)
  const [schemesPreview, setSchemesPreview] = useState([])

  const [farmSummary, setFarmSummary] = useState(null)
  const [seasonalSummary, setSeasonalSummary] = useState(null)
  const [recentHealthRecords, setRecentHealthRecords] = useState([])
  const [harvestSummary, setHarvestSummary] = useState(null)
  const [budgetHistory, setBudgetHistory] = useState(null)
  const [financialOverview, setFinancialOverview] = useState(null)
  const [marketWatchlist, setMarketWatchlist] = useState([])
  const [summaryAuthRequired, setSummaryAuthRequired] = useState(false)
  const [loadingSummary, setLoadingSummary] = useState(false)
  const [summaryError, setSummaryError] = useState('')

  const firstName = user?.name?.trim().split(/\s+/)[0] || (lang === 'mr' ? 'शेतकरी' : lang === 'hi' ? 'किसान' : 'Farmer')

  useEffect(() => {
    let active = true
    Promise.all([
      getCurrentWeather(user).catch(() => null),
      getForecast(user).catch(() => []),
      getSchemes().catch(() => []),
    ]).then(([cur, days, schemeList]) => {
      if (!active) return
      setCurrentWeather(cur)
      setRainProbability(Array.isArray(days) ? (days[0]?.rain ?? cur?.rainChance ?? null) : (cur?.rainChance ?? null))
      setSchemesPreview(Array.isArray(schemeList) ? schemeList.slice(0, 3) : [])
    })
    return () => {
      active = false
    }
  }, [user])

  const loadMyFarmData = useCallback(async () => {
    const hasToken = Boolean(typeof window !== 'undefined' && localStorage.getItem('agrotech_token'))
    if (isDailyUse) {
      setSummaryAuthRequired(false)
      setSummaryError('')
      setLoadingSummary(false)
      return
    }
    if (!user && !hasToken) {
      setFarmSummary(null)
      setSeasonalSummary(null)
      setRecentHealthRecords([])
      setHarvestSummary(null)
      setBudgetHistory(null)
      setFinancialOverview(null)
      setMarketWatchlist([])
      setSummaryAuthRequired(true)
      setSummaryError('')
      setLoadingSummary(false)
      return
    }

    setLoadingSummary(true)
    setSummaryAuthRequired(false)
    setSummaryError('')
    try {
      const [data, seasonal, health, harvest, budget, financial, market] = await Promise.all([
        getFarmDashboardSummary(),
        getSeasonalPlanners().catch(() => null),
        getDiseaseHistory({ limit: 4 }).catch(() => null),
        getHarvestPlanners().catch(() => null),
        getBudgetHistory().catch(() => null),
        getFinancialDashboard().catch(() => null),
        getMarketWatchlist(false).catch(() => null),
      ])
      setFarmSummary(data)
      setSeasonalSummary(seasonal)
      setRecentHealthRecords(Array.isArray(health?.records) ? health.records : [])
      setHarvestSummary(harvest)
      setBudgetHistory(budget)
      setFinancialOverview(financial)
      setMarketWatchlist(Array.isArray(market?.watchlist) ? market.watchlist : [])
      setSummaryAuthRequired(false)
    } catch (err) {
      const status = err?.response?.status
      if (status === 401 || status === 403) {
        setSummaryAuthRequired(true)
      } else {
        setSummaryError('Could not load saved farm data right now. Please try refreshing.')
      }
      setFarmSummary(null)
    } finally {
      setLoadingSummary(false)
    }
  }, [isDailyUse, user])

  useEffect(() => {
    loadMyFarmData()
  }, [loadMyFarmData])

  const handleQuickCompleteTask = async (taskId) => {
    try {
      const updated = await updateFarmingTask(taskId, { status: 'completed' })
      setSeasonalSummary((prev) => ({ ...prev, ...updated }))
    } catch {
      // Fall back to opening Seasonal Planner for confirmation if needed
    }
  }

  // ── DAILY USE VIEW ──
  if (isDailyUse) {
    const dailyTitle =
      lang === 'mr'
        ? `नमस्कार, ${firstName} — दैनंदिन शेती मार्गदर्शक`
        : lang === 'hi'
        ? `नमस्ते, ${firstName} — दैनिक कृषि मार्गदर्शक`
        : `AgroTech Guide — Daily Use`
    const dailyDesc =
      lang === 'mr'
        ? 'सामान्य शेती सल्ला, हवामान, पीक माहिती, रोग निदान, बाजारभाव व योजना — शेत प्रोफाईलशिवाय त्वरित वापरा.'
        : lang === 'hi'
        ? 'सामान्य कृषि सलाह, मौसम, फसल जानकारी, रोग पहचान, मंडी भाव और योजनाएं — बिना अधूरे प्रोफाइल की रुकावट के तुरंत उपयोग करें।'
        : 'Everyday farming guidance across weather, crops, pests, fertilizers, irrigation, market prices, and government schemes — ready even without a saved farm profile.'

    const dailyStats = [
      {
        icon: CloudSun,
        label: 'Local Weather',
        value: currentWeather?.temperature != null ? `${Math.round(currentWeather.temperature)}°C` : 'Set Location',
        tone: 'from-sky to-forest',
      },
      {
        icon: Droplets,
        label: t('overview.rainProbability', lang),
        value: rainProbability != null ? `${rainProbability}%` : '—',
        tone: 'from-sky to-emerald',
      },
      {
        icon: MessageCircle,
        label: 'AgroTech Guide',
        value: 'Ask Anytime',
        tone: 'from-emerald to-forest',
      },
      {
        icon: Landmark,
        label: 'Verified Schemes',
        value: `${schemesPreview.length > 0 ? '9+' : 'Catalog'} Listed`,
        tone: 'from-wheat to-earth',
      },
    ]

    return (
      <div data-testid="daily-use-overview">
        <ModeSwitcher variant="cards" className="mb-6" />

        <SectionHeader
          eyebrow={lang === 'mr' ? 'दैनंदिन वापर' : lang === 'hi' ? 'दैनिक उपयोग' : 'Daily Use · General Guidance'}
          title={dailyTitle}
          description={dailyDesc}
          action={
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => navigate('/ai-chat')}
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2.5 text-sm font-semibold text-white shadow-glow btn-primary"
              >
                Ask AgroTech Guide
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          }
        />

        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {dailyStats.map((s) => (
            <StatsCard key={s.label} {...s} />
          ))}
        </div>

        {/* Clear General Guidance vs Official Farm Record Boundary */}
        <GlassCard className="mt-6 flex flex-col gap-3 p-5 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald/10 text-agri">
              <Info className="h-5 w-5" />
            </span>
            <div>
              <p className="font-display text-sm font-bold text-ink">General Agricultural Information vs Personalized Farm Plans</p>
              <p className="mt-0.5 text-xs text-ink-soft">
                Questions asked in Daily Use give general farming guidance without modifying your saved crops, acreage, or budgets. Switch to <strong className="text-ink">My Farm</strong> for personalized tracking backed by your saved records.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => navigate('/weather')}
            className="shrink-0 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2 text-xs font-semibold text-ink hover:border-agri hover:text-agri"
          >
            {currentWeather?.location ? `Weather: ${currentWeather.location}` : 'Set Weather Location'}
          </button>
        </GlassCard>

        {/* Direct Access Everyday Modules */}
        <div className="mt-6">
          <p className="mb-4 text-xs font-bold uppercase tracking-wide text-ink-soft">
            Everyday Farming Tools
          </p>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {DAILY_USE_SHORTCUTS.map((m, i) => (
              <ModuleCard key={m.id} module={m} delay={i * 0.03} onClick={() => navigate(m.path)} />
            ))}
          </div>
        </div>

        {/* Reliable Government Schemes Snapshot */}
        {schemesPreview.length > 0 && (
          <GlassCard className="mt-6 p-6">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] pb-3">
              <div className="flex items-center gap-2.5">
                <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald/10 text-agri">
                  <Landmark className="h-4 w-4" />
                </span>
                <div>
                  <h3 className="font-display text-sm font-bold text-ink">Government Farming Schemes Reference</h3>
                  <p className="text-xs text-ink-soft">Central &amp; Maharashtra farmer welfare schemes with official portal links.</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => navigate('/government-schemes')}
                className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-1.5 text-xs font-semibold text-ink hover:border-agri hover:text-agri"
              >
                Explore All Schemes
              </button>
            </div>
            <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
              {schemesPreview.map((s) => (
                <div
                  key={s.id}
                  onClick={() => navigate('/government-schemes')}
                  className="cursor-pointer rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3.5 text-xs transition-colors hover:border-agri"
                >
                  <p className="text-[10px] font-bold uppercase tracking-wider text-agri">{s.category}</p>
                  <p className="mt-1 font-bold text-ink">{s.name}</p>
                  <p className="mt-1 line-clamp-2 text-[11px] text-ink-soft">{s.benefit}</p>
                </div>
              ))}
            </div>
          </GlassCard>
        )}
      </div>
    )
  }

  // ── MY FARM VIEW ──
  const totalAcresDisplay = farmSummary?.totalAcres != null ? `${farmSummary.totalAcres} ac` : '—'
  const cultivableDisplay = farmSummary?.cultivableAcres != null ? `${farmSummary.cultivableAcres} ac` : '—'
  const occupiedAcresDisplay = farmSummary ? `${farmSummary.occupiedAcres ?? 0} ac` : '—'
  const remainingAcresDisplay = farmSummary?.remainingAcres != null ? `${farmSummary.remainingAcres} ac` : '—'

  const quickStats = [
    {
      icon: Layers,
      label: 'Total Farm Land',
      value: totalAcresDisplay,
      trend: farmSummary?.cultivableAcres != null ? `Cultivable: ${cultivableDisplay}` : undefined,
      tone: 'from-emerald to-forest',
    },
    {
      icon: Sprout,
      label: 'Allocated Crops',
      value: occupiedAcresDisplay,
      trend: farmSummary?.utilizationPct != null ? `${farmSummary.utilizationPct}% used` : undefined,
      tone: 'from-wheat to-earth',
    },
    {
      icon: MapPin,
      label: 'Remaining Land',
      value: remainingAcresDisplay,
      trend: farmSummary?.nonCultivableAcres > 0 ? `Non-cultiv: ${farmSummary.nonCultivableAcres} ac` : undefined,
      tone: 'from-sky to-emerald',
    },
    {
      icon: Tractor,
      label: 'Active Crops & Status',
      value: farmSummary ? `${farmSummary.activeCropCount ?? 0} active` : '—',
      trend: farmSummary?.farmStatus || undefined,
      tone: 'from-sky to-forest',
    },
  ]

  const localizedGreeting = lang === 'mr'
    ? `नमस्कार, ${firstName} — माझे शेत 🌾`
    : lang === 'hi'
    ? `नमस्ते, ${firstName} — मेरा खेत 🌾`
    : `My Farm Workspace — ${firstName}`

  const localizedDescription = lang === 'mr'
    ? 'तुमच्या नोंदवलेल्या जमिनी, पिके, कामे, बजेट, कापणी व नफा-तोट्याचा अचूक आढावा.'
    : lang === 'hi'
    ? 'आपकी सहेजी गई भूमि, फसलों, कार्यों, बजट, कटाई और लाभ-हानि का वास्तविक विवरण।'
    : 'Connected farm management built exclusively from your saved acreage, crops, tasks, budgets, health logs, and sales.'

  const allocations = Array.isArray(farmSummary?.allocations) ? farmSummary.allocations : []
  const plots = Array.isArray(farmSummary?.plots) ? farmSummary.plots : []
  const locationInfo = farmSummary?.location || {}
  const soilAndWater = farmSummary?.soilAndWater || {}
  const utilizationPct = Math.min(100, Math.max(0, Number(farmSummary?.utilizationPct ?? 0)))

  const budgetSum = farmSummary?.budgetSummary || {}
  const activeBudgetPlan = budgetHistory?.activePlan || null
  const finOv = financialOverview?.overview || {}
  const recordedExpenses = finOv.total_farming_expenses ?? farmSummary?.financialSummary?.actualExpensesTotal ?? null
  const recordedSalesRev = finOv.total_gross_revenue ?? farmSummary?.financialSummary?.totalGrossRevenue ?? null
  const recordedNetPl = finOv.net_profit_loss ?? farmSummary?.financialSummary?.netProfitLoss ?? null
  const salesCount = finOv.total_actual_sales_count ?? farmSummary?.financialSummary?.salesCount ?? 0

  const myFarmModules = MY_FARM_MODULE_IDS.map((id) => MODULES[id]).filter(Boolean)

  return (
    <div data-testid="my-farm-overview">
      <ModeSwitcher variant="cards" className="mb-6" />

      <SectionHeader
        eyebrow={lang === 'mr' ? 'माझे शेत व्यवस्थापन' : lang === 'hi' ? 'मेरा खेत प्रबंधन' : 'My Farm · Connected Workspace'}
        title={localizedGreeting}
        description={localizedDescription}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => navigate('/ai-chat')}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2.5 text-sm font-semibold text-white shadow-glow btn-primary"
            >
              Farm AI Assistant
              <ArrowRight className="h-4 w-4" />
            </button>
          </div>
        }
      />

      {summaryAuthRequired ? (
        <GlassCard className="mt-6 flex flex-col items-start justify-between gap-4 p-6 sm:flex-row sm:items-center">
          <div className="flex items-start gap-3">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-emerald/10 text-agri">
              <Lock className="h-5 w-5" />
            </span>
            <div>
              <p className="font-display text-sm font-bold text-ink">Sign in to open your My Farm workspace</p>
              <p className="mt-0.5 text-xs text-ink-soft">
                Connect your authenticated farmer account to manage saved land, crop allocations, budgets, seasonal tasks, and financial records. Or switch to Daily Use for general farming help right away.
              </p>
            </div>
          </div>
          <div className="flex shrink-0 gap-2">
            <button
              type="button"
              onClick={() => setAppMode(APP_MODES.DAILY_USE)}
              className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2 text-xs font-semibold text-ink"
            >
              Use Daily Guide
            </button>
            <button
              type="button"
              onClick={() => navigate('/login', { state: { from: { pathname: '/dashboard' } } })}
              className="rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white shadow-glow"
            >
              Log In
            </button>
          </div>
        </GlassCard>
      ) : summaryError ? (
        <GlassCard className="mt-6 flex flex-col items-start justify-between gap-4 p-6 sm:flex-row sm:items-center">
          <div className="flex items-start gap-3">
            <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
            <div>
              <p className="font-display text-sm font-bold text-ink">Could Not Load Farm Records</p>
              <p className="mt-0.5 text-xs text-ink-soft">{summaryError}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={loadMyFarmData}
            className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Retry
          </button>
        </GlassCard>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {quickStats.map((s) => (
              <StatsCard key={s.label} {...s} />
            ))}
          </div>

          {/* Land & Crop-Wise Acreage + Soil/Location */}
          <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3">
            <GlassCard className="p-6 lg:col-span-2">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] pb-3">
                <div>
                  <h3 className="font-display text-sm font-bold text-ink">Farm Land &amp; Crop-Wise Acreage</h3>
                  <p className="text-xs text-ink-soft">
                    {loadingSummary
                      ? 'Loading saved farm summary…'
                      : farmSummary
                      ? `${farmSummary.plotCount ?? 0} plots · ${farmSummary.activeCropCount ?? 0} active/planned of ${farmSummary.totalCropCount ?? 0} saved crops`
                      : 'Add your land and crops in Farm Profile.'}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => navigate('/profile')}
                  className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-1.5 text-xs font-semibold text-ink hover:border-emerald/40 hover:text-agri"
                >
                  Manage Land &amp; Crops
                </button>
              </div>

              {farmSummary?.totalAcres != null ? (
                <div className="mt-4">
                  <div className="mb-1.5 flex flex-wrap justify-between gap-2 text-xs font-semibold text-ink-soft">
                    <span>
                      Cultivable: {farmSummary.cultivableAcres ?? farmSummary.totalAcres} ac
                      {farmSummary.nonCultivableAcres > 0 ? ` · Non-Cultivable: ${farmSummary.nonCultivableAcres} ac` : ''}
                    </span>
                    <span>
                      Allocated: {farmSummary.occupiedAcres ?? 0} ac · Remaining: {farmSummary.remainingAcres ?? 0} ac ({utilizationPct}%)
                    </span>
                  </div>
                  <div className="h-2.5 w-full overflow-hidden rounded-full bg-black/10 dark:bg-white/10">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-emerald to-forest transition-all duration-300"
                      style={{ width: `${utilizationPct}%` }}
                    />
                  </div>
                </div>
              ) : (
                <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-4 text-xs text-ink-soft">
                  Total and cultivable farm acreage not configured yet. Open Farm Profile to enter your land details.
                </div>
              )}

              <div className="mt-4 space-y-2.5">
                {allocations.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-[var(--app-border)] p-4 text-center text-xs text-ink-soft">
                    No crop allocations saved yet. Add crops in Farm Profile or confirm a Crop Recommendation plan.
                  </div>
                ) : (
                  allocations.map((alloc) => (
                    <div
                      key={alloc.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-4 py-3"
                    >
                      <div>
                        <p className="text-xs font-bold text-ink">
                          {alloc.cropName}
                          {alloc.variety ? ` (${alloc.variety})` : ''}
                          {alloc.plotName ? ` · ${alloc.plotName}` : ''}
                        </p>
                        <p className="text-[11px] text-ink-soft">
                          {[
                            alloc.currentGrowthStage && `Stage: ${alloc.currentGrowthStage}`,
                            (alloc.sowingDate || alloc.plantingDate) && `Sown: ${alloc.sowingDate || alloc.plantingDate}`,
                            alloc.expectedHarvestDate && `Harvest: ${alloc.expectedHarvestDate}`,
                            (alloc.irrigationMethod || alloc.irrigationInfo) && `Irrigation: ${alloc.irrigationMethod || alloc.irrigationInfo}`,
                          ]
                            .filter(Boolean)
                            .join(' · ') || 'Saved crop allocation'}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="rounded-full bg-emerald/10 px-2.5 py-0.5 text-xs font-bold text-agri">
                          {alloc.allocatedAcres} ac
                        </span>
                        <span className="rounded-full border border-[var(--app-border)] px-2 py-0.5 text-[10px] font-bold uppercase text-ink-soft">
                          {alloc.cropStatus}
                        </span>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </GlassCard>

            {/* Soil, Irrigation & Plots Card */}
            <GlassCard className="p-6 lg:col-span-1">
              <div className="flex items-center gap-2 border-b border-[var(--app-border)] pb-3">
                <Droplets className="h-4 w-4 text-agri" />
                <h3 className="font-display text-sm font-bold text-ink">Soil, Water &amp; Location</h3>
              </div>
              <div className="mt-4 space-y-2.5 text-xs">
                <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2.5">
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-soft">Location</p>
                  <p className="mt-0.5 font-semibold text-ink">
                    {[locationInfo.village, locationInfo.taluka, locationInfo.district, locationInfo.state, locationInfo.country]
                      .filter(Boolean)
                      .join(', ') || 'Not specified'}
                  </p>
                </div>
                <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2.5">
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-soft">Soil &amp; Water</p>
                  <p className="mt-0.5 font-semibold text-ink">
                    {soilAndWater.soilType || 'Soil not set'} · {soilAndWater.waterAvailability || 'Water not set'}
                  </p>
                  {(soilAndWater.waterSource || soilAndWater.irrigationFacilities) && (
                    <p className="mt-0.5 text-[11px] text-ink-soft">
                      {[soilAndWater.waterSource, soilAndWater.irrigationFacilities].filter(Boolean).join(' · ')}
                    </p>
                  )}
                </div>
                <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2.5">
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-soft">
                    Farm Plots ({plots.length})
                  </p>
                  {plots.length === 0 ? (
                    <p className="mt-0.5 text-ink-soft">No individual plots defined yet.</p>
                  ) : (
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {plots.map((p) => (
                        <span
                          key={p.id}
                          className="rounded-lg bg-emerald/10 px-2 py-0.5 text-[11px] font-semibold text-agri"
                        >
                          {p.plotName}: {p.acres} ac
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </GlassCard>
          </div>

          {/* Budget & Actual Financial Summary (strictly real records when present) */}
          <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
            <GlassCard className="p-6">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] pb-3">
                <div className="flex items-center gap-2.5">
                  <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald/10 text-agri">
                    <Wallet className="h-4 w-4" />
                  </span>
                  <div>
                    <h3 className="font-display text-sm font-bold text-ink">Budget Summary</h3>
                    <p className="text-xs text-ink-soft">
                      {budgetSum.hasPlan || activeBudgetPlan
                        ? `Saved plan · ${budgetSum.revisionsCount ?? budgetHistory?.revisions?.length ?? 0} revision(s)`
                        : 'No saved crop budget plan yet'}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => navigate('/budget')}
                  className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-1.5 text-xs font-semibold text-ink hover:border-agri hover:text-agri"
                >
                  Open Budget Optimizer
                </button>
              </div>
              {budgetSum.hasPlan || activeBudgetPlan ? (
                <div className="mt-4 grid grid-cols-2 gap-3 text-xs">
                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3">
                    <p className="text-[10px] font-semibold uppercase text-ink-soft">Planned Investment (Est.)</p>
                    <p className="mt-1 font-display text-lg font-bold text-ink">
                      {formatInr(activeBudgetPlan?.calculated?.total_farm_investment ?? budgetSum.estimatedInvestment)}
                    </p>
                  </div>
                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3">
                    <p className="text-[10px] font-semibold uppercase text-ink-soft">Actual Recorded Spend</p>
                    <p className="mt-1 font-display text-lg font-bold text-agri">
                      {recordedExpenses != null ? formatInr(recordedExpenses) : 'None logged'}
                    </p>
                  </div>
                </div>
              ) : (
                <p className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-4 text-center text-xs text-ink-soft">
                  Create and confirm a crop-wise budget in Budget Optimizer to track planned vs actual spend.
                </p>
              )}
            </GlassCard>

            <GlassCard className="p-6">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] pb-3">
                <div className="flex items-center gap-2.5">
                  <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald/10 text-agri">
                    <FileBarChart className="h-4 w-4" />
                  </span>
                  <div>
                    <h3 className="font-display text-sm font-bold text-ink">Financial Sales &amp; Profit Summary</h3>
                    <p className="text-xs text-ink-soft">
                      {salesCount > 0 || recordedExpenses != null
                        ? `${salesCount} sale record(s) · Real transaction totals only`
                        : 'Shown only when actual expenses or crop sales are recorded'}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => navigate('/reports')}
                  className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-1.5 text-xs font-semibold text-ink hover:border-agri hover:text-agri"
                >
                  Open Financial Reports
                </button>
              </div>
              {salesCount > 0 || recordedExpenses != null ? (
                <div className="mt-4 grid grid-cols-3 gap-2.5 text-xs">
                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3">
                    <p className="text-[10px] font-semibold uppercase text-ink-soft">Recorded Sales</p>
                    <p className="mt-1 font-display text-base font-bold text-ink">
                      {recordedSalesRev != null ? formatInr(recordedSalesRev) : 'None'}
                    </p>
                  </div>
                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3">
                    <p className="text-[10px] font-semibold uppercase text-ink-soft">Farming Spend</p>
                    <p className="mt-1 font-display text-base font-bold text-ink">
                      {recordedExpenses != null ? formatInr(recordedExpenses) : 'None'}
                    </p>
                  </div>
                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3">
                    <p className="text-[10px] font-semibold uppercase text-ink-soft">Net Profit/Loss</p>
                    <p className={`mt-1 font-display text-base font-bold ${recordedNetPl == null ? 'text-ink-soft' : recordedNetPl >= 0 ? 'text-agri' : 'text-danger'}`}>
                      {recordedNetPl != null ? formatInr(recordedNetPl) : 'Incomplete'}
                    </p>
                  </div>
                </div>
              ) : (
                <p className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-4 text-center text-xs text-ink-soft">
                  No actual expenses or crop sales recorded yet. Log actual sales in Financial Reports to calculate real profit or loss.
                </p>
              )}
            </GlassCard>
          </div>
        </>
      )}

      {/* Session 5 Seasonal Planners & Daily Farming Tasks Section */}
      {!summaryAuthRequired && (
        <GlassCard className="mt-6 p-6">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] pb-3">
            <div className="flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald/10 text-agri">
                <CalendarCheck className="h-4 w-4" />
              </span>
              <div>
                <h3 className="font-display text-sm font-bold text-ink">Seasonal Planners &amp; Daily Farming Tasks</h3>
                <p className="text-xs text-ink-soft">
                  {seasonalSummary
                    ? `${seasonalSummary.counts?.active_planners ?? 0} active plans · ${seasonalSummary.counts?.today ?? 0} due today · ${seasonalSummary.counts?.overdue ?? 0} overdue · ${seasonalSummary.counts?.upcoming ?? 0} upcoming · ${seasonalSummary.counts?.completed ?? 0} completed`
                    : 'Track daily crop stages, tasks, and next milestones.'}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => navigate('/seasonal-planner')}
              className="rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-1.5 text-xs font-semibold text-white shadow-sm"
            >
              Open Seasonal Planner
            </button>
          </div>

          {!seasonalSummary || !(seasonalSummary.planners?.length) ? (
            <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-4 text-center text-xs text-ink-soft">
              No active seasonal planners initialized yet. Open Seasonal Planner to create a crop-specific lifecycle schedule from your farm allocations.
            </div>
          ) : (
            <div className="mt-4 grid grid-cols-1 gap-5 lg:grid-cols-2">
              <div className="space-y-2.5">
                <p className="text-xs font-bold uppercase tracking-wider text-ink-soft">Today &amp; Overdue Action Tasks</p>
                {[...(seasonalSummary.overdue_tasks || []), ...(seasonalSummary.today_tasks || [])].length === 0 ? (
                  <p className="rounded-xl bg-[var(--app-surface)] p-3 text-xs text-ink-soft">
                    All today &amp; overdue tasks are clear. {seasonalSummary.counts?.upcoming ?? 0} upcoming task(s) scheduled.
                  </p>
                ) : (
                  [...(seasonalSummary.overdue_tasks || []), ...(seasonalSummary.today_tasks || [])]
                    .slice(0, 4)
                    .map((task) => {
                      const isOverdue = (seasonalSummary.overdue_tasks || []).some((o) => o.id === task.id)
                      return (
                        <div
                          key={task.id}
                          className="flex items-center justify-between gap-3 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2.5 text-xs"
                        >
                          <div className="min-w-0">
                            <p className="truncate font-bold text-ink">{task.title}</p>
                            <p className="text-[11px] text-ink-soft">
                              {task.crop_name}
                              {task.plot_name ? ` · ${task.plot_name}` : ''} · {task.growth_stage} ·{' '}
                              <span className={isOverdue ? 'font-bold text-danger' : 'text-agri'}>
                                {isOverdue ? `Overdue (${task.recommended_date})` : 'Due Today'}
                              </span>
                            </p>
                          </div>
                          <button
                            type="button"
                            onClick={() => handleQuickCompleteTask(task.id)}
                            className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-emerald/15 px-2.5 py-1.5 text-[11px] font-semibold text-agri hover:bg-emerald/25"
                          >
                            <Check className="h-3 w-3" /> Done
                          </button>
                        </div>
                      )
                    })
                )}
              </div>

              <div className="space-y-2.5">
                <p className="text-xs font-bold uppercase tracking-wider text-ink-soft">Crop Progress &amp; Next Milestones</p>
                {(seasonalSummary.crop_progress || []).map((cp) => (
                  <div
                    key={cp.allocation_id}
                    className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between font-bold text-ink">
                      <span>
                        {cp.crop_name}
                        {cp.plot_name ? ` · ${cp.plot_name}` : ''}
                      </span>
                      <span className="text-agri">
                        {cp.completed_count}/{cp.total_count} ({cp.progress_pct}%)
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-ink-soft">
                      Stage: {cp.current_growth_stage}
                      {cp.next_milestone ? ` · Next: ${cp.next_milestone.title} (${cp.next_milestone.recommended_date})` : ''}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </GlassCard>
      )}

      {/* Session 6 Crop Health Assessments & Disease History */}
      {!summaryAuthRequired && (
        <GlassCard className="mt-6 p-6">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] pb-3">
            <div className="flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald/10 text-agri">
                <Bug className="h-4 w-4" />
              </span>
              <div>
                <h3 className="font-display text-sm font-bold text-ink">Crop Health Assessments &amp; Disease Alerts</h3>
                <p className="text-xs text-ink-soft">
                  {recentHealthRecords.length > 0
                    ? `${recentHealthRecords.length} recent assessment(s) linked to your farm crops and plots.`
                    : 'Scan crop images or describe symptoms to log plant health assessments.'}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => navigate('/disease-detection')}
              className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-4 py-1.5 text-xs font-semibold text-ink hover:border-emerald/40 hover:text-agri"
            >
              Open Disease Lab
            </button>
          </div>

          {recentHealthRecords.length === 0 ? (
            <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-4 text-center text-xs text-ink-soft">
              No crop disease screenings saved yet. Use Disease Detection or attach a leaf photo in AI Chat.
            </div>
          ) : (
            <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
              {recentHealthRecords.slice(0, 4).map((rec) => (
                <div
                  key={rec.id}
                  className="flex items-center justify-between gap-3 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2.5 text-xs"
                >
                  <div className="min-w-0">
                    <p className="truncate font-bold text-ink">{rec.disease}</p>
                    <p className="text-[11px] text-ink-soft">
                      {rec.crop || 'Crop'}
                      {rec.plot_name ? ` · ${rec.plot_name}` : ''}
                      {rec.confidence != null ? ` · ${rec.confidence}% est.` : ''}
                      {rec.diagnosis_date ? ` · ${String(rec.diagnosis_date).slice(0, 10)}` : ''}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => navigate('/ai-chat', { state: { diseaseRecordId: rec.id, allocationId: rec.allocation_id, plotId: rec.plot_id, healthContext: rec } })}
                    className="shrink-0 rounded-lg bg-emerald/15 px-2.5 py-1 text-[11px] font-semibold text-agri hover:bg-emerald/25"
                  >
                    Ask AI
                  </button>
                </div>
              ))}
            </div>
          )}
        </GlassCard>
      )}

      {/* Session 7 Harvest Readiness & Production Summary */}
      {!summaryAuthRequired && (
        <GlassCard className="mt-6 p-6">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] pb-3">
            <div className="flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald/10 text-agri">
                <Wheat className="h-4 w-4" />
              </span>
              <div>
                <h3 className="font-display text-sm font-bold text-ink">Harvest Schedules &amp; Production</h3>
                <p className="text-xs text-ink-soft">
                  {harvestSummary
                    ? `${harvestSummary.counts?.active_planners ?? 0} crop planner(s) · ${harvestSummary.counts?.ready_or_approaching ?? 0} approaching/ready · Actual logged: ${harvestSummary.production_summary?.total_actual_quintals ?? 0} q`
                    : 'Track expected harvest windows, plot yield projections, and actual harvest rounds.'}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => navigate('/harvest-planner')}
              className="rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-1.5 text-xs font-semibold text-white shadow-sm"
            >
              Open Harvest Planner
            </button>
          </div>

          {!harvestSummary || !(harvestSummary.planners?.length) ? (
            <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-4 text-center text-xs text-ink-soft">
              No crop harvest planners yet. Add active crop allocations in Farm Profile to compute expected harvest windows &amp; production.
            </div>
          ) : (
            <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
              {(harvestSummary.planners || []).slice(0, 4).map((hp) => (
                <div
                  key={hp.allocation_id}
                  className="flex items-center justify-between gap-3 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2.5 text-xs"
                >
                  <div className="min-w-0">
                    <p className="truncate font-bold text-ink">
                      {hp.crop_name}{hp.plot_name ? ` · ${hp.plot_name}` : ''}
                    </p>
                    <p className="text-[11px] text-ink-soft">
                      {hp.readiness?.label}
                      {hp.harvest_window?.expected_window_start ? ` · Est: ${hp.harvest_window.expected_window_start}` : ''}
                    </p>
                  </div>
                  <span className="shrink-0 rounded-lg bg-emerald/10 px-2.5 py-1 text-[11px] font-bold text-agri">
                    {hp.expected_production?.total_expected_quintals?.mid != null
                      ? `~${hp.expected_production.total_expected_quintals.mid} q`
                      : 'Needs est.'}
                  </span>
                </div>
              ))}
            </div>
          )}
        </GlassCard>
      )}

      {user && (
        <GlassCard className="mt-6 flex flex-col justify-between gap-4 p-5 sm:flex-row sm:items-center">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <p className="font-display text-base font-bold text-ink">Market Intelligence &amp; Selling Windows</p>
              <span className="rounded-full bg-emerald/10 px-2.5 py-0.5 text-[11px] font-bold text-agri">
                {marketWatchlist.length} Watchlist {marketWatchlist.length === 1 ? 'Item' : 'Items'}
              </span>
            </div>
            <p className="mt-1 text-xs text-ink-soft">
              Check live AGMARKNET mandi quotes, convert ₹/quintal, ₹/kg &amp; ₹/tonne, and compare selling windows.
            </p>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            <button
              type="button"
              onClick={() => navigate('/market-timing')}
              className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2 text-xs font-semibold text-ink hover:border-agri hover:text-agri"
            >
              Market Timing
            </button>
            <button
              type="button"
              onClick={() => navigate('/market-analysis')}
              className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white shadow-sm"
            >
              Market Analysis <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </GlassCard>
      )}

      {/* Direct My Farm Modules Grid */}
      <div className="mt-8">
        <p className="mb-4 text-xs font-bold uppercase tracking-wide text-ink-soft">
          My Farm Modules
        </p>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-4">
          {myFarmModules.map((m, i) => (
            <ModuleCard key={m.id} module={m} delay={i * 0.03} onClick={() => navigate(m.path)} />
          ))}
        </div>
      </div>
    </div>
  )
}

import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid,
} from 'recharts'
import {
  AlertTriangle,
  ArrowRight,
  Bell,
  BookmarkPlus,
  Calculator,
  CheckCircle2,
  ExternalLink,
  Info,
  MapPin,
  RefreshCw,
  Scale,
  Search,
  Sparkles,
  Store,
  Trash2,
  TrendingUp,
  Wheat,
} from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import StatsCard from '../../components/shared/StatsCard.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import MandiMapPanel from '../../components/dashboard/MandiMapPanel.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { APP_MODES, useAppMode } from '../../context/AppModeContext.jsx'
import { getHarvestRecords } from '../../services/harvestService.js'
import {
  compareMandisApi,
  convertPriceClient,
  deleteMarketWatchlistItem,
  fetchFarmerMarketOverview,
  fetchMandiRouteApi,
  fetchMarketCrops,
  fetchMarketPrices,
  fetchMarketTrends,
  fetchNearbyMandis,
  fetchSellingDecisionApi,
  getMarketWatchlist,
  saveMarketWatchlistItem,
} from '../../services/marketService.js'

const UNIT_OPTIONS = [
  { id: 'quintal', label: '₹ / Quintal (100 kg)' },
  { id: 'kg', label: '₹ / kg' },
  { id: 'tonne', label: '₹ / Tonne (1,000 kg)' },
]

function formatINR(value) {
  if (value == null || !Number.isFinite(Number(value))) return '—'
  return `₹${Number(value).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`
}

function FreshnessBadge({ freshness }) {
  if (!freshness) return null
  const status = freshness.status
  const cls =
    status === 'current' || status === 'recent'
      ? 'bg-emerald/10 text-agri border-emerald/25'
      : status === 'aged'
        ? 'bg-amber-50 text-amber-800 border-amber-200'
        : 'bg-slate-100 text-slate-700 border-slate-200'
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold ${cls}`}>
      {freshness.label || 'Date unknown'}
    </span>
  )
}

export default function MarketAnalysisPage() {
  const { user } = useAuth()
  const { appMode, isDailyUse, setAppMode } = useAppMode()
  const navigate = useNavigate()

  const [crops, setCrops] = useState([])
  const [selectedCommodity, setSelectedCommodity] = useState('')
  const [cropSearch, setCropSearch] = useState('')
  const [displayUnit, setDisplayUnit] = useState('quintal')
  const [selectedVariety, setSelectedVariety] = useState('')
  const [selectedMarket, setSelectedMarket] = useState('')
  const [mandiSort, setMandiSort] = useState('distance')
  const [selectedMandiKey, setSelectedMandiKey] = useState('')
  const [routeResult, setRouteResult] = useState(null)
  const [routeLoading, setRouteLoading] = useState(false)

  // Confirmed non-precise location state (never GPS coordinates)
  const [stateFilter, setStateFilter] = useState(user?.state || '')
  const [districtFilter, setDistrictFilter] = useState(user?.district || '')
  const initialPerm = user?.locationPermissionStatus || user?.locationPermission
  const [locationConfirmed, setLocationConfirmed] = useState(
    initialPerm && !['denied', 'unavailable'].includes(String(initialPerm).toLowerCase()) ? true : null
  )

  const [initialLoading, setInitialLoading] = useState(true)
  const [priceLoading, setPriceLoading] = useState(false)
  const [priceData, setPriceData] = useState(null)
  const [mandiData, setMandiData] = useState(null)
  const [trendData, setTrendData] = useState(null)
  const [farmOverview, setFarmOverview] = useState(null)
  const [timingDecision, setTimingDecision] = useState(null)
  const [loadError, setLoadError] = useState('')

  // Harvest records (Session 8 integration, read-only, My Farm only)
  const [harvestRecords, setHarvestRecords] = useState([])
  const [selectedHarvestId, setSelectedHarvestId] = useState('')

  // Mandi Comparison & Expense Inputs (farmer-entered only)
  const [manualQuantity, setManualQuantity] = useState('')
  const [quantityUnit, setQuantityUnit] = useState('quintal')
  const [transportCost, setTransportCost] = useState('')
  const [commissionPct, setCommissionPct] = useState('')
  const [marketFeePct, setMarketFeePct] = useState('')
  const [otherExpenses, setOtherExpenses] = useState('')
  const [perMandiTransport, setPerMandiTransport] = useState({})
  const [comparing, setComparing] = useState(false)
  const [compareResult, setCompareResult] = useState(null)
  const [compareError, setCompareError] = useState('')

  // Watchlist state
  const [watchlist, setWatchlist] = useState([])
  const [watchlistNote, setWatchlistNote] = useState('')
  const [watchlistLoading, setWatchlistLoading] = useState(false)
  const [watchTargetPrice, setWatchTargetPrice] = useState('')
  const [watchMarketFilter, setWatchMarketFilter] = useState('')
  const [watchNotesInput, setWatchNotesInput] = useState('')
  const [watchMsg, setWatchMsg] = useState('')

  // Active tab/section helper for smooth mobile + desktop view
  const [activeTab, setActiveTab] = useState('prices')

  // Bootstrap crops, harvest records, multi-crop overview, and watchlist cleanly
  useEffect(() => {
    let active = true
    async function bootstrap() {
      setInitialLoading(true)
      const allowPrivate = Boolean(user && !isDailyUse)
      if (!allowPrivate) {
        setHarvestRecords([])
        setWatchlist([])
        setFarmOverview(null)
        setSelectedHarvestId('')
        setCompareResult(null)
      }
      try {
        const [cropsRes, harvestRes, watchRes, overviewRes] = await Promise.allSettled([
          fetchMarketCrops(appMode),
          allowPrivate ? getHarvestRecords({ mode: appMode }) : Promise.resolve({ records: [] }),
          allowPrivate ? getMarketWatchlist(false, appMode) : Promise.resolve({ watchlist: [], alert_delivery_note: '' }),
          allowPrivate
            ? fetchFarmerMarketOverview({ state: stateFilter || null, district: districtFilter || null, unit: displayUnit, mode: appMode })
            : Promise.resolve(null),
        ])
        if (!active) return

        const cropList = cropsRes.status === 'fulfilled' ? (cropsRes.value?.crops || []) : []
        setCrops(cropList)
        const preferred =
          (allowPrivate && cropList.find((c) => c.has_harvest_record)) ||
          (allowPrivate && cropList.find((c) => c.on_farmer_farm)) ||
          cropList.find((c) => c.name?.toLowerCase().includes('soybean')) ||
          cropList[0]
        if (preferred?.name) {
          setSelectedCommodity(preferred.name)
        } else if (allowPrivate && user?.currentCrop) {
          setSelectedCommodity(user.currentCrop)
        } else {
          setSelectedCommodity('Soybean')
        }

        if (allowPrivate && harvestRes.status === 'fulfilled') {
          setHarvestRecords(harvestRes.value?.records || [])
        }
        if (allowPrivate && watchRes.status === 'fulfilled') {
          setWatchlist(watchRes.value?.watchlist || [])
          setWatchlistNote(watchRes.value?.alert_delivery_note || '')
        }
        if (allowPrivate && overviewRes.status === 'fulfilled' && overviewRes.value) {
          setFarmOverview(overviewRes.value)
        }
      } finally {
        if (active) setInitialLoading(false)
      }
    }
    bootstrap()
    return () => { active = false }
  }, [user, isDailyUse, appMode])

  const loadMarketIntelligence = useCallback(async (commodityName) => {
    if (!commodityName) return
    setPriceLoading(true)
    setLoadError('')
    setCompareResult(null)
    try {
      const [pricesRes, mandisRes, trendsRes, decisionRes] = await Promise.allSettled([
        fetchMarketPrices({
          commodity: commodityName,
          variety: selectedVariety || null,
          state: stateFilter || null,
          district: districtFilter || null,
          market: selectedMarket || null,
          unit: displayUnit,
        }),
        fetchNearbyMandis({
          commodity: commodityName,
          state: stateFilter || null,
          district: districtFilter || null,
          locationConfirmed: isDailyUse ? false : locationConfirmed,
          unit: displayUnit,
          includeDistance: !isDailyUse,
          sortBy: mandiSort,
          mode: appMode,
        }),
        fetchMarketTrends({
          commodity: commodityName,
          state: stateFilter || null,
          district: districtFilter || null,
          market: selectedMarket || null,
        }),
        fetchSellingDecisionApi({
          commodity: commodityName,
          state: stateFilter || null,
          district: districtFilter || null,
          market: selectedMarket || null,
          harvestRecordId: !isDailyUse ? (selectedHarvestId || null) : null,
          transportCost: transportCost !== '' ? Number(transportCost) : null,
          mode: appMode,
        }),
      ])
      setPriceData(pricesRes.status === 'fulfilled' ? pricesRes.value : null)
      setMandiData(mandisRes.status === 'fulfilled' ? mandisRes.value : null)
      setTrendData(trendsRes.status === 'fulfilled' ? trendsRes.value : null)
      setTimingDecision(decisionRes.status === 'fulfilled' ? decisionRes.value : null)

      const firstErr = [pricesRes, mandisRes, trendsRes].find((r) => r.status === 'rejected')?.reason
      if (firstErr) {
        setLoadError(firstErr?.response?.data?.detail || firstErr?.message || 'Unable to load some live market intelligence sections right now.')
      }
    } catch (err) {
      setLoadError(err?.response?.data?.detail || err?.message || 'Unable to load market intelligence right now.')
    } finally {
      setPriceLoading(false)
    }
  }, [appMode, displayUnit, districtFilter, isDailyUse, locationConfirmed, mandiSort, selectedHarvestId, selectedMarket, selectedVariety, stateFilter, transportCost])

  useEffect(() => {
    if (selectedCommodity && !initialLoading) {
      loadMarketIntelligence(selectedCommodity)
    }
  }, [selectedCommodity, initialLoading, loadMarketIntelligence])

  const filteredCrops = useMemo(() => {
    const q = cropSearch.trim().toLowerCase()
    if (!q) return crops
    return crops.filter(
      (c) =>
        (c.name || '').toLowerCase().includes(q) ||
        (c.local_names || '').toLowerCase().includes(q) ||
        (c.category || '').toLowerCase().includes(q)
    )
  }, [crops, cropSearch])

  const records = useMemo(() => priceData?.records || [], [priceData])
  const mandisList = useMemo(() => mandiData?.mandis || [], [mandiData])
  const availableMarkets = useMemo(() => {
    const names = new Set()
    for (const r of records) {
      if (r.market) names.add(r.market)
    }
    for (const m of mandisList) {
      if (m.market) names.add(m.market)
    }
    if (selectedMarket) names.add(selectedMarket)
    return Array.from(names).sort()
  }, [records, mandisList, selectedMarket])

  const selectedHarvestRecord = useMemo(
    () => harvestRecords.find((r) => String(r.id) === String(selectedHarvestId)) || null,
    [harvestRecords, selectedHarvestId]
  )

  const highestQuotedModal = useMemo(() => {
    if (!records.length) return null
    let best = null
    for (const r of records) {
      const p = r.display_modal_price ?? r.modal_price
      if (p != null && (!best || p > (best.display_modal_price ?? best.modal_price))) {
        best = r
      }
    }
    return best
  }, [records])

  const latestArrivalDate = useMemo(() => {
    const dates = records.map((r) => r.arrival_date).filter(Boolean).sort().reverse()
    return dates[0] || null
  }, [records])

  const handleSelectHarvestRecord = (recId) => {
    setSelectedHarvestId(recId)
    const found = harvestRecords.find((r) => String(r.id) === String(recId))
    if (found) {
      if (found.crop_name) {
        setSelectedCommodity(found.crop_name)
        setSelectedVariety('')
      }
      setManualQuantity(String(found.actual_quantity ?? ''))
      const unitLower = String(found.quantity_unit || 'quintal').toLowerCase()
      setQuantityUnit(unitLower.startsWith('tonne') ? 'tonne' : unitLower.startsWith('kg') ? 'kg' : 'quintal')
    }
  }

  const handleCompareMandis = async (e) => {
    e.preventDefault()
    setCompareError('')
    if (!records.length) {
      setCompareError('No verified mandi prices are currently loaded to compare.')
      return
    }
    setComparing(true)
    try {
      const shared = {}
      if (transportCost !== '') shared.transport_cost = Number(transportCost)
      if (commissionPct !== '') shared.commission_pct = Number(commissionPct)
      if (marketFeePct !== '') shared.market_fee_pct = Number(marketFeePct)
      if (otherExpenses !== '') shared.other_selling_expenses = Number(otherExpenses)

      const expensesByMarket = {}
      for (const [mName, val] of Object.entries(perMandiTransport)) {
        if (val !== '' && Number.isFinite(Number(val))) {
          expensesByMarket[mName] = { transport_cost: Number(val) }
        }
      }

      const payload = {
        commodity: selectedCommodity,
        variety: selectedVariety || null,
        state: stateFilter || null,
        district: districtFilter || null,
        display_unit: displayUnit,
        harvest_record_id: !isDailyUse ? (selectedHarvestId || null) : null,
        quantity: (!selectedHarvestId || isDailyUse) && manualQuantity !== '' ? Number(manualQuantity) : null,
        quantity_unit: (!selectedHarvestId || isDailyUse) && manualQuantity !== '' ? quantityUnit : null,
        shared_expenses: Object.keys(shared).length ? shared : null,
        expenses_by_market: Object.keys(expensesByMarket).length ? expensesByMarket : null,
        mandis: records.slice(0, 15),
      }
      const res = await compareMandisApi(payload, appMode)
      setCompareResult(res)
    } catch (err) {
      setCompareError(err?.response?.data?.detail || err?.message || 'Could not compute mandi comparison.')
    } finally {
      setComparing(false)
    }
  }

  const handleSelectMandi = (key, mandiObj) => {
    setSelectedMandiKey(key)
    if (!routeResult || String(routeResult.market || '').toLowerCase() !== String(mandiObj?.market || '').toLowerCase()) {
      setRouteResult(null)
    }
  }

  const handleCalculateRoute = async (mandiObj) => {
    if (!mandiObj || routeLoading) return
    setRouteLoading(true)
    try {
      const res = await fetchMandiRouteApi(
        {
          market: mandiObj.market,
          commodity: selectedCommodity,
          state: mandiObj.state || stateFilter || null,
          district: mandiObj.district || districtFilter || null,
          mandi_latitude: mandiObj.mandi_location?.latitude ?? null,
          mandi_longitude: mandiObj.mandi_location?.longitude ?? null,
        },
        appMode
      )
      setRouteResult(res)
    } catch (err) {
      setRouteResult({
        market: mandiObj.market,
        route_available: false,
        status: 'routing_unavailable',
        message: err?.response?.data?.detail || err?.message || 'Unable to calculate driving route right now.',
      })
    } finally {
      setRouteLoading(false)
    }
  }

  const handleAddToWatchlist = async (e) => {
    if (e) e.preventDefault()
    if (!user || isDailyUse) {
      setWatchMsg(isDailyUse ? 'Watchlists are private to My Farm mode.' : 'Please log in to save items to your personal watchlist.')
      return
    }
    setWatchlistLoading(true)
    setWatchMsg('')
    try {
      const res = await saveMarketWatchlistItem({
        commodity: selectedCommodity,
        variety: selectedVariety || '',
        state: stateFilter || null,
        district: districtFilter || null,
        market: watchMarketFilter || selectedMarket || null,
        target_price: watchTargetPrice !== '' ? Number(watchTargetPrice) : null,
        unit: displayUnit,
        notes: watchNotesInput || '',
      }, appMode)
      setWatchlist(res.watchlist || [])
      setWatchTargetPrice('')
      setWatchNotesInput('')
      setWatchMsg(`Saved ${selectedCommodity} to your Market Watchlist.`)
    } catch (err) {
      setWatchMsg(err?.response?.data?.detail || 'Could not save watchlist item.')
    } finally {
      setWatchlistLoading(false)
    }
  }

  const handleRefreshWatchlist = async () => {
    if (!user || isDailyUse) return
    setWatchlistLoading(true)
    setWatchMsg('')
    try {
      const res = await getMarketWatchlist(true, appMode)
      setWatchlist(res.watchlist || [])
      setWatchlistNote(res.alert_delivery_note || '')
      setWatchMsg('Checked watchlist items against latest live AGMARKNET quotes.')
    } catch (err) {
      setWatchMsg(err?.response?.data?.detail || 'Could not refresh watchlist prices.')
    } finally {
      setWatchlistLoading(false)
    }
  }

  const handleDeleteWatchlist = async (itemId) => {
    setWatchlistLoading(true)
    setWatchMsg('')
    try {
      const res = await deleteMarketWatchlistItem(itemId, appMode)
      setWatchlist(res.watchlist || [])
    } catch (err) {
      setWatchMsg(err?.response?.data?.detail || 'Could not delete watchlist item.')
    } finally {
      setWatchlistLoading(false)
    }
  }

  if (initialLoading) return <PageLoader label="Loading Market Intelligence workspace…" />

  const sourceUnavailable = priceData && (!priceData.configured || ['timeout', 'source_unavailable'].includes(priceData.status))
  const unitSuffix = displayUnit === 'kg' ? '/kg' : displayUnit === 'tonne' ? '/tonne' : '/qtl'

  return (
    <div className="space-y-6 pb-16">
      {/* Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <SectionHeader
          eyebrow="Session 10 · Interactive Mandi Map & Route Intelligence"
          title="Market Intelligence &amp; Mandi Comparison"
          description="Verify live mandi quotes in ₹/quintal and ₹/kg, plot verified APMCs on an interactive map, inspect real road routes via OSRM, and compare selling expenses against Session 8 harvests."
        />
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => navigate('/market-timing')}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2 text-xs font-semibold text-ink hover:border-emerald/40 hover:text-agri"
          >
            <TrendingUp className="h-3.5 w-3.5" /> Timing Reference
          </button>
          <button
            type="button"
            onClick={() => navigate('/best-buyer')}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2 text-xs font-semibold text-ink hover:border-emerald/40 hover:text-agri"
          >
            <Store className="h-3.5 w-3.5" /> Official Channels
          </button>
        </div>
      </div>

      {/* Section A: Controls + Location & Source Provenance */}
      <GlassCard className="p-5">
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="lg:col-span-4">
            <label className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">
              Crop / Commodity
            </label>
            <div className="mt-1.5 flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2">
              <Search className="h-4 w-4 text-ink-soft" />
              <input
                type="text"
                value={cropSearch}
                onChange={(e) => setCropSearch(e.target.value)}
                placeholder="Filter catalog crops…"
                className="w-full bg-transparent text-xs text-ink focus:outline-none"
              />
            </div>
            <select
              value={selectedCommodity}
              onChange={(e) => {
                setSelectedCommodity(e.target.value)
                setSelectedVariety('')
                setSelectedMarket('')
              }}
              className="mt-2 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-sm font-semibold text-ink focus:outline-none"
            >
              {!filteredCrops.some((c) => c.name === selectedCommodity) && selectedCommodity && (
                <option value={selectedCommodity}>{selectedCommodity}</option>
              )}
              {filteredCrops.map((c) => (
                <option key={c.id || c.name} value={c.name}>
                  {c.name}
                  {c.has_harvest_record ? ' ★ Harvested' : c.on_farmer_farm ? ' · On Farm' : ''}
                </option>
              ))}
            </select>
          </div>

          <div className="lg:col-span-4">
            <label className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">
              Market Region (Non-Precise District/State)
            </label>
            <div className="mt-1.5 grid grid-cols-2 gap-2">
              <input
                type="text"
                value={stateFilter}
                onChange={(e) => setStateFilter(e.target.value)}
                placeholder="State (e.g. Maharashtra)"
                className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink focus:outline-none"
              />
              <input
                type="text"
                value={districtFilter}
                onChange={(e) => setDistrictFilter(e.target.value)}
                placeholder="District (e.g. Nashik)"
                className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink focus:outline-none"
              />
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-ink-soft">
              <MapPin className="h-3.5 w-3.5 text-emerald" />
              <span>
                {mandiData?.location?.note || 'Only non-precise state/district names are used; GPS coordinates are never shared.'}
              </span>
              {mandiData?.location?.requires_manual_selection && (
                <button
                  type="button"
                  onClick={() => {
                    setLocationConfirmed(true)
                    if (user?.state && !stateFilter) setStateFilter(user.state)
                    if (user?.district && !districtFilter) setDistrictFilter(user.district)
                  }}
                  className="rounded-lg border border-emerald/30 bg-emerald/10 px-2 py-0.5 font-semibold text-agri"
                >
                  Confirm Saved District
                </button>
              )}
            </div>
          </div>

          <div className="lg:col-span-4">
            <label className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">
              Display Price Unit &amp; Refresh
            </label>
            <div className="mt-1.5 flex flex-col gap-2 sm:flex-row">
              <select
                value={displayUnit}
                onChange={(e) => setDisplayUnit(e.target.value)}
                className="flex-1 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs font-semibold text-ink focus:outline-none"
              >
                {UNIT_OPTIONS.map((u) => (
                  <option key={u.id} value={u.id}>{u.label}</option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => loadMarketIntelligence(selectedCommodity)}
                disabled={priceLoading}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-gradient-to-r from-forest to-emerald px-4 py-2 text-xs font-semibold text-white shadow-sm disabled:opacity-60"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${priceLoading ? 'animate-spin' : ''}`} />
                Refresh Live Prices
              </button>
            </div>
            <div className="mt-2 flex items-center justify-between text-[11px] text-ink-soft">
              <span>1 quintal = 100 kg · 1 tonne = 10 quintals</span>
              <a
                href={priceData?.source_url || 'https://data.gov.in/catalog/current-daily-price-various-commodities-various-markets-mandi'}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 font-semibold text-agri hover:underline"
              >
                AGMARKNET Source <ExternalLink className="h-3 w-3" />
              </a>
            </div>
          </div>
        </div>

        {/* Non-guarantee & Source status disclosures */}
        <div className="mt-4 flex flex-col gap-2 border-t border-[var(--app-border)] pt-3 text-xs">
          <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50/70 px-3 py-2 text-amber-900">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
            <span>
              {priceData?.non_guarantee_notice ||
                'Reported AGMARKNET modal prices reflect recent wholesale trades and do NOT guarantee your final realized price after transport, moisture/grading deductions, and mandi fees.'}
            </span>
          </div>

          {loadError && (
            <div className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-red-800">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{loadError}</span>
            </div>
          )}

          {sourceUnavailable && (
            <div className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-amber-950">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
              <div>
                <p className="font-bold">Live Market Feed Unavailable ({priceData.status})</p>
                <p className="mt-0.5 text-[11px]">{priceData.message} AgroTech AI never displays invented prices when live records are unavailable.</p>
              </div>
            </div>
          )}
        </div>
      </GlassCard>

      {/* Top Stats Summary */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatsCard
          title="Highest Quoted Modal"
          value={highestQuotedModal ? `${formatINR(highestQuotedModal.display_modal_price)}${unitSuffix}` : 'Unavailable'}
          subtitle={highestQuotedModal ? `${highestQuotedModal.market} (gross quote only)` : 'No verified live price loaded'}
          icon={Sparkles}
        />
        <StatsCard
          title="Verified Mandi Quotes"
          value={String(records.length)}
          subtitle={priceData?.search_scope ? `Scope: ${priceData.search_scope}` : 'Live AGMARKNET feed'}
          icon={Store}
        />
        <StatsCard
          title="Latest Arrival Date"
          value={latestArrivalDate || '—'}
          subtitle={records[0]?.freshness?.label || 'Date shown per quote'}
          icon={Wheat}
        />
        <StatsCard
          title="Saved Watchlist Targets"
          value={String(watchlist.length)}
          subtitle={user ? 'Synced to your farmer account' : 'Log in to save watchlist targets'}
          icon={Bell}
        />
      </div>

      {isDailyUse && (
        <GlassCard className="flex flex-col gap-3 border border-amber-200 bg-amber-50/70 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="text-xs text-amber-950">
            <p className="font-bold">Daily Use Mode — Public Market Prices Only</p>
            <p className="mt-0.5 text-amber-900">
              Your private farm allocations, watchlists, exact coordinates, and Session 8 harvest quantities are hidden in Daily Use mode.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setAppMode(APP_MODES.MY_FARM)}
            className="shrink-0 rounded-xl bg-gradient-to-r from-forest to-emerald px-4 py-2 text-xs font-semibold text-white"
          >
            Switch to My Farm Mode
          </button>
        </GlassCard>
      )}

      {/* Sub-navigation Tabs */}
      <div className="flex flex-wrap gap-2">
        {[
          { id: 'prices', label: 'Crop Market Prices', icon: Scale },
          { id: 'map', label: `Mandi Map & Routes (${mandiData?.verified_markers_count ?? 0})`, icon: MapPin },
          ...(!isDailyUse && user ? [{ id: 'farm', label: `My Farm Crops (${farmOverview?.crops_count ?? 0})`, icon: Wheat }] : []),
          { id: 'compare', label: 'Mandi Comparison & Net Return', icon: Calculator },
          { id: 'trends', label: 'Market Timing & Trends', icon: TrendingUp },
          { id: 'watchlist', label: 'My Price Watchlist', icon: Bell },
        ].map((tab) => {
          const Icon = tab.icon
          const active = activeTab === tab.id
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold transition ${
                active
                  ? 'bg-gradient-to-r from-forest to-emerald text-white shadow-sm'
                  : 'border border-[var(--app-border)] bg-[var(--app-surface)] text-ink-soft hover:text-ink'
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {tab.label}
            </button>
          )
        })}
      </div>

      {/* Section B: Crop Market Prices + Nearby Mandis */}
      {activeTab === 'prices' && (
        <div className="space-y-4">
          <GlassCard className="p-5">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="font-display text-base font-bold text-ink">
                  Verified Mandi Prices — {selectedCommodity}
                </h2>
                <p className="text-xs text-ink-soft">
                  Source unit preserved alongside converted display unit ({displayUnit}). Road distances are never estimated without verified routing.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={selectedVariety}
                  onChange={(e) => setSelectedVariety(e.target.value)}
                  className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1.5 text-xs text-ink focus:outline-none"
                >
                  <option value="">All Varieties</option>
                  {(priceData?.available_varieties || []).map((v) => (
                    <option key={v} value={v}>{v}</option>
                  ))}
                </select>
                <select
                  value={selectedMarket}
                  onChange={(e) => setSelectedMarket(e.target.value)}
                  aria-label="Filter by mandi market"
                  className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1.5 text-xs text-ink focus:outline-none"
                >
                  <option value="">All Markets</option>
                  {availableMarkets.map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
                {user && !isDailyUse && (
                  <button
                    type="button"
                    onClick={() => handleAddToWatchlist()}
                    disabled={watchlistLoading}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-emerald/30 bg-emerald/10 px-3 py-1.5 text-xs font-semibold text-agri hover:bg-emerald/15"
                  >
                    <BookmarkPlus className="h-3.5 w-3.5" /> Watch {selectedCommodity}
                  </button>
                )}
              </div>
            </div>
            {priceData?.data_quality && (
              <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-ink-soft">
                <span className="rounded-lg bg-[var(--app-bg)] px-2 py-0.5 font-semibold text-ink">
                  Source: {priceData.data_quality.source_name}
                </span>
                <span>Retrieved: {priceData.data_quality.retrieved_at}</span>
                {priceData.data_quality.has_historical_records && (
                  <span className="rounded-lg border border-amber-200 bg-amber-50 px-2 py-0.5 font-semibold text-amber-800">
                    Contains older historical records (&gt;14 days)
                  </span>
                )}
              </div>
            )}

            {!records.length ? (
              <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-6 text-center text-xs text-ink-soft">
                {priceData?.message || 'No matching AGMARKNET records found for the selected filters. Try clearing district or changing crop.'}
              </div>
            ) : (
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[720px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-[var(--app-border)] text-[11px] uppercase tracking-wider text-ink-soft">
                      <th className="py-2 pr-3">Crop / Variety</th>
                      <th className="py-2 pr-3">Mandi / District</th>
                      <th className="py-2 pr-3">Market Date &amp; Freshness</th>
                      <th className="py-2 pr-3 text-right">Min</th>
                      <th className="py-2 pr-3 text-right">Max</th>
                      <th className="py-2 pr-3 text-right">Modal ({displayUnit})</th>
                      <th className="py-2 text-right">Source &amp; Quote</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--app-border)]">
                    {records.map((r, idx) => {
                      const minConverted = convertPriceClient(r.min_price, r.source_unit, displayUnit)
                      const maxConverted = convertPriceClient(r.max_price, r.source_unit, displayUnit)
                      const isHist = r.record_type === 'historical' || r.freshness?.is_stale
                      return (
                        <tr key={`${r.market}-${r.variety}-${r.arrival_date}-${idx}`} className="hover:bg-[var(--app-bg)]/60">
                          <td className="py-2.5 pr-3">
                            <p className="font-bold text-ink">{r.commodity || selectedCommodity}</p>
                            <p className="text-[11px] text-ink-soft">
                              {r.variety || 'Standard'}{r.grade ? ` · ${r.grade}` : ''}
                            </p>
                          </td>
                          <td className="py-2.5 pr-3">
                            <p className="font-bold text-ink">{r.market || 'Unknown Mandi'}</p>
                            <p className="text-[11px] text-ink-soft">
                              {[r.district, r.state].filter(Boolean).join(', ')}
                            </p>
                          </td>
                          <td className="py-2.5 pr-3">
                            <p className="font-medium text-ink">{r.arrival_date || 'Date Unavailable'}</p>
                            <div className="mt-0.5 flex flex-wrap items-center gap-1">
                              <FreshnessBadge freshness={r.freshness} />
                              <span className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                                isHist
                                  ? 'bg-amber-100 text-amber-800'
                                  : 'bg-emerald/10 text-agri'
                              }`}>
                                {isHist ? 'Historical / Stale' : 'Live'}
                              </span>
                            </div>
                          </td>
                          <td className="py-2.5 pr-3 text-right text-ink-soft">{formatINR(minConverted)}</td>
                          <td className="py-2.5 pr-3 text-right text-ink-soft">{formatINR(maxConverted)}</td>
                          <td className="py-2.5 pr-3 text-right font-bold text-agri">
                            <p>{formatINR(r.display_modal_price)}{unitSuffix}</p>
                            {r.price_per_kg != null && r.price_per_quintal != null && (
                              <p className="text-[10px] font-normal text-ink-soft">
                                {formatINR(r.price_per_quintal)}/qtl · {formatINR(r.price_per_kg)}/kg
                              </p>
                            )}
                          </td>
                          <td className="py-2.5 text-right text-[11px] text-ink-soft">
                            <p className="font-medium text-ink">{formatINR(r.modal_price)}/{r.source_unit}</p>
                            <p className="text-[10px] text-ink-soft">{r.source || priceData?.source || 'AGMARKNET / data.gov.in'}</p>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </GlassCard>

          {/* Regional & Nearby Mandis Summary */}
          <GlassCard className="p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="font-display text-sm font-bold text-ink">Nearby &amp; Regional Mandis</h3>
                <p className="text-xs text-ink-soft">
                  Straight-line distance is shown ONLY where verified coordinates exist and permission is granted (never road distance).
                </p>
              </div>
              <div className="flex items-center gap-2">
                <select
                  value={mandiSort}
                  onChange={(e) => setMandiSort(e.target.value)}
                  className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-1 text-xs text-ink"
                >
                  <option value="distance">Sort: Nearest First</option>
                  <option value="price">Sort: Highest Modal</option>
                </select>
                <button
                  type="button"
                  onClick={() => setActiveTab('compare')}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-agri hover:underline"
                >
                  Compare Net Realization <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
            {mandisList.length === 0 ? (
              <p className="mt-3 text-xs text-ink-soft">{mandiData?.message || 'No regional mandis returned for the current scope.'}</p>
            ) : (
              <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {mandisList.slice(0, 9).map((m, idx) => {
                  const isHist = m.record_type === 'historical' || m.freshness?.is_stale
                  return (
                    <div key={`${m.market}-${idx}`} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3 text-xs">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <p className="font-bold text-ink">{m.market}</p>
                          <p className="text-[11px] text-ink-soft">
                            {m.commodity || selectedCommodity} · {[m.district, m.state].filter(Boolean).join(', ')}
                          </p>
                        </div>
                        <span className="rounded-lg bg-emerald/10 px-2 py-0.5 font-bold text-agri">
                          {formatINR(m.display_modal_price)}{unitSuffix}
                        </span>
                      </div>
                      <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10px]">
                        <span className={`rounded px-1.5 py-0.5 font-bold uppercase ${isHist ? 'bg-amber-100 text-amber-800' : 'bg-emerald/10 text-agri'}`}>
                          {isHist ? 'Historical / Stale' : 'Live'}
                        </span>
                        <span className="text-ink-soft">Date: {m.arrival_date || 'N/A'}</span>
                        <span className="text-ink-soft">· {m.source || 'AGMARKNET / data.gov.in'}</span>
                      </div>
                      <p className="mt-1.5 text-[11px] text-ink-soft">
                        {m.distance_available
                          ? `Straight-line ~${m.distance_km} km (not road)`
                          : 'Distance: Unavailable'} · Variety: {m.variety || 'Standard'}
                      </p>
                    </div>
                  )
                })}
              </div>
            )}
          </GlassCard>
        </div>
      )}

      {/* Interactive Mandi Map & Route Intelligence Tab */}
      {activeTab === 'map' && (
        <GlassCard className="p-5">
          {priceLoading ? (
            <PageLoader label="Loading verified mandi coordinates & market quotes…" />
          ) : (
            <MandiMapPanel
              mandis={mandisList}
              allRecords={records}
              displayUnit={displayUnit}
              selectedCommodity={selectedCommodity}
              selectedMandiKey={selectedMandiKey}
              onSelectMandi={handleSelectMandi}
              routeResult={routeResult}
              routeLoading={routeLoading}
              onCalculateRoute={handleCalculateRoute}
              isDailyUse={isDailyUse}
              farmerLoggedIn={Boolean(user)}
              farmCrops={farmOverview?.crops || []}
            />
          )}
        </GlassCard>
      )}

      {/* Multi-Crop Farm Portfolio & Harvest-Linked Market Intelligence */}
      {activeTab === 'farm' && !isDailyUse && (
        <GlassCard className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-display text-base font-bold text-ink">
                My Farm Multi-Crop Market Overview
              </h2>
              <p className="text-xs text-ink-soft">
                {farmOverview?.financial_separation_notice || 'Links active crops and unsold Session 8 harvest quantities with live market prices without modifying financial records.'}
              </p>
            </div>
          </div>

          {!(farmOverview?.crops?.length) ? (
            <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-6 text-center text-xs text-ink-soft">
              Add active or harvested crop allocations in My Farm Profile to compare all of your farm crops together here.
            </div>
          ) : (
            <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
              {farmOverview.crops.map((item) => {
                const ms = item.market_summary || {}
                const hs = item.harvest_summary || {}
                return (
                  <div key={item.commodity} className="rounded-2xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4 text-xs">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="font-display text-sm font-bold text-ink">{item.commodity}</h3>
                          {item.approaching_or_harvested && (
                            <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800">
                              Approaching / Harvested
                            </span>
                          )}
                        </div>
                        <p className="mt-0.5 text-[11px] text-ink-soft">
                          {item.allocations.map((a) => `${a.plot_name || 'Plot'} (${a.allocated_acres} ac · ${a.readiness_label || 'Active'})`).join(' | ')}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedCommodity(item.commodity)
                          setSelectedMarket('')
                          setActiveTab('prices')
                        }}
                        className="shrink-0 rounded-xl border border-emerald/30 bg-emerald/10 px-3 py-1.5 text-[11px] font-semibold text-agri hover:bg-emerald/15"
                      >
                        Analyze Crop
                      </button>
                    </div>

                    <div className="mt-3 grid grid-cols-2 gap-2">
                      <div className="rounded-xl bg-[var(--app-bg)] p-2.5">
                        <p className="text-[10px] font-bold uppercase text-ink-soft">Latest Modal Quote</p>
                        {ms.latest_modal_per_quintal != null ? (
                          <>
                            <p className="mt-1 font-display text-sm font-bold text-agri">
                              {formatINR(ms.latest_modal_per_quintal)}/qtl ({formatINR(ms.latest_modal_per_kg)}/kg)
                            </p>
                            <p className="text-[10px] text-ink-soft">
                              {ms.latest_market} · {ms.latest_arrival_date || 'Date N/A'} ({ms.record_type})
                            </p>
                          </>
                        ) : (
                          <p className="mt-1 text-[11px] text-amber-800">{ms.message || 'Live quote unavailable'}</p>
                        )}
                      </div>
                      <div className="rounded-xl bg-[var(--app-bg)] p-2.5">
                        <p className="text-[10px] font-bold uppercase text-ink-soft">Harvest &amp; Sales Separation</p>
                        <p className="mt-1 font-semibold text-ink">
                          Harvested: {hs.total_harvested_quintals ?? 0} q · Unsold: {hs.unsold_harvested_quintals ?? 0} q
                        </p>
                        <p className="text-[10px] text-ink-soft">
                          Potential Unsold Ref.: {hs.estimated_potential_unsold_value_inr != null ? formatINR(hs.estimated_potential_unsold_value_inr) : '—'}
                        </p>
                        <p className="text-[10px] font-semibold text-emerald-700">
                          Realized Sales: {hs.realized_sales_revenue_inr != null ? formatINR(hs.realized_sales_revenue_inr) : '₹0 / Not sold yet'}
                        </p>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </GlassCard>
      )}

      {/* Sections C & D: Mandi Comparison + Session 8 Harvest Support + Selling Expenses */}
      {activeTab === 'compare' && (
        <GlassCard className="p-5">
          <h2 className="font-display text-base font-bold text-ink">
            Mandi Comparison &amp; Net Realization Calculator
          </h2>
          <p className="mt-1 text-xs text-ink-soft">
            {isDailyUse
              ? 'Enter hypothetical quantity plus your transport and mandi expenses to compare selling options.'
              : 'Link a recorded Session 8 actual harvest or enter sellable quantity plus your actual transport and mandi expenses. Net realization is computed ONLY when quantity and transport cost are provided.'}
          </p>

          <form onSubmit={handleCompareMandis} className="mt-4 space-y-4">
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
              <div>
                <label className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                  Link Session 8 Actual Harvest (Optional)
                </label>
                <select
                  value={selectedHarvestId}
                  onChange={(e) => handleSelectHarvestRecord(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink focus:outline-none"
                >
                  <option value="">Manual quantity entry (no harvest linked)</option>
                  {harvestRecords.map((hr) => (
                    <option key={hr.id} value={hr.id}>
                      {hr.crop_name} · Round #{hr.round_number} · {hr.actual_quantity} {hr.quantity_unit} ({hr.harvest_date})
                    </option>
                  ))}
                </select>
                {selectedHarvestRecord && (
                  <p className="mt-1 text-[11px] text-agri">
                    Read-only link: {selectedHarvestRecord.actual_quantity} {selectedHarvestRecord.quantity_unit} ({selectedHarvestRecord.quality_grade}). Original harvest record will not be altered.
                  </p>
                )}
              </div>

              <div>
                <label className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                  Sellable Quantity
                </label>
                <div className="mt-1 flex gap-2">
                  <input
                    type="number"
                    min="0.01"
                    step="0.01"
                    disabled={Boolean(selectedHarvestId)}
                    value={manualQuantity}
                    onChange={(e) => setManualQuantity(e.target.value)}
                    placeholder="e.g. 25"
                    className="w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink disabled:opacity-60"
                  />
                  <select
                    disabled={Boolean(selectedHarvestId)}
                    value={quantityUnit}
                    onChange={(e) => setQuantityUnit(e.target.value)}
                    className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-2 text-xs text-ink disabled:opacity-60"
                  >
                    <option value="quintal">Quintals</option>
                    <option value="kg">kg</option>
                    <option value="tonne">Tonnes</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                  Transport Cost (₹, Required for Net)
                </label>
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={transportCost}
                  onChange={(e) => setTransportCost(e.target.value)}
                  placeholder="Enter total transport ₹ (e.g. 1800)"
                  className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                />
              </div>

              <div>
                <label className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                  Commission % (Optional, Farmer-Entered)
                </label>
                <input
                  type="number"
                  min="0"
                  max="25"
                  step="0.1"
                  value={commissionPct}
                  onChange={(e) => setCommissionPct(e.target.value)}
                  placeholder="e.g. 2.0"
                  className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                />
              </div>

              <div>
                <label className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                  Mandi / Market Fee % (Optional)
                </label>
                <input
                  type="number"
                  min="0"
                  max="25"
                  step="0.1"
                  value={marketFeePct}
                  onChange={(e) => setMarketFeePct(e.target.value)}
                  placeholder="e.g. 1.0"
                  className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                />
              </div>

              <div>
                <label className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                  Loading / Weighing / Other Costs (₹)
                </label>
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={otherExpenses}
                  onChange={(e) => setOtherExpenses(e.target.value)}
                  placeholder="Optional extra ₹"
                  className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                />
              </div>
            </div>

            {records.length > 0 && (
              <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]/50 p-3">
                <p className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                  Optional Per-Mandi Transport Overrides (₹)
                </p>
                <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  {records.slice(0, 6).map((r, idx) => (
                    <div key={`${r.market}-${idx}`} className="flex items-center justify-between gap-2 text-xs">
                      <span className="truncate font-medium text-ink">{r.market}</span>
                      <input
                        type="number"
                        min="0"
                        step="1"
                        placeholder="Shared ₹"
                        value={perMandiTransport[r.market] ?? ''}
                        onChange={(e) =>
                          setPerMandiTransport((prev) => ({ ...prev, [r.market]: e.target.value }))
                        }
                        className="w-28 rounded-lg border border-[var(--app-border)] bg-[var(--app-surface)] px-2 py-1 text-right text-xs text-ink"
                      />
                    </div>
                  ))}
                </div>
              </div>
            )}

            {compareError && (
              <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
                {compareError}
              </div>
            )}

            <button
              type="submit"
              disabled={comparing}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-forest to-emerald px-5 py-2.5 text-xs font-bold text-white shadow-sm disabled:opacity-60"
            >
              <Calculator className="h-4 w-4" />
              {comparing ? 'Calculating Comparison…' : 'Compare Mandis & Net Realization'}
            </button>
          </form>

          {compareResult && (
            <div className="mt-6 space-y-4 border-t border-[var(--app-border)] pt-5">
              <div className="rounded-xl border border-emerald/25 bg-emerald/5 px-4 py-3 text-xs text-ink">
                <p className="font-bold text-agri">Comparison Disclosure</p>
                <p className="mt-0.5 text-ink-soft">{compareResult.disclosure}</p>
                {compareResult.highest_modal_mandi?.note && (
                  <p className="mt-1 font-medium text-amber-800">{compareResult.highest_modal_mandi.note}</p>
                )}
              </div>

              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-[var(--app-border)] text-[11px] uppercase tracking-wider text-ink-soft">
                      <th className="py-2 pr-3">Mandi</th>
                      <th className="py-2 pr-3 text-right">Modal Price</th>
                      <th className="py-2 pr-3 text-right">Gross Estimate</th>
                      <th className="py-2 pr-3 text-right">Entered Expenses</th>
                      <th className="py-2 pr-3 text-right">Net Realization</th>
                      <th className="py-2">Status / Notes</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--app-border)]">
                    {(compareResult.comparisons || []).map((row, idx) => (
                      <tr key={`${row.market}-${idx}`} className="hover:bg-[var(--app-bg)]/60">
                        <td className="py-2.5 pr-3">
                          <p className="font-bold text-ink">{row.market}</p>
                          <p className="text-[11px] text-ink-soft">
                            {[row.district, row.state].filter(Boolean).join(', ')} · {row.arrival_date || 'N/A'}
                          </p>
                        </td>
                        <td className="py-2.5 pr-3 text-right font-semibold text-ink">
                          {formatINR(row.modal_price)}/{row.price_unit}
                        </td>
                        <td className="py-2.5 pr-3 text-right text-ink">
                          {formatINR(row.gross_estimated_value)}
                        </td>
                        <td className="py-2.5 pr-3 text-right text-ink-soft">
                          {formatINR(row.expenses?.total_known_expenses)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-bold text-agri">
                          {formatINR(row.net_estimated_realization)}
                        </td>
                        <td className="py-2.5 text-[11px] text-ink-soft">
                          {row.net_status === 'calculated' ? (
                            <span className="inline-flex items-center gap-1 font-semibold text-agri">
                              <CheckCircle2 className="h-3.5 w-3.5" /> Calculated ({row.quantity_source === 'actual_harvest_record' ? 'Harvest Record' : 'Entered Qty'})
                            </span>
                          ) : (
                            <span className="text-amber-800">
                              Needs: {(row.missing_for_net_calculation || []).join(', ')}
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </GlassCard>
      )}

      {/* Section E: Genuine Market Timing, Selling Decision & Historical Trends */}
      {activeTab === 'trends' && (
        <div className="space-y-4">
          {timingDecision && (
            <GlassCard className="border border-emerald/25 p-5">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full bg-forest px-2.5 py-0.5 text-[11px] font-bold uppercase text-white">
                      {timingDecision.recommendation?.label}
                    </span>
                    <span
                      className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                        timingDecision.evidence_quality?.code === 'strong_historical_evidence'
                          ? 'border-emerald/30 bg-emerald/10 text-agri'
                          : timingDecision.evidence_quality?.code === 'limited_historical_evidence'
                            ? 'border-sky-200 bg-sky-50 text-sky-800'
                            : 'border-amber-300 bg-amber-50 text-amber-900'
                      }`}
                    >
                      {timingDecision.evidence_quality?.label}
                    </span>
                  </div>
                  <h2 className="mt-2 font-display text-base font-bold text-ink">
                    Selling Decision Intelligence — {selectedCommodity}
                  </h2>
                  <p className="mt-1 text-xs leading-relaxed text-ink">
                    {timingDecision.recommendation?.why_recommended}
                  </p>
                </div>
                <div className="shrink-0 rounded-xl bg-[var(--app-bg)] p-3 text-xs">
                  <p className="text-[10px] font-bold uppercase text-ink-soft">Evidence &amp; Coverage</p>
                  <p className="mt-0.5 font-bold text-ink">
                    {timingDecision.evidence_used?.observation_count ?? 0} observation(s) ·{' '}
                    {timingDecision.evidence_used?.coverage_period?.distinct_dates ?? 0} date(s)
                  </p>
                  <p className="text-[11px] text-ink-soft">
                    Volatility: {timingDecision.evidence_used?.volatility_label || 'insufficient_data'}
                    {timingDecision.evidence_used?.volatility_pct != null ? ` (${timingDecision.evidence_used.volatility_pct}%)` : ''}
                  </p>
                </div>
              </div>

              {!isDailyUse && timingDecision.harvest_context?.allocation_matched && (
                <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3 text-xs">
                  <div className="rounded-xl bg-[var(--app-bg)] p-3">
                    <p className="text-[10px] font-bold uppercase text-ink-soft">Harvest Readiness &amp; Unsold Stock</p>
                    <p className="mt-1 font-bold text-ink">
                      Unsold: {timingDecision.harvest_context.unsold_harvested_quintals ?? 0} q (of{' '}
                      {timingDecision.harvest_context.actual_harvested_quintals ?? 0} q harvested)
                    </p>
                    <p className="text-[11px] text-ink-soft">{timingDecision.harvest_context.readiness_label || timingDecision.harvest_context.stock_status}</p>
                  </div>
                  <div className="rounded-xl bg-[var(--app-bg)] p-3">
                    <p className="text-[10px] font-bold uppercase text-ink-soft">Potential Unsold Market Reference</p>
                    <p className="mt-1 font-bold text-amber-800">
                      {timingDecision.financial_context?.estimated_potential_unsold_value_inr != null
                        ? formatINR(timingDecision.financial_context.estimated_potential_unsold_value_inr)
                        : 'Unavailable'}
                    </p>
                    <p className="text-[11px] text-ink-soft">Estimate only — not realized revenue</p>
                  </div>
                  <div className="rounded-xl bg-[var(--app-bg)] p-3">
                    <p className="text-[10px] font-bold uppercase text-ink-soft">Actual Realized Sales vs Expenses</p>
                    <p className="mt-1 font-bold text-emerald-700">
                      Sales: {timingDecision.financial_context?.actual_realized_sales_revenue_inr != null
                        ? formatINR(timingDecision.financial_context.actual_realized_sales_revenue_inr)
                        : '₹0 (No recorded sale)'}
                    </p>
                    <p className="text-[11px] text-ink-soft">
                      Expenses: {timingDecision.financial_context?.actual_recorded_expenses_inr != null
                        ? formatINR(timingDecision.financial_context.actual_recorded_expenses_inr)
                        : 'Not logged'}
                    </p>
                  </div>
                </div>
              )}

              <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50/70 px-3.5 py-2.5 text-xs text-amber-950">
                <p className="font-bold">{timingDecision.recommendation?.no_guaranteed_outcome_notice}</p>
                <ul className="mt-1 list-disc pl-4 text-[11px] space-y-0.5">
                  {(timingDecision.recommendation?.important_risks || []).map((rk, idx) => (
                    <li key={idx}>{rk}</li>
                  ))}
                </ul>
              </div>
            </GlassCard>
          )}

          <GlassCard className="p-5">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="font-display text-base font-bold text-ink">
                  Chronological Market Trends — {selectedCommodity}
                </h2>
                <p className="text-xs text-ink-soft">
                  Shows observed historical quotes only. When date coverage is insufficient, no future price forecast is fabricated.
                </p>
              </div>
              {trendData?.coverage_period && (
                <span className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1 text-xs font-semibold text-ink">
                  {trendData.coverage_period.start_date} to {trendData.coverage_period.end_date} ({trendData.coverage_period.distinct_dates} day(s) · {trendData.observation_count ?? records.length} obs.)
                </span>
              )}
            </div>

            <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50/70 px-4 py-3 text-xs text-amber-900">
              <span className="font-bold">Observed Data Disclosure: </span>
              {trendData?.correlation_disclaimer || trendData?.forecast_message || 'Insufficient historical data for a reliable price forecast.'}
            </div>

            {trendData?.missing_periods?.length > 0 && (
              <p className="mt-2 text-[11px] text-amber-800">
                Missing observation gaps detected: {trendData.missing_periods.map((g) => `${g.from_date} → ${g.to_date} (${g.gap_days}d gap)`).join(', ')}
              </p>
            )}

            {!trendData?.history_available || !(trendData?.series?.length) ? (
              <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-6 text-center text-xs text-ink-soft">
                No dated price series was returned by AGMARKNET for this filter combination.
              </div>
            ) : (
              <div className="mt-5 space-y-4">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3 text-xs">
                    <p className="text-ink-soft">Observed High</p>
                    <p className="mt-1 text-base font-bold text-ink">{formatINR(trendData.historical_high)}/qtl</p>
                  </div>
                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3 text-xs">
                    <p className="text-ink-soft">Observed Low</p>
                    <p className="mt-1 text-base font-bold text-ink">{formatINR(trendData.historical_low)}/qtl</p>
                  </div>
                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3 text-xs">
                    <p className="text-ink-soft">Observed Period Change</p>
                    <p className="mt-1 text-base font-bold text-agri">
                      {trendData.price_movement_pct != null ? `${trendData.price_movement_pct > 0 ? '+' : ''}${trendData.price_movement_pct}%` : 'Single-date snapshot'}
                    </p>
                  </div>
                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3 text-xs">
                    <p className="text-ink-soft">Price Volatility (CoV)</p>
                    <p className="mt-1 text-base font-bold text-ink">
                      {trendData.volatility_pct != null ? `${trendData.volatility_pct}% (${trendData.volatility_label})` : 'Insufficient dates (<3)'}
                    </p>
                  </div>
                </div>

                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={trendData.series} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                      <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                      <YAxis tick={{ fontSize: 11 }} />
                      <Tooltip formatter={(val) => formatINR(val)} />
                      <Area
                        type="monotone"
                        dataKey="avg_modal_price_quintal"
                        name="Avg Modal (₹/qtl)"
                        stroke="#10b981"
                        fill="#10b981"
                        fillOpacity={0.18}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}
          </GlassCard>
        </div>
      )}

      {/* Section F: Market Watchlist */}
      {activeTab === 'watchlist' && (
        <GlassCard className="p-5">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="font-display text-base font-bold text-ink">Market Price Watchlist</h2>
              <p className="text-xs text-ink-soft">
                {watchlistNote || 'Target-price checks run inside your app whenever you refresh.'}
              </p>
            </div>
            {user && (
              <button
                type="button"
                onClick={handleRefreshWatchlist}
                disabled={watchlistLoading}
                className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-forest to-emerald px-4 py-2 text-xs font-semibold text-white shadow-sm disabled:opacity-60"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${watchlistLoading ? 'animate-spin' : ''}`} />
                Check Target Prices Now
              </button>
            )}
          </div>

          {!user || isDailyUse ? (
            <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-5 text-center text-xs text-ink-soft">
              {isDailyUse
                ? 'Personal price watchlists require My Farm mode to keep your farm targets private.'
                : 'Please sign in to save crops and target prices to your account watchlist.'}
            </div>
          ) : (
            <>
              <form onSubmit={handleAddToWatchlist} className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-4">
                <input
                  type="text"
                  value={watchMarketFilter}
                  onChange={(e) => setWatchMarketFilter(e.target.value)}
                  placeholder="Optional mandi name"
                  className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                />
                <input
                  type="number"
                  min="1"
                  step="0.01"
                  value={watchTargetPrice}
                  onChange={(e) => setWatchTargetPrice(e.target.value)}
                  placeholder={`Target ₹/${displayUnit}`}
                  className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                />
                <input
                  type="text"
                  value={watchNotesInput}
                  onChange={(e) => setWatchNotesInput(e.target.value)}
                  placeholder="Optional note (e.g. Grade A lot)"
                  className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                />
                <button
                  type="submit"
                  disabled={watchlistLoading}
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-emerald/30 bg-emerald/10 px-4 py-2 text-xs font-bold text-agri hover:bg-emerald/15"
                >
                  <BookmarkPlus className="h-4 w-4" /> Save {selectedCommodity} Watch
                </button>
              </form>

              {watchMsg && (
                <p className="mt-3 text-xs font-semibold text-agri">{watchMsg}</p>
              )}

              {watchlist.length === 0 ? (
                <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-5 text-center text-xs text-ink-soft">
                  Your Market Watchlist is empty. Save {selectedCommodity} above to compare live modal prices against your target selling rate.
                </div>
              ) : (
                <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
                  {watchlist.map((item) => {
                    const evalInfo = item.live_evaluation
                    return (
                      <div
                        key={item.id}
                        className="flex flex-col justify-between gap-3 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4 text-xs"
                      >
                        <div className="flex items-start justify-between gap-3">
                          <div>
                            <p className="font-bold text-ink">
                              {item.commodity}{item.variety ? ` (${item.variety})` : ''}
                            </p>
                            <p className="text-[11px] text-ink-soft">
                              {[item.market, item.district, item.state].filter(Boolean).join(' · ') || 'Nationwide scope'}
                            </p>
                            {item.target_price != null && (
                              <p className="mt-1 font-semibold text-agri">
                                Target: {formatINR(item.target_price)} / {item.unit}
                              </p>
                            )}
                            {item.notes && <p className="mt-1 text-[11px] text-ink-soft">{item.notes}</p>}
                            <p className="mt-1 text-[10px] text-ink-soft">
                              Updated: {item.updated_at || item.created_at || 'Saved'}
                            </p>
                          </div>
                          <button
                            type="button"
                            onClick={() => handleDeleteWatchlist(item.id)}
                            aria-label="Remove watchlist item"
                            className="rounded-lg border border-red-200 p-1.5 text-red-600 hover:bg-red-50"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>

                        {evalInfo && (
                          <div className="rounded-lg border border-[var(--app-border)] bg-[var(--app-bg)]/60 px-3 py-2 text-[11px]">
                            {evalInfo.latest_modal_price != null ? (
                              <div className="flex items-center justify-between gap-2">
                                <span>
                                  Latest: <strong>{formatINR(evalInfo.latest_modal_price)}/{evalInfo.unit}</strong> at {evalInfo.latest_market} ({evalInfo.latest_arrival_date || 'Recent'})
                                </span>
                                {evalInfo.target_price_reached != null && (
                                  <span
                                    className={`font-bold ${evalInfo.target_price_reached ? 'text-agri' : 'text-amber-700'}`}
                                  >
                                    {evalInfo.target_price_reached
                                      ? 'Target Reached'
                                      : `${formatINR(evalInfo.delta_from_target)} vs target`}
                                  </span>
                                )}
                              </div>
                            ) : (
                              <span className="text-amber-800">{evalInfo.message || 'No current matching quote.'}</span>
                            )}
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </>
          )}
        </GlassCard>
      )}
    </div>
  )
}

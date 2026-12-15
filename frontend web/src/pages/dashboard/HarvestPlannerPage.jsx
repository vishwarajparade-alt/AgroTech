import { useEffect, useMemo, useState } from 'react'
import {
  Wheat,
  Calendar,
  CalendarCheck,
  Clock,
  Sparkles,
  MapPin,
  CheckCircle,
  AlertTriangle,
  ChevronRight,
  ShieldCheck,
  Warehouse,
  Truck,
  DollarSign,
  Sun,
  Scale,
  RefreshCw,
  Info,
  Droplets,
  Layers,
  ThermometerSun
} from 'lucide-react'

import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import StatsCard from '../../components/shared/StatsCard.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import { getFarmerCropGuide } from '../../services/knowledgeService.js'
import { getForecast, getFarmerLocation } from '../../services/weatherService.js'
import { API_BASE_URL } from '../../services/api.js'
import {
  calculateEndToEndHarvestPlan,
  parseFarmAreaAcres
} from '../../services/harvestService.js'

function resolveImg(src) {
  if (!src) return null
  if (src.startsWith('/static/')) {
    const sep = src.includes('?') ? '&' : '?'
    return `${API_BASE_URL}${src}${sep}v=20261012`
  }
  return src
}

export default function HarvestPlannerPage() {
  const { user } = useAuth()
  const { showToast } = useToast()

  // Farmer's registered crop
  const farmerCropName = user?.currentCrop || user?.cropName || user?.crop || 'Soybean'
  const farmerCropId = user?.currentCropId || user?.cropId || farmerCropName.toLowerCase().replace(/\s+/g, '_')
  const initialAcres = useMemo(() => parseFarmAreaAcres(user?.farmArea), [user?.farmArea])
  const farmerDistrict = getFarmerLocation(user) || user?.district || 'Your District'

  // Component state
  const [loading, setLoading] = useState(true)
  const [cropGuide, setCropGuide] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [farmAcres, setFarmAcres] = useState(initialAcres)

  // Sowing Date (defaults to sensible estimation based on today)
  const [sowingDate, setSowingDate] = useState(() => {
    const d = new Date()
    d.setDate(d.getDate() - 75)
    return d.toISOString().split('T')[0]
  })

  // 5-day Weather Forecast
  const [weatherForecast, setWeatherForecast] = useState([])

  // Load the crop guide for THIS farmer's registered crop
  useEffect(() => {
    let active = true
    setLoading(true)
    setLoadError('')

    async function loadData() {
      try {
        const guide = await getFarmerCropGuide(farmerCropId, farmerCropName)
        if (!active) return
        if (guide) {
          setCropGuide(guide)
        } else {
          setLoadError(`No harvest guide found for ${farmerCropName}.`)
        }
      } catch (err) {
        if (!active) return
        console.error('Failed to load crop guide:', err)
        setLoadError(`Could not load harvest data for ${farmerCropName}. Please try again.`)
      } finally {
        if (active) setLoading(false)
      }
    }

    loadData()
    return () => { active = false }
  }, [farmerCropId, farmerCropName])

  // Load weather forecast for farmer's location
  useEffect(() => {
    let active = true
    getForecast(user)
      .then((days) => {
        if (active && Array.isArray(days)) setWeatherForecast(days.slice(0, 5))
      })
      .catch(() => {
        if (active) setWeatherForecast([])
      })
    return () => { active = false }
  }, [user])

  // Recalculate harvest plan when crop, acres, or sowing date changes
  const plan = useMemo(() => {
    if (!cropGuide) return null
    return calculateEndToEndHarvestPlan({
      crop: cropGuide,
      farmAreaAcres: farmAcres,
      sowingDateIso: sowingDate,
    })
  }, [cropGuide, farmAcres, sowingDate])

  // Real status based on days to harvest
  const readinessStatus = useMemo(() => {
    if (!plan) return null
    if (plan.daysRemaining > 20) {
      return {
        badge: 'Vegetative / Pod Formation',
        color: 'bg-sky-50 text-sky-700 border-sky-200',
        title: 'Crop Growing & Filling Flushes',
        message: `Your ${cropGuide?.name} is progressing. Estimated harvest window opens in ~${plan.daysRemaining} days. Continue regular irrigation and pest monitoring.`,
        actionTag: 'Monitor Health',
      }
    }
    if (plan.daysRemaining > 7) {
      return {
        badge: 'Pre-Harvest Maturation',
        color: 'bg-amber-50 text-amber-700 border-amber-200',
        title: 'Maturity Window Approaching',
        message: `Harvest window starts in ~${plan.daysRemaining} days. Stop any pesticide sprays immediately (Pre-Harvest Interval) and schedule labor or harvesting machinery.`,
        actionTag: 'Arrange Resources',
      }
    }
    if (plan.daysRemaining >= 0) {
      return {
        badge: 'Peak Harvest Ready',
        color: 'bg-emerald-50 text-emerald-700 border-emerald-200',
        title: 'Harvest Window Open',
        message: `Field check time! Inspect your ${cropGuide?.name} pods/fruits for maturity signs below. Verify dry weather on harvest morning before cutting.`,
        actionTag: 'Inspect & Cut',
      }
    }
    return {
      badge: 'Immediate Action',
      color: 'bg-rose-50 text-rose-700 border-rose-200',
      title: 'Harvest Window Active',
      message: `Your crop cycle has reached full maturity. Inspect the field now to avoid over-ripening, pod shattering, or field pest damage.`,
      actionTag: 'Harvest Now',
    }
  }, [plan, cropGuide])

  return (
    <div className="space-y-6">
      {/* HEADER */}
      <div className="flex flex-col gap-3 border-b border-border pb-5 sm:flex-row sm:items-center sm:justify-between">
        <SectionHeader
          eyebrow="Farmer Crop Operations"
          title={`Harvest Guidance for ${farmerCropName}`}
          description={`Comprehensive field harvesting, curing, storage, and transport guide tailored specifically for your ${farmAcres} acre ${farmerCropName} farm in ${farmerDistrict}.`}
        />

        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-xl border border-emerald/20 bg-emerald/10 px-3.5 py-2 text-xs font-bold text-emerald">
            <CheckCircle className="h-4 w-4" /> Registered Farm Crop
          </span>
        </div>
      </div>

      {/* ERROR STATE */}
      {loadError && (
        <GlassCard className="flex items-center justify-between border-l-4 border-l-rose-500 p-4">
          <div className="flex items-center gap-3">
            <AlertTriangle className="h-5 w-5 text-rose-500 shrink-0" />
            <p className="text-sm font-semibold text-ink">{loadError}</p>
          </div>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-white px-3 py-1.5 text-xs font-semibold text-ink hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Retry
          </button>
        </GlassCard>
      )}

      {/* LOADING STATE */}
      {loading && !loadError && (
        <GlassCard className="p-12 text-center">
          <div className="mx-auto h-10 w-10 animate-spin rounded-full border-4 border-emerald/20 border-t-emerald" />
          <p className="mt-4 font-display text-base font-bold text-ink">
            Loading {farmerCropName} Harvest Plan…
          </p>
          <p className="mt-1 text-xs text-ink-soft">
            Retrieving botanical maturity signs, yield benchmarks, storage instructions, and local weather.
          </p>
        </GlassCard>
      )}

      {!loading && cropGuide && plan && (
        <>
          {/* CROP OVERVIEW & INPUT CONTROLS */}
          <GlassCard className="overflow-hidden border border-emerald/15 p-0">
            <div className="border-b border-emerald/15 bg-gradient-to-r from-primary-dark via-primary to-primary-bright px-6 py-4 text-white">
              <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex items-center gap-4">
                  {cropGuide.image ? (
                    <img
                      src={resolveImg(cropGuide.image)}
                      alt={cropGuide.name}
                      className="h-16 w-16 shrink-0 rounded-2xl object-cover ring-2 ring-white/30 shadow-md"
                      onError={(e) => { e.target.style.display = 'none' }}
                    />
                  ) : (
                    <span className="flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl bg-white/20 text-3xl shadow-sm">
                      {cropGuide.icon || '🌾'}
                    </span>
                  )}
                  <div>
                    <span className="text-[10px] font-bold uppercase tracking-wider text-white/80">
                      {cropGuide.category_name || cropGuide.category || 'Field Crop'} · Season: {cropGuide.season || 'Annual'}
                    </span>
                    <h2 className="font-display text-2xl font-bold text-white">
                      {cropGuide.name}
                      {cropGuide.local_names && (
                        <span className="ml-2 text-sm font-normal text-white/80">({cropGuide.local_names})</span>
                      )}
                    </h2>
                    <p className="mt-0.5 text-xs text-white/75">
                      Duration: <strong>{cropGuide.duration}</strong> · Guide Yield: <strong>{cropGuide.harvesting?.expected_yield || 'High yield under good management'}</strong>
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2 rounded-xl bg-white/10 px-3.5 py-2 text-xs text-white">
                  <MapPin className="h-4 w-4 text-accent shrink-0" />
                  <span>{farmerDistrict}</span>
                </div>
              </div>
            </div>

            {/* Sowing Date & Farm Area Quick Config Bar */}
            <div className="grid gap-4 bg-[var(--app-bg)] p-5 sm:grid-cols-2 lg:grid-cols-3">
              <div className="rounded-xl border border-border bg-white p-3 shadow-xs">
                <label htmlFor="harvest-sowing-date" className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                  <Calendar className="h-3.5 w-3.5 text-emerald" /> Sowing / Planting Date
                </label>
                <input
                  id="harvest-sowing-date"
                  type="date"
                  value={sowingDate}
                  onChange={(e) => setSowingDate(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-[var(--app-border)] bg-[var(--app-bg)] px-3 py-1.5 text-sm font-semibold text-ink focus:border-emerald focus:outline-none"
                />
              </div>

              <div className="rounded-xl border border-border bg-white p-3 shadow-xs">
                <label htmlFor="harvest-farm-area" className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                  <Layers className="h-3.5 w-3.5 text-emerald" /> Farm Area Under {cropGuide.name}
                </label>
                <div className="mt-1 flex items-center gap-2">
                  <input
                    id="harvest-farm-area"
                    type="number"
                    min="0.2"
                    max="100"
                    step="0.5"
                    value={farmAcres}
                    onChange={(e) => setFarmAcres(Number(e.target.value) || 1)}
                    className="w-24 rounded-lg border border-[var(--app-border)] bg-[var(--app-bg)] px-3 py-1.5 text-sm font-bold text-ink focus:border-emerald focus:outline-none"
                  />
                  <span className="text-xs font-bold text-ink-soft">Acres</span>
                </div>
              </div>

              <div className="rounded-xl border border-border bg-white p-3 shadow-xs sm:col-span-2 lg:col-span-1">
                <p className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                  <Clock className="h-3.5 w-3.5 text-emerald" /> Days in Ground
                </p>
                <div className="mt-1 flex items-baseline gap-2">
                  <span className="font-display text-xl font-bold text-ink">{plan.daysElapsed} days</span>
                  <span className="text-xs text-ink-soft">of ~{plan.durationDays} day cycle</span>
                </div>
              </div>
            </div>
          </GlassCard>

          {/* HARVEST STATUS & TIMELINE ALERT */}
          {readinessStatus && (
            <GlassCard className="border border-emerald/20 p-5">
              <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                <div className="flex items-start gap-3.5">
                  <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-emerald/10 text-emerald">
                    <CalendarCheck className="h-6 w-6" />
                  </span>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className={`rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider ${readinessStatus.color}`}>
                        {readinessStatus.badge}
                      </span>
                      <span className="text-xs text-ink-soft">Stage Milestone</span>
                    </div>
                    <h3 className="mt-1 font-display text-xl font-bold text-ink">
                      {readinessStatus.title}
                    </h3>
                    <p className="mt-1 max-w-2xl text-sm leading-relaxed text-ink-soft">
                      {readinessStatus.message}
                    </p>
                  </div>
                </div>

                <div className="rounded-xl bg-[var(--app-bg)] px-4 py-3 text-right shrink-0">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">Guide Harvest Window</p>
                  <p className="mt-1 font-display text-base font-bold text-agri">
                    {plan.harvestWindow.startDate} – {plan.harvestWindow.endDate}
                  </p>
                  <p className="text-[11px] text-ink-soft mt-0.5">
                    {plan.daysRemaining > 0 ? `Starts in ~${plan.daysRemaining} days` : 'Active Window'}
                  </p>
                </div>
              </div>
            </GlassCard>
          )}

          {/* 3 STATS CARDS: YIELD, LABOR, DISPATCH */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <StatsCard
              icon={Scale}
              label={`Estimated Yield (${farmAcres} Acres)`}
              value={`${plan.yield.totalQuintals} quintals`}
              trend={`${plan.yield.totalTonnes} tonnes expected`}
              tone="from-emerald to-forest"
            />
            <StatsCard
              icon={Wheat}
              label="Recommended Harvesting Method"
              value={plan.laborPlan.methodType.includes('Combine') ? 'Combine Harvester' : 'Manual Picking Crew'}
              trend={plan.laborPlan.summary}
              tone="from-sky to-emerald"
            />
            <StatsCard
              icon={Truck}
              label="Packing & Logistics"
              value={`${plan.transportPlan.trips} Trip${plan.transportPlan.trips > 1 ? 's' : ''}`}
              trend={plan.storagePlan.containersNeeded}
              tone="from-wheat to-earth"
            />
          </div>

          {/* 5-DAY WEATHER ADVISORY */}
          {weatherForecast.length > 0 && (
            <GlassCard className="p-5 bg-gradient-to-r from-emerald/5 via-white to-sky/5 border-emerald/20">
              <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
                <div className="flex items-center gap-3.5">
                  <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-white shadow-xs text-agri">
                    <Sun className="h-6 w-6 text-amber-500" />
                  </span>
                  <div>
                    <p className="text-xs font-bold uppercase tracking-wider text-agri">
                      5-Day Field Weather Outlook ({farmerDistrict})
                    </p>
                    <p className="mt-0.5 text-xs text-ink-soft">
                      {weatherForecast.some((d) => d.rain >= 40)
                        ? '⚠️ Rain detected in 5-day forecast. Delay field harvesting or keep waterproof tarpaulins ready to protect produce.'
                        : '☀️ Dry, clear weather forecasted. Excellent conditions for harvesting, threshing, and open sun curing.'}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2 overflow-x-auto pb-1 sm:pb-0">
                  {weatherForecast.map((day, idx) => (
                    <div key={idx} className="flex min-w-[62px] flex-col items-center rounded-xl bg-white/90 px-2.5 py-1.5 text-center shadow-xs border border-border/50">
                      <span className="text-[10px] font-bold text-ink-soft">{day.date?.slice(5) || `Day ${idx + 1}`}</span>
                      <span className="text-xs font-bold text-ink">{day.tempMax ? `${day.tempMax}°` : '30°'}</span>
                      <span className={`text-[10px] font-bold ${day.rain > 30 ? 'text-sky-600' : 'text-emerald'}`}>
                        {day.rain > 30 ? 'Rain risk' : 'Dry'}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </GlassCard>
          )}

          {/* CROP-SPECIFIC HARVEST GUIDANCE SECTIONS */}
          <div className="grid gap-6 md:grid-cols-2">
            {/* 1. MATURITY SIGNS & TIMING */}
            <GlassCard className="p-6 border border-emerald/15 flex flex-col justify-between">
              <div>
                <div className="flex items-center gap-3 border-b border-border pb-3.5">
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald/10 text-emerald">
                    <Sparkles className="h-5 w-5" />
                  </span>
                  <div>
                    <h3 className="font-display text-base font-bold text-ink">1. Physical Maturity Signs</h3>
                    <p className="text-xs text-ink-soft">How to confirm {cropGuide.name} is ready to cut</p>
                  </div>
                </div>

                <div className="mt-4 space-y-3">
                  <div className="rounded-xl border border-emerald/20 bg-emerald/5 p-4 text-xs text-ink leading-relaxed">
                    <strong className="block text-agri font-bold uppercase tracking-wider mb-1.5 text-[11px]">
                      Botanical Indicators:
                    </strong>
                    {cropGuide.harvesting?.indicators || plan.indicators}
                  </div>

                  <div className="rounded-xl border border-border bg-[var(--app-bg)] p-3.5 text-xs text-ink leading-relaxed">
                    <strong className="block text-ink font-bold mb-1">
                      Field Sampling Advice:
                    </strong>
                    Inspect plants across 4 corners and the center of your {farmAcres} acre field. Do not harvest based on calendar date alone; confirm uniform color change and grain/fruit hardness first.
                  </div>
                </div>
              </div>

              <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900 leading-relaxed">
                <strong className="block text-amber-800 font-bold mb-0.5">⚠️ Pre-Harvest Interval (PHI) Rule:</strong>
                Zero chemical sprays 10–14 days prior to cutting to allow natural degradation of residues.
              </div>
            </GlassCard>

            {/* 2. HARVESTING METHOD & OPERATION */}
            <GlassCard className="p-6 border border-emerald/15 flex flex-col justify-between">
              <div>
                <div className="flex items-center gap-3 border-b border-border pb-3.5">
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-sky/10 text-sky-700">
                    <Wheat className="h-5 w-5" />
                  </span>
                  <div>
                    <h3 className="font-display text-base font-bold text-ink">2. Cutting & Labor Operation</h3>
                    <p className="text-xs text-ink-soft">Best execution practice for {cropGuide.name}</p>
                  </div>
                </div>

                <div className="mt-4 space-y-3">
                  <div className="rounded-xl border border-sky-200 bg-sky-50 p-4 text-xs text-ink leading-relaxed">
                    <strong className="block text-sky-800 font-bold uppercase tracking-wider mb-1.5 text-[11px]">
                      Recommended Method:
                    </strong>
                    {cropGuide.harvesting?.method || plan.method}
                  </div>

                  <div className="rounded-xl border border-border bg-[var(--app-bg)] p-3.5 text-xs text-ink leading-relaxed">
                    <strong className="block text-ink font-bold mb-1">
                      Operation Timing:
                    </strong>
                    Harvest during early morning or late afternoon. Avoid hot midday sun to minimize pod shattering, grain crack, or wilting in delicate horticultural produce.
                  </div>
                </div>
              </div>

              <div className="mt-4 rounded-xl border border-emerald/20 bg-emerald/5 p-3 text-xs text-ink leading-relaxed">
                <strong className="block text-agri font-bold mb-0.5">Equipments & Tools Check:</strong>
                {plan.laborPlan.summary}
              </div>
            </GlassCard>

            {/* 3. CURING, DRYING & ON-FARM STORAGE */}
            <GlassCard className="p-6 border border-emerald/15 flex flex-col justify-between">
              <div>
                <div className="flex items-center gap-3 border-b border-border pb-3.5">
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-amber-500/10 text-amber-700">
                    <Warehouse className="h-5 w-5" />
                  </span>
                  <div>
                    <h3 className="font-display text-base font-bold text-ink">3. Curing, Moisture & Storage</h3>
                    <p className="text-xs text-ink-soft">Post-harvest handling & moisture safety</p>
                  </div>
                </div>

                <div className="mt-4 space-y-3">
                  <div className="rounded-xl border border-border bg-[var(--app-bg)] p-4 text-xs text-ink leading-relaxed">
                    <strong className="block text-agri font-bold uppercase tracking-wider mb-1 text-[11px]">
                      Curing / Drying Protocol:
                    </strong>
                    {cropGuide.storage?.curing_drying || plan.storagePlan.curingInstructions}
                  </div>

                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="rounded-xl border border-border bg-[var(--app-bg)] p-3">
                      <span className="block text-[10px] font-bold uppercase text-ink-soft">Target Moisture</span>
                      <span className="mt-0.5 block font-bold text-ink">{plan.storagePlan.targetMoisture}</span>
                    </div>
                    <div className="rounded-xl border border-border bg-[var(--app-bg)] p-3">
                      <span className="block text-[10px] font-bold uppercase text-ink-soft">Expected Shelf Life</span>
                      <span className="mt-0.5 block font-bold text-ink">{cropGuide.storage?.shelf_life || plan.storagePlan.shelfLife}</span>
                    </div>
                  </div>
                </div>
              </div>

              <div className="mt-4 rounded-xl border border-border bg-[var(--app-bg)] p-3 text-xs text-ink leading-relaxed">
                <strong className="block text-ink font-bold mb-0.5">Storage Conditions:</strong>
                {cropGuide.storage?.conditions || plan.storagePlan.conditions}
              </div>
            </GlassCard>

            {/* 4. PACKAGING & DISPATCH TO MANDI */}
            <GlassCard className="p-6 border border-emerald/15 flex flex-col justify-between">
              <div>
                <div className="flex items-center gap-3 border-b border-border pb-3.5">
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-forest/10 text-forest">
                    <Truck className="h-5 w-5 text-agri" />
                  </span>
                  <div>
                    <h3 className="font-display text-base font-bold text-ink">4. Logistics & Dispatch Plan</h3>
                    <p className="text-xs text-ink-soft">Packing, transport, and delivery checks</p>
                  </div>
                </div>

                <div className="mt-4 space-y-3">
                  <div className="rounded-xl border border-border bg-[var(--app-bg)] p-4 text-xs text-ink leading-relaxed">
                    <strong className="block text-agri font-bold uppercase tracking-wider mb-1 text-[11px]">
                      Packaging Bags / Crates:
                    </strong>
                    Arrange approximately <strong className="text-ink">{plan.storagePlan.containersNeeded}</strong> for your estimated {plan.yield.totalQuintals} quintals.
                  </div>

                  <div className="rounded-xl border border-border bg-[var(--app-bg)] p-3.5 text-xs text-ink leading-relaxed">
                    <strong className="block text-ink font-bold mb-1">
                      Transport Recommendation:
                    </strong>
                    {plan.transportPlan.vehicleType} · Estimated {plan.transportPlan.trips} trip(s). Ensure clean waterproof tarpaulins are strapped across open vehicles before dispatch.
                  </div>
                </div>
              </div>

              <div className="mt-4 rounded-xl border border-emerald/20 bg-emerald/5 p-3 text-xs text-ink leading-relaxed">
                <strong className="block text-agri font-bold mb-0.5">Gate & Weighbridge Check:</strong>
                Confirm receiving hours and grading rules with your local APMC or buyer prior to dispatching your vehicle.
              </div>
            </GlassCard>
          </div>

          {/* ESSENTIAL OPERATIONAL SUMMARY */}
          <GlassCard className="border border-emerald/20 p-6 bg-gradient-to-r from-emerald/10 via-white to-forest/10">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-center gap-4">
                <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald to-forest text-white shadow-glow">
                  <ShieldCheck className="h-6 w-6" />
                </span>
                <div>
                  <h4 className="font-display text-base font-bold text-ink">
                    Ready for {cropGuide.name} Harvest
                  </h4>
                  <p className="text-xs text-ink-soft max-w-xl">
                    All guidelines above are sourced directly from standard Indian agricultural agronomy records for {cropGuide.name}. Always confirm observed field maturity and dry weather before cutting.
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => window.print()}
                  className="inline-flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-white px-4 py-2 text-xs font-semibold text-ink shadow-xs transition hover:border-emerald hover:text-agri"
                >
                  Print Harvest Guide
                </button>
              </div>
            </div>
          </GlassCard>
        </>
      )}
    </div>
  )
}

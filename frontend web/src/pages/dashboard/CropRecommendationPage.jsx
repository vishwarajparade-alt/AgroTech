import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { motion } from 'framer-motion'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Layers,
  MapPin,
  RefreshCw,
  RotateCcw,
  Sprout,
} from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import CropComparisonPanel, { ProvenanceBadge } from '../../components/dashboard/CropComparisonPanel.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { APP_MODES, useAppMode } from '../../context/AppModeContext.jsx'
import { getCropRecommendations } from '../../services/cropService.js'
import { getBudgetPriceReference } from '../../services/budgetService.js'
import { getWeatherSnapshot } from '../../services/weatherService.js'
import {
  getCropRecommendationHistory,
  getFarmDashboardSummary,
  saveCropRecommendation,
  updateProfile,
} from '../../services/farmerService.js'
import { useToast } from '../../components/shared/Toast.jsx'

const field = 'w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2.5 text-sm text-ink placeholder:text-ink-soft/50 shadow-sm focus:border-emerald focus:outline-none'
const label = 'mb-1.5 block text-xs font-semibold text-ink-soft'

const CROP_CATEGORIES = [
  ['Cereals', ['Rice', 'Wheat', 'Maize', 'Jowar', 'Bajra', 'Ragi', 'Barley', 'Oats']],
  ['Pulses', ['Chickpea', 'Pigeon Pea (Tur)', 'Green Gram (Moong)', 'Black Gram (Urad)', 'Lentil', 'Peas', 'Cowpea']],
  ['Oilseeds', ['Soybean', 'Groundnut', 'Sunflower', 'Mustard', 'Sesame', 'Castor', 'Safflower']],
  ['Cash and commercial crops', ['Cotton', 'Sugarcane', 'Tobacco', 'Jute']],
  ['Vegetables', ['Tomato', 'Potato', 'Onion', 'Garlic', 'Brinjal', 'Cabbage', 'Cauliflower', 'Okra (Bhindi)', 'Chilli', 'Capsicum', 'Cucumber', 'Pumpkin', 'Bottle Gourd', 'Bitter Gourd', 'Ridge Gourd', 'Sponge Gourd', 'Spinach', 'Coriander', 'Carrot', 'Radish', 'Beetroot', 'French Beans', 'Peas', 'Broccoli', 'Lettuce', 'Sweet Corn']],
  ['Fruits', ['Mango', 'Banana', 'Grapes', 'Pomegranate', 'Orange', 'Sweet Lime', 'Lemon', 'Guava', 'Papaya', 'Watermelon', 'Muskmelon', 'Apple', 'Custard Apple', 'Sapota (Chikoo)', 'Pineapple', 'Strawberry', 'Dragon Fruit', 'Coconut', 'Jackfruit', 'Litchi', 'Avocado']],
  ['Spices and plantation crops', ['Turmeric', 'Ginger', 'Black Pepper', 'Cardamom', 'Clove', 'Cumin', 'Fennel', 'Coriander', 'Fenugreek', 'Tea', 'Coffee', 'Arecanut', 'Cashew']],
]

const CROP_LANGUAGE_ALIASES = {
  Rice: 'धान · भात', Wheat: 'गेहूं · गहू', Maize: 'मक्का · मका', Jowar: 'ज्वार', Bajra: 'बाजरा',
  Chickpea: 'चना · हरभरा', 'Pigeon Pea (Tur)': 'अरहर · तूर', 'Green Gram (Moong)': 'मूंग · मूग',
  'Black Gram (Urad)': 'उड़द · उडीद', Soybean: 'सोयाबीन', Groundnut: 'मूंगफली · भुईमूग',
  Cotton: 'कपास', Sugarcane: 'गन्ना · ऊस', Tomato: 'टमाटर · टोमॅटो', Potato: 'आलू · बटाटा',
  Onion: 'प्याज · कांदा', Brinjal: 'बैंगन · वांगी', 'Okra (Bhindi)': 'भिंडी', Chilli: 'मिर्च · मिरची',
  Mango: 'आम · आंबा', Banana: 'केला · केळी', Grapes: 'अंगूर · द्राक्षे', Pomegranate: 'अनार · डाळिंब',
  Orange: 'संतरा · संत्री', Papaya: 'पपीता · पपई', Watermelon: 'तरबूज · कलिंगड', Turmeric: 'हल्दी · हळद',
}

function farmLocation(profile) {
  const address = [profile?.village, profile?.taluka, profile?.district, profile?.state]
    .filter((part) => typeof part === 'string' && part.trim())
    .map((part) => part.trim())
    .join(', ')
  return address || profile?.location || profile?.city || ''
}

function profileSeason(profile) {
  const season = profile?.season || ''
  return /kharif/i.test(season) ? 'Kharif' : /rabi/i.test(season) ? 'Rabi' : /zaid|summer/i.test(season) ? 'Zaid' : ''
}

function profileWater(profile) {
  const water = `${profile?.waterAvailability || ''} ${profile?.water || ''}`.toLowerCase()
  if (/\blow\b|limited|scarce|rain[- ]?fed/.test(water)) return 'Low'
  if (/\bhigh\b|abundant|assured/.test(water)) return 'High'
  if (/moderate|borewell|canal|drip|sprinkler|regular|\+/.test(water)) return 'Moderate'
  return ''
}

function optionalNumber(value) {
  if (value === undefined || value === null || String(value).trim() === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

function acreage(value) {
  const match = String(value || '').match(/[\d,]+(?:\.\d+)?/)
  if (!match) return null
  const number = Number(match[0].replace(',', ''))
  return Number.isFinite(number) && number > 0 ? number * (/hectare|\bha\b/i.test(String(value)) ? 2.47105 : 1) : null
}

function districtFromLocation(location, weatherDistrict, profile) {
  const parts = (location || '').split(',').map((part) => part.trim()).filter(Boolean)
  if (parts.length >= 4 && /india/i.test(parts.at(-1))) return parts.at(-3)
  if (parts.length >= 3) return parts.at(-2)
  if (parts.length === 2) return parts[0]
  if (parts.length === 1 && parts[0].toLowerCase() === profile?.village?.trim().toLowerCase()) return profile?.district || weatherDistrict || null
  if (parts.length === 1 && parts[0].toLowerCase() === profile?.district?.trim().toLowerCase()) return parts[0]
  return typeof weatherDistrict === 'string' && weatherDistrict.trim() ? weatherDistrict.trim() : null
}

function forecastSummary(days) {
  const highs = days.map((day) => day.temp).filter(Number.isFinite)
  const lows = days.map((day) => day.low).filter(Number.isFinite)
  const rainfall = days.map((day) => day.rainfallMm).filter(Number.isFinite)
  const forecastTemperature = highs.length || lows.length
    ? {
        min: lows.length ? Math.min(...lows) : Math.min(...highs),
        max: highs.length ? Math.max(...highs) : Math.max(...lows),
      }
    : null
  const period = days.length ? `${days[0].day} to ${days[days.length - 1].day}` : null
  return {
    forecastTemperature,
    forecastRainfall: rainfall.length === days.length && rainfall.length ? rainfall.reduce((sum, value) => sum + value, 0) : null,
    period,
  }
}

function CropCard({
  crop,
  index,
  farmAreaText,
  totalBudget,
  district,
  state,
  isInPlan,
  isCompared,
  onTogglePlan,
  onToggleCompare,
  onMarketLoaded,
}) {
  const [market, setMarket] = useState(null)
  const [marketError, setMarketError] = useState('')
  const [marketLoading, setMarketLoading] = useState(false)
  const intel = crop.intelligence || {}
  const area = acreage(farmAreaText)
  const totalCost = crop.estimated_cost_per_acre != null && area ? Math.round(crop.estimated_cost_per_acre * area) : null

  const loadMarket = async () => {
    setMarketLoading(true)
    setMarketError('')
    try {
      const res = await getBudgetPriceReference({ crop: crop.crop_name, district, state })
      setMarket(res)
      if (res?.records?.[0]?.modal_price && onMarketLoaded) {
        onMarketLoaded(crop.crop_name, res.records[0].modal_price)
      }
    } catch {
      setMarketError('Official mandi prices could not be loaded. Try again later.')
    } finally {
      setMarketLoading(false)
    }
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.06, duration: 0.3 }}
    >
      <GlassCard className={`flex h-full flex-col justify-between p-5 ${index === 0 ? 'ring-2 ring-emerald/35' : ''}`}>
        <div>
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-emerald to-forest text-lg shadow-glow">
                {crop.icon && crop.icon !== '🌱' ? crop.icon : <Sprout className="h-5 w-5 text-white" />}
              </span>
              <div>
                {index === 0 && <span className="text-[10px] font-bold uppercase tracking-wide text-agri">Top match</span>}
                <h3 className="font-display text-base font-bold text-ink">{crop.crop_name}</h3>
                {crop.local_names && <p className="text-[11px] text-ink-soft">{crop.local_names}</p>}
              </div>
            </div>
            <div className="text-right">
              <p className="text-lg font-extrabold text-agri">{crop.recommendation_score || crop.suitability_score}</p>
              <p className="text-[10px] uppercase tracking-wide text-ink-soft">Farm fit score</p>
              <p className="mt-0.5 text-[10px] text-ink-soft">Env fit: {crop.suitability_score}</p>
            </div>
          </div>

          <div className="mt-3 flex flex-wrap gap-1.5">
            {crop.suitable_acres != null && crop.suitable_acres > 0 && (
              <span className="inline-flex rounded-full bg-emerald/15 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-agri">
                Suggested: {crop.suitable_acres} ac
              </span>
            )}
            {crop.local_growing_evidence?.status === 'recorded' && (
              <span className="inline-flex rounded-full bg-emerald/10 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-agri">
                Recorded in district
              </span>
            )}
            {crop.rotation_fit === 'beneficial' && (
              <span className="inline-flex rounded-full bg-emerald/10 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-agri">
                Good rotation
              </span>
            )}
            {crop.rotation_fit === 'caution' && (
              <span className="inline-flex rounded-full bg-amber-500/15 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-amber-700 dark:text-amber-300">
                Rotation caution
              </span>
            )}
          </div>

          <p className="mt-3 text-sm leading-relaxed text-ink">{crop.reason}</p>

          {Array.isArray(crop.why_recommended) && crop.why_recommended.length > 0 && (
            <ul className="mt-3 space-y-1.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3 text-xs text-ink">
              {crop.why_recommended.slice(0, 4).map((point) => (
                <li key={point} className="flex items-start gap-1.5">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-agri" />
                  <span>{point}</span>
                </li>
              ))}
            </ul>
          )}

          {/* Structured Session 3 Crop Intelligence */}
          <div className="mt-3 grid grid-cols-2 gap-2 text-[11px]">
            <div className="rounded-lg bg-[var(--app-surface)] p-2.5">
              <div className="flex items-center justify-between gap-1">
                <strong>Growing duration</strong>
              </div>
              <p className="mt-1 text-ink">{intel.expected_growing_duration?.value || 'Unavailable'}</p>
              <div className="mt-1"><ProvenanceBadge provenance={intel.expected_growing_duration?.provenance} /></div>
            </div>
            <div className="rounded-lg bg-[var(--app-surface)] p-2.5">
              <strong>Expected yield / acre</strong>
              <p className="mt-1 text-ink">{intel.expected_yield_per_acre?.value || 'Unavailable'}</p>
              <div className="mt-1"><ProvenanceBadge provenance={intel.expected_yield_per_acre?.provenance} /></div>
            </div>
            <div className="rounded-lg bg-[var(--app-surface)] p-2.5">
              <strong>Sowing period</strong>
              <p className="mt-1 text-ink">{intel.sowing_period?.value || 'Confirm with KVK'}</p>
            </div>
            <div className="rounded-lg bg-[var(--app-surface)] p-2.5">
              <strong>Harvest window</strong>
              <p className="mt-1 text-ink">{intel.expected_harvest_period?.value || 'Confirm with KVK'}</p>
            </div>
            <div className="rounded-lg bg-[var(--app-surface)] p-2.5">
              <strong>Irrigation needs</strong>
              <p className="mt-1 text-ink">{intel.irrigation_requirements?.value || crop.irrigation_fit}</p>
            </div>
            <div className="rounded-lg bg-[var(--app-surface)] p-2.5">
              <strong>Labour &amp; difficulty</strong>
              <p className="mt-1 text-ink">{intel.labour_requirements?.value || 'Unavailable'}</p>
              {intel.cultivation_difficulty?.value && (
                <p className="mt-0.5 text-[10px] text-ink-soft">{intel.cultivation_difficulty.value}</p>
              )}
              <div className="mt-1"><ProvenanceBadge provenance={intel.labour_requirements?.provenance} /></div>
            </div>
          </div>

          <div className="mt-3 space-y-2 border-t border-[var(--app-border)] pt-3 text-xs leading-relaxed">
            <div>
              <p className="font-bold text-ink-soft">Soil &amp; pH fit</p>
              <p className="mt-0.5 text-ink">{crop.soil_compatibility}</p>
            </div>
            <div>
              <p className="font-bold text-ink-soft">Weather &amp; land notes</p>
              <p className="mt-0.5 text-ink">{crop.weather_compatibility}</p>
              {crop.land_suitability_note && <p className="mt-0.5 text-[11px] text-agri">{crop.land_suitability_note}</p>}
            </div>
            {intel.common_risks?.items?.length > 0 && (
              <div>
                <p className="font-bold text-ink-soft">Common risks ({crop.risk_level} risk)</p>
                <p className="mt-0.5 text-ink-soft">{intel.common_risks.items.slice(0, 2).join(' · ')}</p>
              </div>
            )}
          </div>

          <div className="mt-3 rounded-xl border border-emerald/15 bg-emerald/5 p-3 text-xs text-ink">
            <div className="flex items-center justify-between gap-2">
              <p className="font-bold text-agri">Estimated investment reference</p>
              <ProvenanceBadge provenance={intel.estimated_investment?.provenance || (crop.estimated_cost_per_acre != null ? 'verified_historical_reference' : 'unavailable')} />
            </div>
            {crop.estimated_cost_per_acre != null ? (
              <>
                <p className="mt-1">₹{crop.estimated_cost_per_acre.toLocaleString('en-IN')} / acre · {crop.cost_reference_year} govt reference</p>
                <p className="mt-0.5">For {area ? `${area.toFixed(2)} acres` : 'available land'}: {totalCost != null ? `₹${totalCost.toLocaleString('en-IN')}` : 'enter acreage'}</p>
                {totalBudget && totalCost != null && (
                  <p className={`mt-0.5 font-semibold ${totalCost > totalBudget ? 'text-danger' : 'text-agri'}`}>
                    {totalCost > totalBudget
                      ? `Exceeds budget by ₹${(totalCost - totalBudget).toLocaleString('en-IN')}`
                      : `Within budget · ₹${(totalBudget - totalCost).toLocaleString('en-IN')} left`}
                  </p>
                )}
              </>
            ) : (
              <p className="mt-1 text-ink-soft">Insufficient published cost data for this crop. Confirm quotes locally.</p>
            )}
          </div>

          <div className="mt-3 rounded-xl border border-[var(--app-border)] p-3 text-xs">
            <div className="flex items-center justify-between gap-2">
              <p className="font-bold text-ink">Official mandi price</p>
              <button
                type="button"
                onClick={loadMarket}
                disabled={marketLoading}
                className="rounded-lg border border-emerald/25 px-2.5 py-1 font-semibold text-agri disabled:opacity-50"
              >
                {marketLoading ? 'Loading…' : 'Check price'}
              </button>
            </div>
            {market?.records?.[0] ? (
              <div className="mt-2 text-ink">
                <p>{market.records[0].market} · {market.records[0].arrival_date}</p>
                <p className="mt-1 font-semibold">
                  Modal ₹{market.records[0].modal_price?.toLocaleString('en-IN')} / {market.records[0].unit} · range ₹{market.records[0].min_price?.toLocaleString('en-IN')}–₹{market.records[0].max_price?.toLocaleString('en-IN')}
                </p>
              </div>
            ) : market ? (
              <p className="mt-2 text-ink-soft">{market.message}</p>
            ) : (
              <p className="mt-1 text-ink-soft">Unavailable unless checked against AGMARKNET.</p>
            )}
            {marketError && <p className="mt-2 text-danger">{marketError}</p>}
          </div>
        </div>

        <div className="mt-4 flex flex-wrap gap-2 border-t border-[var(--app-border)] pt-3">
          <button
            type="button"
            onClick={() => onTogglePlan(crop)}
            className={`flex-1 rounded-xl px-3 py-2 text-xs font-semibold transition ${
              isInPlan
                ? 'bg-emerald/15 text-agri border border-emerald/40'
                : 'bg-gradient-to-r from-emerald to-forest text-white shadow-sm'
            }`}
          >
            {isInPlan ? 'In Crop Plan ✓' : 'Select for Plan'}
          </button>
          <button
            type="button"
            onClick={() => onToggleCompare(crop.crop_name)}
            className={`rounded-xl border px-3 py-2 text-xs font-semibold transition ${
              isCompared
                ? 'border-emerald bg-emerald/10 text-agri'
                : 'border-[var(--app-border)] bg-[var(--app-surface)] text-ink hover:border-emerald/40'
            }`}
          >
            {isCompared ? 'Compared ✓' : 'Compare'}
          </button>
        </div>
      </GlassCard>
    </motion.div>
  )
}

export default function CropRecommendationPage() {
  const { user, updateUserProfile } = useAuth()
  const { appMode, isDailyUse, setAppMode } = useAppMode()
  const navigate = useNavigate()
  const { showToast } = useToast()

  const [farmDashboard, setFarmDashboard] = useState(null)
  const [farmLoading, setFarmLoading] = useState(false)
  const [farmError, setFarmError] = useState('')
  const [results, setResults] = useState(null)
  const [requestError, setRequestError] = useState('')
  const [recommendationInputs, setRecommendationInputs] = useState(null)
  const [farmerCrops, setFarmerCrops] = useState([])
  const [cropDraft, setCropDraft] = useState('')
  const [cropSearch, setCropSearch] = useState('')
  const [planCrops, setPlanCrops] = useState([])
  const [allocation, setAllocation] = useState({})
  const [planPlots, setPlanPlots] = useState({})
  const [replacingCropName, setReplacingCropName] = useState(null)
  const [compareSelection, setCompareSelection] = useState([])
  const [verifiedMarketPrices, setVerifiedMarketPrices] = useState({})
  const [planConfirmed, setPlanConfirmed] = useState(false)
  const [applyToAllocations, setApplyToAllocations] = useState(false)

  const [recommendationHistory, setRecommendationHistory] = useState([])
  const [savingPlan, setSavingPlan] = useState(false)
  const [restoredSession, setRestoredSession] = useState(false)
  const savedSessionKey = useRef('')
  const [conversationStep, setConversationStep] = useState(0)

  const { register, handleSubmit, watch, getValues, setValue, formState: { isSubmitting } } = useForm({
    defaultValues: {
      recommendationMode: 'suggest',
      location: farmLocation(user),
      state: user?.state || '',
      district: user?.district || '',
      taluka: user?.taluka || '',
      village: user?.village || '',
      farmArea: !isDailyUse && user?.remainingAcres != null ? `${user.remainingAcres} acres` : (!isDailyUse ? (user?.farmArea || '') : ''),
      season: !isDailyUse ? profileSeason(user) : '',
      soilType: !isDailyUse ? (user?.soilType || '') : '',
      soilPh: '',
      nitrogen: '',
      phosphorus: '',
      potassium: '',
      waterAvailability: !isDailyUse ? profileWater(user) : '',
      cropInterest: '',
      cropDuration: '',
      totalBudget: !isDailyUse ? (user?.totalBudget || '') : '',
      budgetRange: '',
      objective: 'Balanced recommendation',
      previousCrop: '',
      sowingMonth: '',
      irrigationMethod: !isDailyUse ? (user?.irrigationFacilities || user?.waterSource || '') : '',
    },
  })
  const formAnswers = watch()

  const conversationSteps = [
    ['Your farm location', 'Where is your farm? Verify state, district, taluka, and village for weather & district production matching.'],
    ['Available farm land', 'Confirm how much unallocated land you plan to sow across your plots.'],
    ['Crops in mind', 'Optional: pick crops you want to evaluate or compare alongside AI recommendations.'],
    ['Water & irrigation', 'How much water and what irrigation system (drip, sprinkler, canal, borewell, rain-fed) is available?'],
    ['Soil information', 'Share soil type and optional pH/NPK readings. Unknown lab values can be skipped cleanly.'],
    ['Season & rotation', 'Which season are you planning for, and what crop grew previously for rotation checks?'],
    ['Budget & objective', 'Optional cultivation budget and your primary farming objective.'],
  ]

  const cropSearchTerm = cropSearch.trim().toLocaleLowerCase()
  const matchingCropCategories = CROP_CATEGORIES.map(([category, crops]) => [
    category,
    crops.filter((crop) => {
      const searchable = `${crop} ${CROP_LANGUAGE_ALIASES[crop] || ''}`.toLocaleLowerCase()
      return !cropSearchTerm || searchable.includes(cropSearchTerm)
    }),
  ]).filter(([, crops]) => crops.length)

  useEffect(() => {
    let active = true
    const hasToken = Boolean(typeof window !== 'undefined' && localStorage.getItem('agrotech_token'))
    if (isDailyUse) {
      setFarmDashboard(null)
      setFarmError('')
      setFarmLoading(false)
      setRecommendationHistory([])
      return undefined
    }
    if (user || hasToken) {
      setFarmLoading(true)
      setFarmError('')
      getFarmDashboardSummary()
        .then((summary) => {
          if (!active) return
          setFarmDashboard(summary)
          if (summary?.location?.state && !getValues('state')) setValue('state', summary.location.state)
          if (summary?.location?.district && !getValues('district')) setValue('district', summary.location.district)
          if (summary?.location?.taluka && !getValues('taluka')) setValue('taluka', summary.location.taluka)
          if (summary?.location?.village && !getValues('village')) setValue('village', summary.location.village)
          if (summary?.soilAndWater?.soilType && !getValues('soilType')) setValue('soilType', summary.soilAndWater.soilType)
          if ((summary?.soilAndWater?.irrigationFacilities || summary?.soilAndWater?.waterSource) && !getValues('irrigationMethod')) {
            setValue('irrigationMethod', summary.soilAndWater.irrigationFacilities || summary.soilAndWater.waterSource)
          }
          if (summary?.remainingAcres != null && !getValues('farmArea')) {
            setValue('farmArea', `${summary.remainingAcres} acres`)
          }
        })
        .catch(() => {
          if (active) setFarmError('Could not load saved farm profile summary.')
        })
        .finally(() => {
          if (active) setFarmLoading(false)
        })
      getCropRecommendationHistory()
        .then((hist) => {
          if (active) setRecommendationHistory(hist)
        })
        .catch(() => {})
    }
    return () => { active = false }
  }, [isDailyUse, user, getValues, setValue])

  useEffect(() => {
    const session = user?.activeCropRecommendation
    if (restoredSession) return
    if (!session) {
      setRestoredSession(true)
      return
    }
    Object.entries(session.answers || {}).forEach(([key, value]) => setValue(key, value))
    setFarmerCrops(session.farmerCrops || [])
    setPlanCrops(session.planCrops || [])
    setAllocation(session.allocation || {})
    setPlanPlots(session.planPlots || {})
    setRecommendationInputs(session.recommendationInputs || null)
    setResults(session.results || null)
    setConversationStep(session.conversationStep || 0)
    setRestoredSession(true)
  }, [user?.activeCropRecommendation, restoredSession, setValue])

  const saveActiveSession = async (overrides = {}) => {
    const session = {
      answers: getValues(),
      farmerCrops,
      planCrops,
      allocation,
      planPlots,
      recommendationInputs,
      results,
      conversationStep,
      updatedAt: new Date().toISOString(),
      ...overrides,
    }
    try {
      const updated = await updateProfile({ activeCropRecommendation: session })
      updateUserProfile(updated)
    } catch {
      // keep local fallback safely
    }
  }

  useEffect(() => {
    if (!restoredSession) return undefined
    const snapshot = JSON.stringify({
      answers: formAnswers,
      farmerCrops,
      planCrops,
      allocation,
      planPlots,
      recommendationInputs,
      results,
      conversationStep,
    })
    if (snapshot === savedSessionKey.current) return undefined
    const timer = window.setTimeout(() => {
      savedSessionKey.current = snapshot
      saveActiveSession()
    }, 700)
    return () => window.clearTimeout(timer)
  }, [formAnswers, farmerCrops, planCrops, allocation, planPlots, recommendationInputs, results, conversationStep, restoredSession])

  const addFarmerCrop = (cropName = cropDraft) => {
    const name = cropName.trim()
    if (!name || farmerCrops.some((crop) => crop.toLowerCase() === name.toLowerCase())) return
    const next = [...farmerCrops, name]
    setFarmerCrops(next)
    saveActiveSession({ farmerCrops: next })
    setCropDraft('')
  }

  const togglePlanCrop = (crop) => {
    setPlanConfirmed(false)
    setPlanCrops((current) => {
      const exists = current.some((item) => item.crop_name === crop.crop_name)
      if (exists) {
        return current.filter((item) => item.crop_name !== crop.crop_name)
      }
      if (crop.suitable_acres != null && crop.suitable_acres > 0) {
        setAllocation((prev) =>
          prev[crop.crop_name] ? prev : { ...prev, [crop.crop_name]: String(crop.suitable_acres) }
        )
      }
      return [...current, crop]
    })
  }

  const replacePlanCrop = (oldCropName, newCrop) => {
    if (!newCrop || oldCropName === newCrop.crop_name) {
      setReplacingCropName(null)
      return
    }
    setPlanConfirmed(false)
    setPlanCrops((current) => {
      const withoutDup = current.filter((c) => c.crop_name !== newCrop.crop_name)
      return withoutDup.map((c) => (c.crop_name === oldCropName ? newCrop : c))
    })
    setAllocation((prev) => {
      const next = { ...prev }
      if (next[oldCropName] !== undefined && next[newCrop.crop_name] === undefined) {
        next[newCrop.crop_name] = next[oldCropName]
      }
      delete next[oldCropName]
      return next
    })
    setPlanPlots((prev) => {
      const next = { ...prev }
      if (next[oldCropName] !== undefined && next[newCrop.crop_name] === undefined) {
        next[newCrop.crop_name] = next[oldCropName]
      }
      delete next[oldCropName]
      return next
    })
    setReplacingCropName(null)
  }

  const toggleCompareCrop = (cropName) => {
    setCompareSelection((prev) => {
      const exists = prev.some((c) => c.toLowerCase() === cropName.toLowerCase())
      if (exists) return prev.filter((c) => c.toLowerCase() !== cropName.toLowerCase())
      if (prev.length >= 6) return prev
      return [...prev, cropName]
    })
  }

  const farmerPlanOption = (name) => {
    const connectedCrop = results?.recommended_crops?.find((item) => item.crop_name.toLowerCase() === name.toLowerCase())
    return connectedCrop || {
      crop_id: String(name).trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, ''),
      crop_name: name,
      estimated_cost_per_acre: null,
      water_requirement: null,
      risk_level: null,
      recommendation_score: null,
      intelligence: null,
    }
  }

  const farmRemainingFromBackend =
    farmDashboard?.remainingAcres ?? results?.farm_context?.remaining_acres ?? null
  const enteredFarmArea = acreage(recommendationInputs?.farm_area)
  const availableArea = farmRemainingFromBackend != null ? Number(farmRemainingFromBackend) : enteredFarmArea

  const plots = Array.isArray(farmDashboard?.plots)
    ? farmDashboard.plots
    : Array.isArray(results?.farm_context?.plots)
    ? results.farm_context.plots
    : []

  // Remaining plot capacities excluding existing active/planned allocations on each plot
  const existingAllocs = Array.isArray(farmDashboard?.allocations) ? farmDashboard.allocations : []
  const plotCapacityMap = plots.reduce((acc, p) => {
    const usedAlready = existingAllocs
      .filter((a) => a.plotId === p.id && ['active', 'planned'].includes(a.cropStatus))
      .reduce((sum, a) => sum + Number(a.allocatedAcres || 0), 0)
    acc[p.id] = {
      name: p.plotName,
      total: Number(p.acres || 0),
      remaining: Math.max(0, Number(p.acres || 0) - usedAlready),
    }
    return acc
  }, {})

  const plotPlannedTotals = planCrops.reduce((acc, crop) => {
    const pid = planPlots[crop.crop_name]
    const ac = optionalNumber(allocation[crop.crop_name]) || 0
    if (pid && ac > 0) {
      acc[pid] = (acc[pid] || 0) + ac
    }
    return acc
  }, {})

  const plotOverflowErrors = Object.entries(plotPlannedTotals)
    .filter(([pid, used]) => plotCapacityMap[pid] && used > plotCapacityMap[pid].remaining + 0.001)
    .map(([pid, used]) => `${plotCapacityMap[pid].name}: ${used.toFixed(2)} ac exceeds ${plotCapacityMap[pid].remaining.toFixed(2)} ac free`)

  const selectedArea = planCrops.reduce((sum, crop) => sum + (optionalNumber(allocation[crop.crop_name]) || 0), 0)
  const selectedInvestment = planCrops.reduce(
    (sum, crop) => sum + (crop.estimated_cost_per_acre || 0) * (optionalNumber(allocation[crop.crop_name]) || 0),
    0
  )
  const planHasCompleteCostReferences = planCrops.length > 0 && planCrops.every((crop) => Number(crop.estimated_cost_per_acre) > 0)
  const availableBudget = recommendationInputs?.total_budget || 0

  const hasInvalidCropAcre = planCrops.some((crop) => {
    const val = optionalNumber(allocation[crop.crop_name])
    return val === null || val <= 0
  })

  const savePlan = async () => {
    if (!planCrops.length) {
      showToast('Choose one or more crops for the final crop plan.', 'error')
      return null
    }
    if (hasInvalidCropAcre || selectedArea <= 0) {
      showToast('Enter a valid acreage (> 0 acres) for every selected crop.', 'error')
      return null
    }
    if (availableArea != null && selectedArea > availableArea + 0.001) {
      showToast(`Allocated land (${selectedArea.toFixed(2)} ac) exceeds remaining available land (${availableArea.toFixed(2)} ac).`, 'error')
      return null
    }
    if (plotOverflowErrors.length > 0) {
      showToast(plotOverflowErrors[0], 'error')
      return null
    }
    if (!planConfirmed) {
      showToast('Please review and tick the explicit confirmation checkbox before saving your crop plan.', 'error')
      return null
    }

    setSavingPlan(true)
    const finalPlan = planCrops.map((crop) => {
      const pid = planPlots[crop.crop_name] || ''
      const plotMeta = pid ? plotCapacityMap[pid] : null
      const intel = crop.intelligence || {}
      return {
        crop_id: crop.crop_id || String(crop.crop_name || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, ''),
        crop_name: crop.crop_name,
        acres: Number((optionalNumber(allocation[crop.crop_name]) || 0).toFixed(2)),
        unit: 'acres',
        plot_id: pid || null,
        plot_name: plotMeta?.name || null,
        season: recommendationInputs?.season || farmDashboard?.season || '',
        suitability_explanation: crop.reason || (crop.why_recommended || []).join(' '),
        sowing_period: intel.sowing_period?.value || 'Confirm sowing date with district KVK',
        expected_harvest_period: intel.expected_harvest_period?.value || (intel.expected_growing_duration?.value ? `Duration ${intel.expected_growing_duration.value}` : 'Confirm locally'),
        considerations: [crop.rotation_note, crop.irrigation_fit].filter(Boolean).join(' | '),
        investment_per_acre: crop.estimated_cost_per_acre ?? null,
        estimated_investment: crop.estimated_cost_per_acre != null
          ? Math.round(crop.estimated_cost_per_acre * (optionalNumber(allocation[crop.crop_name]) || 0))
          : null,
        cost_reference_year: crop.cost_reference_year ?? null,
        cost_reference_source_url: crop.cost_reference_source_url ?? null,
        expense_breakdown: {
          status: 'insufficient_component_data',
          note: 'Historical benchmark covers total per-acre Cost C only; confirm current local input & labour quotes.',
        },
        water_requirement: crop.water_requirement,
        risk_level: crop.risk_level,
        suitability_score: crop.recommendation_score,
      }
    })

    try {
      const record = await saveCropRecommendation({
        confirmed: true,
        apply_to_allocations: applyToAllocations,
        overwrite_existing_allocations: false,
        farm_details: {
          ...recommendationInputs,
          farmer_name: farmDashboard?.farmerName || user?.name || '',
          total_acres: farmDashboard?.totalAcres ?? null,
          remaining_acres_before_plan: availableArea,
          plots_count: plots.length,
        },
        budget: availableBudget || 0,
        farmer_selected_crops: farmerCrops,
        ai_alternatives: results?.recommended_crops || [],
        final_plan: finalPlan,
        financial_summary: {
          total_investment: planHasCompleteCostReferences ? Math.round(selectedInvestment) : null,
          remaining_budget: planHasCompleteCostReferences && availableBudget ? Math.round(availableBudget - selectedInvestment) : null,
          allocated_acres: Number(selectedArea.toFixed(2)),
          available_acres: availableArea,
          confirmed: true,
        },
      })
      setRecommendationHistory((records) => [record, ...records])
      const updatedSummary = await getFarmDashboardSummary().catch(() => null)
      if (updatedSummary) setFarmDashboard(updatedSummary)
      const budgetPlan = {
        ...user?.budgetPlan,
        recommendationPlan: finalPlan,
        recommendationId: record.id,
        farmerSelectedCrops: farmerCrops,
        aiAlternatives: results?.recommended_crops || [],
        recommendationFarmDetails: recommendationInputs,
        totalBudget: availableBudget || null,
        farmArea: recommendationInputs?.farm_area,
        plannedTotal: planHasCompleteCostReferences ? Math.round(selectedInvestment) : null,
        savedAt: record.createdAt,
      }
      const updated = await updateProfile({
        ...(availableBudget ? { totalBudget: availableBudget } : {}),
        ...(recommendationInputs?.farm_area ? { farmArea: recommendationInputs.farm_area } : {}),
        budgetPlan,
        cropRecommendationInputs: recommendationInputs,
      }).catch(() => null)
      if (updated) updateUserProfile(updated)
      await saveActiveSession({ results, recommendationInputs, planCrops, allocation, planPlots, farmerCrops })
      showToast(
        applyToAllocations
          ? 'Final crop plan saved and added as planned farm allocations!'
          : 'Final crop plan confirmed and saved to history!',
        'success'
      )
      return record
    } catch (error) {
      const detail = error?.response?.data?.detail
      const msg = typeof detail === 'object' ? detail?.message : detail
      showToast(msg || error.message || 'Could not save the crop plan.', 'error')
      return null
    } finally {
      setSavingPlan(false)
    }
  }

  const onSubmit = async (form) => {
    setRequestError('')
    const enteredAcres = acreage(form.farmArea)
    if (!isDailyUse && farmDashboard?.remainingAcres != null) {
      if (farmDashboard.remainingAcres <= 0) {
        setRequestError('You have 0.00 acres of remaining cultivable land (non-cultivable land is excluded). Harvest, archive, or reduce an existing crop allocation in Farm Profile before recommending new crops.')
        return
      }
      if (enteredAcres != null && enteredAcres > farmDashboard.remainingAcres + 0.001) {
        setRequestError(`Entered acreage (${enteredAcres.toFixed(2)} ac) exceeds remaining cultivable land (${farmDashboard.remainingAcres.toFixed(2)} ac). Reduce acreage within your available cultivable limit.`)
        return
      }
    }

    setResults(null)
    setRecommendationInputs(null)
    setPlanConfirmed(false)

    let weather = null
    try {
      const lookupLocation = [form.village, form.taluka, form.district, form.state].filter(Boolean).join(', ') || form.location?.trim()
      if (lookupLocation) weather = await getWeatherSnapshot(lookupLocation)
    } catch {
      // Continue safely with manual/profile details
    }

    const forecast = weather?.forecast || []
    const summary = forecastSummary(forecast)
    const activeExistingCrops = isDailyUse
      ? []
      : existingAllocs
          .filter((a) => ['active', 'planned'].includes(a.cropStatus))
          .map((a) => a.cropName)

    const payload = {
      mode: appMode,
      location: weather?.location || [form.village, form.taluka, form.district, form.state].filter(Boolean).join(', ') || form.location?.trim() || null,
      latitude: weather?.latitude ?? (isDailyUse ? null : (farmDashboard?.location?.latitude ?? null)),
      longitude: weather?.longitude ?? (isDailyUse ? null : (farmDashboard?.location?.longitude ?? null)),
      state_country: weather?.stateCountry || (form.state ? `${form.state}, India` : (!isDailyUse && user?.state ? `${user.state}, India` : null)),
      district: form.district?.trim() || districtFromLocation(form.location, weather?.district, isDailyUse ? null : user),
      taluka: form.taluka?.trim() || null,
      village: form.village?.trim() || null,
      crop_interest: form.recommendationMode === 'evaluate' ? form.cropInterest.trim() : null,
      crop_duration: form.cropDuration || null,
      farmer_objective: form.objective || null,
      sowing_month: form.sowingMonth?.trim() || null,
      previous_crop: form.previousCrop?.trim() || null,
      irrigation_facilities: form.irrigationMethod?.trim() || null,
      irrigation_method: form.irrigationMethod?.trim() || null,
      existing_crops: activeExistingCrops,
      total_farm_acres: isDailyUse ? null : (farmDashboard?.totalAcres ?? null),
      cultivable_acres: isDailyUse ? null : (farmDashboard?.cultivableAcres ?? null),
      non_cultivable_acres: isDailyUse ? null : (farmDashboard?.nonCultivableAcres ?? null),
      occupied_acres: isDailyUse ? null : (farmDashboard?.occupiedAcres ?? null),
      remaining_acres: isDailyUse ? null : (farmDashboard?.remainingAcres ?? null),
      plots: isDailyUse ? [] : plots,
      season: form.season || null,
      soil_type: form.soilType?.trim() || null,
      soil_test_info: isDailyUse ? null : (farmDashboard?.soilTestInfo || user?.soilTestInfo || null),
      soil_ph: optionalNumber(form.soilPh),
      nitrogen: form.nitrogen?.trim() || null,
      phosphorus: form.phosphorus?.trim() || null,
      potassium: form.potassium?.trim() || null,
      water_availability: form.waterAvailability || null,
      farm_area: form.farmArea?.trim() || (!isDailyUse && farmDashboard?.remainingAcres != null ? `${farmDashboard.remainingAcres} acres` : null),
      total_budget: optionalNumber(form.totalBudget) ?? optionalNumber(form.budgetRange),
      temperature: optionalNumber(weather?.current?.temperature),
      humidity: optionalNumber(weather?.current?.humidity),
      rainfall: optionalNumber(weather?.current?.rainfall),
      wind_speed: optionalNumber(weather?.current?.wind),
      weather_condition: weather?.current?.condition || null,
      forecast_rainfall: summary.forecastRainfall,
      forecast_temperature: summary.forecastTemperature,
      forecast_period: summary.period,
    }

    try {
      const recommendationResults = await getCropRecommendations(payload)
      setRecommendationInputs(payload)
      setResults(recommendationResults)
      const topNames = (recommendationResults.recommended_crops || []).slice(0, 3).map((c) => c.crop_name)
      if (topNames.length >= 2) {
        setCompareSelection(topNames)
      }
      await saveActiveSession({ recommendationInputs: payload, results: recommendationResults })
    } catch (error) {
      setRequestError(error.response?.data?.detail || 'The recommendation service is unavailable. Please try again.')
    }
  }

  const allCandidatePool = [
    ...(results?.recommended_crops || []),
    ...farmerCrops
      .filter((name) => !(results?.recommended_crops || []).some((r) => r.crop_name.toLowerCase() === name.toLowerCase()))
      .map((name) => farmerPlanOption(name)),
  ]

  return (
    <div>
      <SectionHeader
        eyebrow={isDailyUse ? 'Daily Use · General Crop Exploration' : 'My Farm · Remaining Cultivable Land Recommendation'}
        title={isDailyUse ? 'General Crop Recommendation Guide' : 'Smart Farm Crop Recommendation & Planner'}
        description={
          isDailyUse
            ? 'Explore general seasonal crop suitability, durations, water/soil requirements, and market checks without accessing or changing private farm records.'
            : 'Recommendations tailored strictly to your remaining cultivable land, excluding non-cultivable acreage and respecting existing crop allocations.'
        }
      />

      {isDailyUse && (
        <GlassCard className="mb-5 flex flex-wrap items-center justify-between gap-3 p-4">
          <div className="text-xs text-ink-soft">
            <strong className="text-ink">Daily Use mode:</strong> General recommendations are shown for exploration and will not read or modify saved farm allocations.
          </div>
          <button
            type="button"
            onClick={() => setAppMode(APP_MODES.MY_FARM)}
            className="rounded-xl border border-emerald/30 bg-emerald/10 px-3 py-1.5 text-xs font-semibold text-agri hover:bg-emerald/15"
          >
            Switch to My Farm
          </button>
        </GlassCard>
      )}

      {!isDailyUse && farmLoading && !farmDashboard && (
        <GlassCard className="mb-5 p-4 text-xs text-ink-soft">Loading your saved land, cultivable area, and crop allocations…</GlassCard>
      )}

      {!isDailyUse && farmError && (
        <GlassCard className="mb-5 border border-amber-500/35 bg-amber-500/10 p-4 text-xs text-ink">{farmError}</GlassCard>
      )}

      {/* Real Connected Farm Land Accounting Bar */}
      {!isDailyUse && farmDashboard && (
        <GlassCard className="mb-5 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald/10 text-agri">
                <Layers className="h-4 w-4" />
              </span>
              <div className="text-xs">
                <p className="font-bold text-ink">
                  Connected Farm Profile: {farmDashboard.farmerName} ({farmDashboard.location?.district || 'District unset'}, {farmDashboard.location?.state || ''})
                </p>
                <p className="text-ink-soft">
                  Total: <strong>{farmDashboard.totalAcres ?? '—'} ac</strong> · Cultivable: <strong>{farmDashboard.cultivableAcres ?? farmDashboard.totalAcres ?? '—'} ac</strong>
                  {farmDashboard.nonCultivableAcres > 0 ? ` (Non-cultivable excluded: ${farmDashboard.nonCultivableAcres} ac)` : ''} · Allocated: <strong>{farmDashboard.occupiedAcres ?? 0} ac</strong> ·{' '}
                  Remaining Cultivable: <strong className={farmDashboard.remainingAcres === 0 ? 'text-danger' : 'text-agri'}>{farmDashboard.remainingAcres != null ? `${farmDashboard.remainingAcres} ac` : '—'}</strong> ·{' '}
                  Plots: <strong>{farmDashboard.plotCount ?? 0}</strong>
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => navigate('/profile')}
              className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1.5 text-xs font-semibold text-ink hover:border-emerald/40 hover:text-agri"
            >
              Update Land &amp; Plots
            </button>
          </div>
          {farmDashboard.remainingAcres != null && farmDashboard.remainingAcres <= 0 && (
            <p className="mt-2 rounded-lg bg-danger/10 px-3 py-2 text-xs font-semibold text-danger">
              0.00 acres of remaining cultivable land available. Free land or harvest an active crop in Farm Profile before adding new crop allocations.
            </p>
          )}
        </GlassCard>
      )}

      {!results ? (
        <GlassCard className="mx-auto max-w-3xl p-5 sm:p-7">
          <div className="mb-6 flex items-center justify-between gap-4">
            <div>
              <p className="text-xs font-bold uppercase tracking-wider text-agri">AgroTech AI farm intake</p>
              <h2 className="mt-1 font-display text-xl font-bold text-ink">{conversationSteps[conversationStep][0]}</h2>
            </div>
            <span className="rounded-full bg-emerald/10 px-3 py-1 text-xs font-bold text-agri">
              {conversationStep + 1} / {conversationSteps.length}
            </span>
          </div>
          <div className="mb-6 h-1.5 overflow-hidden rounded-full bg-[var(--app-border)]">
            <motion.div className="h-full bg-gradient-to-r from-emerald to-forest" animate={{ width: `${((conversationStep + 1) / conversationSteps.length) * 100}%` }} />
          </div>
          <div className="flex items-start gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-emerald/10 text-agri">
              <Sprout className="h-5 w-5" />
            </span>
            <div className="rounded-2xl rounded-tl-sm bg-[var(--app-surface)] px-4 py-3 text-sm text-ink">
              {conversationSteps[conversationStep][1]}
            </div>
          </div>

          <form onSubmit={handleSubmit(onSubmit)} className="mt-6">
            {conversationStep === 0 && (
              <div className="grid gap-3 sm:grid-cols-2">
                {[['state', 'State'], ['district', 'District'], ['taluka', 'Taluka'], ['village', 'Village']].map(([key, text]) => (
                  <label key={key} className={label}>
                    {text}
                    <input className={`mt-1 ${field}`} {...register(key)} />
                  </label>
                ))}
              </div>
            )}

            {conversationStep === 1 && (
              <div className="space-y-3">
                <label className={label}>
                  Available land for new plan (acres)
                  <input className={`mt-1 ${field}`} placeholder="e.g. 4 acres" {...register('farmArea')} />
                </label>
                {farmDashboard?.remainingAcres != null && (
                  <p className="text-xs text-agri">
                    From your saved Farm Profile: <strong>{farmDashboard.remainingAcres} acres</strong> remaining out of {farmDashboard.totalAcres} total acres.
                  </p>
                )}
              </div>
            )}

            {conversationStep === 2 && (
              <div>
                <p className="text-sm text-ink-soft">Optional: select crops you already have in mind to evaluate or compare alongside AI picks.</p>
                <label className={`mt-4 block ${label}`}>
                  Search crops
                  <input value={cropSearch} onChange={(event) => setCropSearch(event.target.value)} className={`mt-1 ${field}`} placeholder="Search in English, हिंदी, or मराठी" />
                </label>
                <div className="mt-3 max-h-72 space-y-2 overflow-y-auto pr-1">
                  {matchingCropCategories.map(([category, crops]) => (
                    <details key={category} open={Boolean(cropSearchTerm)} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)]">
                      <summary className="cursor-pointer px-3 py-2.5 text-sm font-bold text-ink">
                        {category} <span className="text-xs font-normal text-ink-soft">({crops.length})</span>
                      </summary>
                      <div className="flex flex-wrap gap-2 border-t border-[var(--app-border)] p-3">
                        {crops.map((crop) => {
                          const selected = farmerCrops.some((item) => item.toLocaleLowerCase() === crop.toLocaleLowerCase())
                          return (
                            <button
                              key={`${category}-${crop}`}
                              type="button"
                              disabled={selected}
                              onClick={() => addFarmerCrop(crop)}
                              className={`rounded-full border px-3 py-1.5 text-xs font-semibold transition ${
                                selected
                                  ? 'cursor-default border-emerald/20 bg-emerald/10 text-agri opacity-75'
                                  : 'border-[var(--app-border)] bg-white text-ink hover:border-emerald/40 hover:text-agri'
                              }`}
                            >
                              {crop}
                              {CROP_LANGUAGE_ALIASES[crop] ? <span className="ml-1 text-[10px] font-normal text-ink-soft">· {CROP_LANGUAGE_ALIASES[crop]}</span> : ''}
                              {selected ? ' ✓' : ''}
                            </button>
                          )
                        })}
                      </div>
                    </details>
                  ))}
                </div>
                <div className="mt-4 rounded-xl border border-dashed border-emerald/30 bg-emerald/5 p-3">
                  <p className="text-xs font-bold text-agri">Add custom crop</p>
                  <div className="mt-2 flex gap-2">
                    <input
                      value={cropDraft}
                      onChange={(event) => setCropDraft(event.target.value)}
                      onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); addFarmerCrop() } }}
                      className={field}
                      placeholder="Type crop name"
                    />
                    <button type="button" onClick={() => addFarmerCrop()} className="shrink-0 rounded-xl border border-emerald/30 bg-white px-4 text-sm font-semibold text-agri">
                      Add
                    </button>
                  </div>
                </div>
                <div className="mt-4 flex flex-wrap gap-2">
                  {farmerCrops.map((crop) => (
                    <span key={crop} className="rounded-full bg-emerald/10 px-3 py-1.5 text-xs font-semibold text-agri">
                      {crop}{' '}
                      <button
                        type="button"
                        aria-label={`Remove ${crop}`}
                        onClick={() => {
                          const next = farmerCrops.filter((item) => item !== crop)
                          setFarmerCrops(next)
                          saveActiveSession({ farmerCrops: next })
                        }}
                      >
                        ×
                      </button>
                    </span>
                  ))}
                </div>
              </div>
            )}

            {conversationStep === 3 && (
              <div className="space-y-3">
                <div className="flex flex-wrap gap-2">
                  {[['Low', 'Low / rain-fed only'], ['Moderate', 'Moderate / borewell or canal'], ['High', 'High / assured irrigation']].map(([value, text]) => (
                    <button
                      key={value}
                      type="button"
                      onClick={() => setValue('waterAvailability', value)}
                      className={`rounded-xl border px-3 py-2 text-sm ${watch('waterAvailability') === value ? 'border-emerald bg-emerald/10 text-agri' : 'border-[var(--app-border)] text-ink'}`}
                    >
                      {text}
                    </button>
                  ))}
                </div>
                <label className={label}>
                  Irrigation facility
                  <input className={`mt-1 ${field}`} placeholder="e.g. Drip Irrigation, Sprinkler, Canal, Borewell, Rain-fed" {...register('irrigationMethod')} />
                </label>
              </div>
            )}

            {conversationStep === 4 && (
              <div className="grid gap-3 sm:grid-cols-2">
                <label className={label}>Soil type<input className={`mt-1 ${field}`} placeholder="e.g. Black Cotton Soil, Clay Loam" {...register('soilType')} /></label>
                <label className={label}>Soil pH (optional)<input type="number" step="0.1" className={`mt-1 ${field}`} {...register('soilPh')} /></label>
                <label className={label}>Nitrogen (optional)<input className={`mt-1 ${field}`} {...register('nitrogen')} /></label>
                <label className={label}>Phosphorus (optional)<input className={`mt-1 ${field}`} {...register('phosphorus')} /></label>
                <label className={label}>Potassium (optional)<input className={`mt-1 ${field}`} {...register('potassium')} /></label>
              </div>
            )}

            {conversationStep === 5 && (
              <div className="grid gap-3 sm:grid-cols-2">
                <label className={label}>
                  Target Season
                  <select className={`mt-1 ${field}`} {...register('season')}>
                    <option value="">Choose season</option>
                    <option value="Kharif">Kharif</option>
                    <option value="Rabi">Rabi</option>
                    <option value="Zaid">Zaid / Summer</option>
                  </select>
                </label>
                <label className={label}>
                  Crop Duration Preference (optional)
                  <select className={`mt-1 ${field}`} {...register('cropDuration')}>
                    <option value="">Any duration</option>
                    <option value="short">Short duration (≤ 110 days)</option>
                    <option value="medium">Medium duration (90–160 days)</option>
                    <option value="long">Long duration (&gt; 150 days)</option>
                  </select>
                </label>
                <label className={label}>Expected sowing month (optional)<input className={`mt-1 ${field}`} placeholder="e.g. June" {...register('sowingMonth')} /></label>
                <label className={`sm:col-span-2 ${label}`}>
                  Previous crop on this land (for crop rotation checks)
                  <input className={`mt-1 ${field}`} placeholder="e.g. Wheat, Soybean, Cotton" {...register('previousCrop')} />
                </label>
              </div>
            )}

            {conversationStep === 6 && (
              <div className="space-y-3">
                <label className={label}>Total available cultivation budget (₹ — optional)<input type="number" min="1" className={`mt-1 ${field}`} {...register('totalBudget')} /></label>
                <label className={label}>
                  Or choose a budget range
                  <select className={`mt-1 ${field}`} {...register('budgetRange')}>
                    <option value="">Custom / Skip budget</option>
                    <option value="50000">Up to ₹50,000</option>
                    <option value="100000">Up to ₹1,00,000</option>
                    <option value="250000">Up to ₹2,50,000</option>
                    <option value="500000">Up to ₹5,00,000</option>
                  </select>
                </label>
                <label className={label}>
                  Your main objective
                  <select className={`mt-1 ${field}`} {...register('objective')}>
                    <option>Balanced recommendation</option>
                    <option>Low water consumption</option>
                    <option>Low investment</option>
                    <option>Low cultivation risk</option>
                    <option>Maximum potential profit</option>
                  </select>
                </label>
              </div>
            )}

            {requestError && <p role="alert" className="mt-4 rounded-xl bg-danger/12 px-4 py-3 text-sm text-danger">{requestError}</p>}
            <div className="mt-7 flex justify-between gap-3">
              <button
                type="button"
                disabled={conversationStep === 0}
                onClick={() => {
                  const next = conversationStep - 1
                  setConversationStep(next)
                  saveActiveSession({ conversationStep: next })
                }}
                className="rounded-xl border border-[var(--app-border)] px-4 py-2.5 text-sm font-semibold text-ink disabled:opacity-40"
              >
                Back
              </button>
              {conversationStep < conversationSteps.length - 1 ? (
                <button
                  type="button"
                  onClick={() => {
                    const next = conversationStep + 1
                    setConversationStep(next)
                    saveActiveSession({ conversationStep: next })
                  }}
                  className="rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white"
                >
                  Continue <ArrowRight className="ml-1 inline h-4 w-4" />
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-60"
                >
                  {isSubmitting ? 'Analyzing farm conditions…' : 'Generate Smart Recommendations'}
                </button>
              )}
            </div>
          </form>
        </GlassCard>
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <button
              type="button"
              onClick={() => setResults(null)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-4 py-2 text-xs font-semibold text-ink hover:border-emerald/40 hover:text-agri"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Edit farm details
            </button>
          </div>

          {/* Ask farmer instead of guessing if important fields are missing */}
          {Array.isArray(results.missing_information) && results.missing_information.length > 0 && (
            <GlassCard className="border border-amber-500/35 bg-amber-500/10 p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex items-start gap-2.5">
                  <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
                  <div>
                    <p className="font-display text-sm font-bold text-ink">Important Farm Information Needed (Not Guessed)</p>
                    <p className="mt-0.5 text-xs text-ink-soft">
                      To improve suitability accuracy, answer these missing questions instead of relying on partial matches:
                    </p>
                    <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-ink">
                      {results.missing_information.map((m) => (
                        <li key={m.field}>
                          <strong>{m.label}:</strong> {m.question}
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => { setConversationStep(0); setResults(null) }}
                  className="shrink-0 rounded-xl bg-amber-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-amber-700"
                >
                  Complete Details
                </button>
              </div>
            </GlassCard>
          )}

          <GlassCard className="p-5">
            <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">Location, Farm &amp; Climate Analysis</p>
            <h2 className="mt-1 flex items-center gap-2 font-display text-lg font-bold text-ink">
              <MapPin className="h-4 w-4 text-agri" />
              {results.location_analysis.location}
            </h2>
            <p className="mt-1 text-sm text-ink-soft">
              Season: {results.location_analysis.season}
              {results.farm_context?.irrigation_facilities ? ` · Irrigation: ${results.farm_context.irrigation_facilities}` : ''}
              {results.farm_context?.existing_crops?.length ? ` · Existing crops: ${results.farm_context.existing_crops.join(', ')}` : ''}
            </p>
            <p className="mt-3 text-sm leading-relaxed text-ink">{results.location_analysis.climate_summary}</p>
          </GlassCard>

          {results.local_crop_context?.available ? (
            <GlassCard className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">Crops reported in {results.local_crop_context.district}</p>
                  <h2 className="mt-1 font-display text-lg font-bold text-ink">Official district crop production ({results.local_crop_context.latest_year})</h2>
                </div>
                <a className="text-xs font-semibold text-agri underline" href={results.local_crop_context.source_url} target="_blank" rel="noreferrer">
                  View government source
                </a>
              </div>
              <div className="mt-4 grid grid-cols-2 gap-2 md:grid-cols-3">
                {results.local_crop_context.crops.slice(0, 6).map((crop) => (
                  <div key={crop.crop_name} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2.5">
                    <p className="text-sm font-bold text-ink">{crop.crop_name}</p>
                    <p className="mt-0.5 text-xs text-ink-soft">{crop.production_latest.toLocaleString('en-IN')} thousand tonnes</p>
                  </div>
                ))}
              </div>
            </GlassCard>
          ) : (
            <GlassCard className="p-5 text-sm leading-relaxed text-ink-soft">
              {results.local_crop_context?.message || 'District crop-production data is unavailable for this location.'}
            </GlassCard>
          )}

          <div>
            <div className="mb-1 flex items-center gap-2">
              <Sprout className="h-4 w-4 text-agri" />
              <h2 className="font-display text-base font-bold text-ink">Farm-Specific Crop Recommendations &amp; Intelligence</h2>
            </div>
            <p className="mb-3 text-xs leading-relaxed text-ink-soft">
              Scored using your soil, water, irrigation facilities, season, crop rotation, and district evidence. Scores compare suitability only and never guarantee yields or profit.
            </p>
            {results.recommended_crops.length ? (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 xl:grid-cols-3">
                {results.recommended_crops.map((crop, index) => (
                  <CropCard
                    key={crop.crop_name}
                    crop={crop}
                    index={index}
                    farmAreaText={availableArea ? `${availableArea} acres` : recommendationInputs?.farm_area}
                    totalBudget={recommendationInputs?.total_budget}
                    district={recommendationInputs?.district}
                    state={recommendationInputs?.state_country || user?.state}
                    isInPlan={planCrops.some((item) => item.crop_name === crop.crop_name)}
                    isCompared={compareSelection.some((c) => c.toLowerCase() === crop.crop_name.toLowerCase())}
                    onTogglePlan={togglePlanCrop}
                    onToggleCompare={toggleCompareCrop}
                    onMarketLoaded={(cname, modalPrice) =>
                      setVerifiedMarketPrices((prev) => ({ ...prev, [cname]: modalPrice }))
                    }
                  />
                ))}
              </div>
            ) : (
              <GlassCard className="p-5 text-sm leading-relaxed text-ink">
                No reliable crop ranking is available from the supplied details yet. Complete the missing farm information above.
              </GlassCard>
            )}
          </div>

          {/* Side-by-Side Crop Comparison */}
          <CropComparisonPanel
            initialSelected={compareSelection.length >= 2 ? compareSelection : (results.recommended_crops || []).slice(0, 3).map((c) => c.crop_name)}
            farmAcres={availableArea}
            farmContext={{
              state: user?.state || recommendationInputs?.state_country,
              district: recommendationInputs?.district,
              season: recommendationInputs?.season,
              soil_type: recommendationInputs?.soil_type,
              water_availability: recommendationInputs?.water_availability,
              irrigation_facilities: recommendationInputs?.irrigation_facilities,
            }}
            marketPricesByCrop={verifiedMarketPrices}
          />

          {/* Farmer Selection Pool & AI Alternatives */}
          <div className="grid gap-5 lg:grid-cols-2">
            <GlassCard className="p-5">
              <p className="text-xs font-bold uppercase tracking-wide text-agri">Your selected crops</p>
              <h2 className="mt-1 font-display text-lg font-bold text-ink">Farmer choices</h2>
              <div className="mt-4 space-y-2">
                {farmerCrops.length ? (
                  farmerCrops.map((name) => {
                    const crop = farmerPlanOption(name)
                    const added = planCrops.some((item) => item.crop_name === crop.crop_name)
                    return (
                      <div key={name} className="flex items-center justify-between gap-3 rounded-xl bg-[var(--app-surface)] p-3">
                        <div>
                          <p className="text-sm font-bold text-ink">{name}</p>
                          <p className="mt-0.5 text-xs text-ink-soft">
                            {crop.recommendation_score
                              ? `Fit ${crop.recommendation_score} · ₹${crop.estimated_cost_per_acre?.toLocaleString('en-IN') || 'cost unavailable'} / ac`
                              : 'Custom or catalog crop'}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => togglePlanCrop(crop)}
                          className="shrink-0 rounded-lg border border-emerald/30 px-2.5 py-1.5 text-xs font-semibold text-agri"
                        >
                          {added ? 'Remove' : 'Add to Plan'}
                        </button>
                      </div>
                    )
                  })
                ) : (
                  <p className="text-sm text-ink-soft">No pre-selected crops. Select from recommended crops above.</p>
                )}
              </div>
            </GlassCard>

            <GlassCard className="p-5">
              <p className="text-xs font-bold uppercase tracking-wide text-agri">AgroTech AI recommendations</p>
              <h2 className="mt-1 font-display text-lg font-bold text-ink">Quick plan actions</h2>
              <div className="mt-4 space-y-2">
                {results.recommended_crops.map((crop) => (
                  <div key={crop.crop_name} className="flex items-center justify-between gap-3 rounded-xl bg-[var(--app-surface)] p-3">
                    <div>
                      <p className="text-sm font-bold text-ink">{crop.crop_name}</p>
                      <p className="text-xs text-ink-soft">Fit {crop.recommendation_score} · {crop.budget_fit}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => togglePlanCrop(crop)}
                      className="shrink-0 rounded-lg border border-emerald/30 px-2.5 py-1.5 text-xs font-semibold text-agri"
                    >
                      {planCrops.some((item) => item.crop_name === crop.crop_name) ? 'Remove' : 'Add'}
                    </button>
                  </div>
                ))}
              </div>
            </GlassCard>
          </div>

          {/* Multi-Plot Land Allocation & Final Confirmed Crop Plan (My Farm Mode) */}
          {isDailyUse ? (
            <GlassCard className="p-5 text-xs text-ink-soft">
              Want to allocate selected crops to your plots and save an official crop plan? Switch to <strong className="text-ink">My Farm</strong> mode so acreage is validated against your saved cultivable land.
            </GlassCard>
          ) : (
          <GlassCard className="border border-emerald/25 p-5 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] pb-4">
              <div>
                <p className="text-xs font-bold uppercase tracking-wide text-agri">Multi-Plot Land Allocation &amp; Final Plan</p>
                <h2 className="mt-1 font-display text-lg font-bold text-ink">Assign crop acreage across plots</h2>
              </div>
              <div className="flex flex-wrap gap-2 text-xs">
                <span className="rounded-lg bg-[var(--app-surface)] px-3 py-1.5 font-semibold text-ink">
                  Available: {availableArea != null ? `${availableArea.toFixed(2)} ac` : 'Set farm area'}
                </span>
                <span className="rounded-lg bg-emerald/10 px-3 py-1.5 font-semibold text-agri">
                  Planned: {selectedArea.toFixed(2)} ac
                </span>
                {availableArea != null && (
                  <span className="rounded-lg bg-[var(--app-surface)] px-3 py-1.5 font-semibold text-ink">
                    Left after plan: {Math.max(0, availableArea - selectedArea).toFixed(2)} ac
                  </span>
                )}
              </div>
            </div>

            <div className="mt-4 space-y-3">
              {planCrops.length ? (
                planCrops.map((crop) => {
                  const selectedPid = planPlots[crop.crop_name] || ''
                  return (
                    <div key={crop.crop_name} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <p className="font-display text-sm font-bold text-ink">{crop.crop_name}</p>
                          <p className="text-[11px] text-ink-soft">
                            {crop.intelligence?.sowing_period?.value ? `Sowing: ${crop.intelligence.sowing_period.value}` : ''}
                            {crop.estimated_cost_per_acre != null ? ` · ₹${crop.estimated_cost_per_acre.toLocaleString('en-IN')}/ac historical ref` : ''}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => setReplacingCropName(replacingCropName === crop.crop_name ? null : crop.crop_name)}
                            className="inline-flex items-center gap-1 rounded-lg border border-[var(--app-border)] px-2.5 py-1 text-xs font-semibold text-ink hover:border-emerald/40 hover:text-agri"
                          >
                            <RefreshCw className="h-3 w-3" /> Replace
                          </button>
                          <button
                            type="button"
                            onClick={() => togglePlanCrop(crop)}
                            className="rounded-lg border border-danger/30 px-2.5 py-1 text-xs font-semibold text-danger hover:bg-danger/10"
                          >
                            Remove
                          </button>
                        </div>
                      </div>

                      {replacingCropName === crop.crop_name && (
                        <div className="rounded-lg border border-emerald/25 bg-emerald/5 p-3">
                          <p className="mb-2 text-[11px] font-bold text-agri">Replace {crop.crop_name} with:</p>
                          <div className="flex flex-wrap gap-1.5">
                            {allCandidatePool
                              .filter((cand) => cand.crop_name !== crop.crop_name)
                              .map((cand) => (
                                <button
                                  key={cand.crop_name}
                                  type="button"
                                  onClick={() => replacePlanCrop(crop.crop_name, cand)}
                                  className="rounded-full border border-emerald/30 bg-[var(--app-surface)] px-2.5 py-1 text-xs font-semibold text-ink hover:text-agri"
                                >
                                  {cand.crop_name}
                                </button>
                              ))}
                          </div>
                        </div>
                      )}

                      <div className="grid gap-3 sm:grid-cols-2">
                        <label className="text-xs font-semibold text-ink-soft">
                          Allocated acreage (acres) *
                          <input
                            type="number"
                            min="0.01"
                            step="0.01"
                            value={allocation[crop.crop_name] || ''}
                            onChange={(event) => {
                              setPlanConfirmed(false)
                              setAllocation((current) => ({ ...current, [crop.crop_name]: event.target.value }))
                            }}
                            placeholder="e.g. 2.50"
                            className={`mt-1 ${field}`}
                          />
                        </label>
                        <label className="text-xs font-semibold text-ink-soft">
                          Assign farm plot (optional)
                          <select
                            value={selectedPid}
                            onChange={(event) => {
                              setPlanConfirmed(false)
                              setPlanPlots((current) => ({ ...current, [crop.crop_name]: event.target.value }))
                            }}
                            className={`mt-1 ${field}`}
                          >
                            <option value="">Farm-level (any remaining land)</option>
                            {plots.map((p) => {
                              const cap = plotCapacityMap[p.id]
                              return (
                                <option key={p.id} value={p.id}>
                                  {p.plotName} ({cap ? `${cap.remaining.toFixed(2)} of ${cap.total} ac free` : `${p.acres} ac`})
                                </option>
                              )
                            })}
                          </select>
                        </label>
                      </div>
                    </div>
                  )
                })
              ) : (
                <p className="text-sm text-ink-soft">Add crops above to allocate land across plots and generate your Final Crop Plan.</p>
              )}
            </div>

            {planCrops.length > 0 && availableArea != null && selectedArea > availableArea + 0.001 && (
              <div className="mt-4 rounded-xl bg-danger/10 p-3 text-sm text-danger">
                Planned area ({selectedArea.toFixed(2)} ac) exceeds available unallocated land ({availableArea.toFixed(2)} ac). Reduce crop acreage before saving.
              </div>
            )}
            {plotOverflowErrors.length > 0 && (
              <div className="mt-3 rounded-xl bg-danger/10 p-3 text-sm text-danger">
                Plot capacity exceeded — {plotOverflowErrors.join('; ')}.
              </div>
            )}

            {/* Final Crop Plan Summary Preview & Explicit Confirmation Gate */}
            {planCrops.length > 0 && (
              <div className="mt-5 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-4 space-y-3 text-xs">
                <p className="font-display text-sm font-bold text-ink">Final Crop Plan Review</p>
                <div className="grid gap-2 sm:grid-cols-2 text-ink-soft">
                  <p><strong>Farmer &amp; Location:</strong> {farmDashboard?.farmerName || user?.name || 'Farmer'} · {results.location_analysis.location}</p>
                  <p><strong>Season &amp; Soil:</strong> {results.location_analysis.season} · {recommendationInputs?.soil_type || 'Soil unspecified'}</p>
                  <p><strong>Irrigation &amp; Water:</strong> {recommendationInputs?.irrigation_facilities || recommendationInputs?.water_availability || 'Unspecified'}</p>
                  <p><strong>Selected Acreage:</strong> {selectedArea.toFixed(2)} acres across {planCrops.length} crop(s)</p>
                </div>
                <div className="space-y-1.5 border-t border-[var(--app-border)] pt-2">
                  {planCrops.map((crop) => {
                    const pid = planPlots[crop.crop_name]
                    const pName = pid && plotCapacityMap[pid] ? plotCapacityMap[pid].name : 'Farm-level'
                    return (
                      <div key={crop.crop_name} className="rounded-lg bg-[var(--app-surface)] px-3 py-2">
                        <p className="font-semibold text-ink">
                          {crop.crop_name} — {optionalNumber(allocation[crop.crop_name]) ?? 0} acres ({pName})
                        </p>
                        <p className="text-[11px] text-ink-soft">
                          Sowing: {crop.intelligence?.sowing_period?.value || 'Confirm locally'} · Harvest: {crop.intelligence?.expected_harvest_period?.value || 'Confirm locally'}
                        </p>
                        <p className="text-[11px] text-ink-soft">
                          Why it fits: {crop.reason || 'Selected by farmer'}
                        </p>
                      </div>
                    )
                  })}
                </div>

                <label className="flex items-start gap-2.5 pt-2 cursor-pointer text-ink">
                  <input
                    type="checkbox"
                    checked={applyToAllocations}
                    onChange={(e) => setApplyToAllocations(e.target.checked)}
                    className="mt-0.5 h-4 w-4 rounded border-emerald text-agri"
                  />
                  <span>
                    Also create <strong>planned</strong> crop allocations in my Farm Profile (preserves existing active allocations without overwriting).
                  </span>
                </label>

                <label className="flex items-start gap-2.5 cursor-pointer text-ink font-semibold">
                  <input
                    type="checkbox"
                    checked={planConfirmed}
                    onChange={(e) => setPlanConfirmed(e.target.checked)}
                    className="mt-0.5 h-4 w-4 rounded border-emerald text-agri"
                  />
                  <span>
                    I explicitly confirm this final crop plan, acreage distribution, and understand reference costs/yields require local KVK verification and are not profit guarantees.
                  </span>
                </label>
              </div>
            )}

            <div className="mt-4 flex flex-wrap gap-3">
              <button
                type="button"
                disabled={savingPlan || !planCrops.length || !planConfirmed}
                onClick={savePlan}
                className="rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-50"
              >
                {savingPlan ? 'Saving plan…' : 'Confirm & Save Final Crop Plan'}
              </button>
              <button
                type="button"
                disabled={savingPlan || !planCrops.length || !planConfirmed}
                onClick={async () => {
                  const record = await savePlan()
                  if (record?.id) navigate(`/budget?recommendationId=${encodeURIComponent(record.id)}`)
                }}
                className="rounded-xl border border-emerald/30 px-5 py-2.5 text-sm font-semibold text-agri disabled:opacity-50"
              >
                Confirm, Save &amp; Open Budget Optimizer
              </button>
            </div>
          </GlassCard>
          )}

          {recommendationHistory.length > 0 && (
            <GlassCard className="p-5">
              <p className="text-xs font-bold uppercase tracking-wide text-agri">Confirmed plan history</p>
              <h2 className="mt-1 font-display text-lg font-bold text-ink">Saved Final Crop Plans ({recommendationHistory.length})</h2>
              <div className="mt-4 space-y-2.5">
                {recommendationHistory.slice(0, 6).map((record) => {
                  const items = record.final_plan || record.finalPlan || []
                  const fin = record.financial_summary || record.financialSummary || {}
                  return (
                    <div key={record.id} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3.5 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-bold text-ink">
                          {items.map((item) => `${item.crop_name} (${item.acres} ac${item.plot_name ? ` · ${item.plot_name}` : ''})`).join(', ') || 'Saved plan'}
                        </p>
                        <span className="rounded-full bg-emerald/10 px-2 py-0.5 text-[10px] font-bold text-agri">
                          Confirmed · {fin.allocated_acres ?? items.reduce((s, i) => s + Number(i.acres || 0), 0)} ac
                        </span>
                      </div>
                      <p className="mt-1 text-ink-soft">
                        Saved {new Date(record.createdAt).toLocaleString()}
                        {fin.total_investment != null ? ` · ₹${fin.total_investment.toLocaleString('en-IN')} historical investment ref` : ''}
                      </p>
                    </div>
                  )
                })}
              </div>
            </GlassCard>
          )}

          {!!results.warnings.length && (
            <GlassCard className="p-5">
              <h3 className="flex items-center gap-2 font-display text-sm font-bold text-[var(--app-primary-dark)]">
                <AlertTriangle className="h-4 w-4 text-lime" /> Information gaps &amp; agricultural cautions
              </h3>
              <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink">
                {results.warnings.map((warning) => <li key={warning}>{warning}</li>)}
              </ul>
            </GlassCard>
          )}

          <GlassCard className="p-5">
            <h3 className="font-display text-sm font-bold text-ink">Practical next steps</h3>
            <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink-soft">
              {results.farmer_advice.map((advice) => <li key={advice}>{advice}</li>)}
            </ul>
          </GlassCard>
        </div>
      )}
    </div>
  )
}

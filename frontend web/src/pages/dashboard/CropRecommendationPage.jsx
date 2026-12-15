import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { motion } from 'framer-motion'
import { AlertTriangle, ArrowRight, MapPin, RotateCcw, Sprout } from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { getCropRecommendations } from '../../services/cropService.js'
import { getBudgetPriceReference } from '../../services/budgetService.js'
import { getWeatherSnapshot } from '../../services/weatherService.js'
import { getCropRecommendationHistory, saveCropRecommendation, updateProfile } from '../../services/farmerService.js'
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
  const address = [profile?.village, profile?.district, profile?.state]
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
  if (/\blow\b|limited|scarce|rain[- ]fed/.test(water)) return 'Low'
  if (/\bhigh\b|abundant|assured/.test(water)) return 'High'
  if (/moderate|borewell|canal|drip|regular|\+/.test(water)) return 'Moderate'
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

function CropCard({ crop, index, farmAreaText, totalBudget, district, state }) {
  const [market, setMarket] = useState(null)
  const [marketError, setMarketError] = useState('')
  const [marketLoading, setMarketLoading] = useState(false)
  const areaMatch = String(farmAreaText || '').match(/([0-9]+(?:\.[0-9]+)?)/)
  const area = areaMatch ? Number(areaMatch[1]) * (/hectare|\bha\b/i.test(farmAreaText) ? 2.47105 : 1) : null
  const totalCost = crop.estimated_cost_per_acre != null && area ? Math.round(crop.estimated_cost_per_acre * area) : null
  const loadMarket = async () => {
    setMarketLoading(true); setMarketError('')
    try { setMarket(await getBudgetPriceReference({ crop: crop.crop_name, district, state })) }
    catch { setMarketError('Official mandi prices could not be loaded. Try again later.') }
    finally { setMarketLoading(false) }
  }
  return (
    <motion.div
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.08, duration: 0.35 }}
    >
      <GlassCard className={`h-full p-5 ${index === 0 ? 'ring-2 ring-emerald/35' : ''}`}>
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-emerald to-forest shadow-glow">
              <Sprout className="h-5 w-5 text-white" />
            </span>
            <div>
              {index === 0 && <span className="text-[10px] font-bold uppercase tracking-wide text-agri">Top match</span>}
              <h3 className="font-display text-base font-bold text-ink">{crop.crop_name}</h3>
            </div>
          </div>
          <div className="text-right">
            <p className="text-lg font-extrabold text-agri">{crop.recommendation_score || crop.suitability_score}</p>
            <p className="text-[10px] uppercase tracking-wide text-ink-soft">Recommendation fit</p>
            <p className="mt-1 text-[10px] text-ink-soft">Environmental fit: {crop.suitability_score}</p>
          </div>
        </div>

        {crop.local_growing_evidence?.status === 'recorded' && (
          <span className="mt-3 inline-flex rounded-full bg-emerald/10 px-2.5 py-1 text-[10px] font-bold uppercase tracking-wide text-agri">Recorded locally</span>
        )}
        <p className="mt-4 text-sm leading-relaxed text-ink">{crop.reason}</p>
        <div className="mt-4 space-y-3 border-t border-[var(--app-border)] pt-3 text-xs leading-relaxed">
          <div><p className="font-bold text-ink-soft">Soil fit</p><p className="mt-0.5 text-ink">{crop.soil_compatibility}</p></div>
          <div><p className="font-bold text-ink-soft">Water need</p><p className="mt-0.5 text-ink">{crop.water_requirement}</p></div>
          <div><p className="font-bold text-ink-soft">Weather fit</p><p className="mt-0.5 text-ink">{crop.weather_compatibility}</p></div>
          <div><p className="font-bold text-ink-soft">Suitable conditions</p><p className="mt-0.5 text-ink">{crop.ideal_conditions_match}</p></div>
          {crop.local_growing_evidence?.status === 'recorded' && (
            <div><p className="font-bold text-ink-soft">District production evidence</p><p className="mt-0.5 text-ink">{crop.local_growing_evidence.production_latest.toLocaleString('en-IN')} thousand tonnes in {crop.local_growing_evidence.year}.</p></div>
          )}
        </div>
        <p className="mt-4 rounded-lg bg-[var(--app-surface)] px-3 py-2 text-xs font-semibold text-ink">
          Risk level: <span className={crop.risk_level === 'high' ? 'text-danger' : crop.risk_level === 'medium' ? 'text-lime' : 'text-agri'}>{crop.risk_level}</span>
        </p>
        <div className="mt-3 rounded-xl border border-emerald/15 bg-emerald/5 p-3 text-xs text-ink">
          <p className="font-bold text-agri">Cultivation investment reference</p>
          {crop.estimated_cost_per_acre != null ? <><p className="mt-1">₹{crop.estimated_cost_per_acre.toLocaleString('en-IN')} / acre · {crop.cost_reference_year} historical government cost reference</p><p className="mt-1">Estimated for entered area: {totalCost != null ? `₹${totalCost.toLocaleString('en-IN')}` : 'enter area to calculate'}</p>{totalBudget && totalCost != null && <p className={`mt-1 font-semibold ${totalCost > totalBudget ? 'text-danger' : 'text-agri'}`}>{totalCost > totalBudget ? `Exceeds available budget by ₹${(totalCost-totalBudget).toLocaleString('en-IN')}` : `Within available budget · ₹${(totalBudget-totalCost).toLocaleString('en-IN')} remaining`}</p>}</> : <p className="mt-1">Insufficient published cost data for a reliable estimate.</p>}
          <p className="mt-1 text-ink-soft">Production, selling price, revenue, profit and ROI: insufficient verified yield and current local price data. No earnings estimate is shown.</p>
        </div>
        <div className="mt-3 rounded-xl border border-[var(--app-border)] p-3 text-xs">
          <div className="flex items-center justify-between gap-2"><p className="font-bold text-ink">Official mandi price reference</p><button type="button" onClick={loadMarket} disabled={marketLoading} className="rounded-lg border border-emerald/25 px-2.5 py-1 font-semibold text-agri disabled:opacity-50">{marketLoading ? 'Loading…' : 'Check price'}</button></div>
          {market?.records?.[0] ? <div className="mt-2 text-ink"><p>{market.records[0].market} · {market.records[0].arrival_date}</p><p className="mt-1 font-semibold">Modal ₹{market.records[0].modal_price?.toLocaleString('en-IN')} / {market.records[0].unit} · range ₹{market.records[0].min_price?.toLocaleString('en-IN')}–₹{market.records[0].max_price?.toLocaleString('en-IN')}</p><p className="mt-1 text-ink-soft">{market.message}</p></div> : market && <p className="mt-2 text-ink-soft">{market.message}</p>}
          {marketError && <p className="mt-2 text-danger">{marketError}</p>}
        </div>
        <div className="mt-3 grid grid-cols-2 gap-2 text-[11px]">
          <p className="rounded-lg bg-[var(--app-surface)] p-2"><strong>Growing duration</strong><br />Insufficient crop-calendar data</p>
          <p className="rounded-lg bg-[var(--app-surface)] p-2"><strong>Seasonal water quantity</strong><br />Insufficient verified crop-water data</p>
          <p className="rounded-lg bg-[var(--app-surface)] p-2"><strong>Weather / water risk</strong><br />{crop.risk_level} · based on supplied farm fit</p>
          <p className="rounded-lg bg-[var(--app-surface)] p-2"><strong>Pest / disease / market risk</strong><br />Insufficient regional evidence</p>
        </div>
      </GlassCard>
    </motion.div>
  )
}

export default function CropRecommendationPage() {
  const { user, updateUserProfile } = useAuth()
  const navigate = useNavigate()
  const { showToast } = useToast()
  const [results, setResults] = useState(null)
  const [requestError, setRequestError] = useState('')
  const [recommendationInputs, setRecommendationInputs] = useState(null)
  const [farmerCrops, setFarmerCrops] = useState([])
  const [cropDraft, setCropDraft] = useState('')
  const [cropSearch, setCropSearch] = useState('')
  const [planCrops, setPlanCrops] = useState([])
  const [allocation, setAllocation] = useState({})
  const [recommendationHistory, setRecommendationHistory] = useState([])
  const [savingPlan, setSavingPlan] = useState(false)
  const [restoredSession, setRestoredSession] = useState(false)
  const savedSessionKey = useRef('')
  const [conversationStep, setConversationStep] = useState(0)
  const { register, handleSubmit, watch, getValues, setValue, formState: { isSubmitting } } = useForm({
    defaultValues: {
      recommendationMode: 'suggest',
      location: farmLocation(user),
      state: user?.state || '', district: user?.district || '', taluka: user?.taluka || '', village: user?.village || '',
      farmArea: user?.farmArea || '',
      season: profileSeason(user),
      soilType: user?.soilType || '',
      soilPh: '',
      nitrogen: '',
      phosphorus: '',
      potassium: '',
      waterAvailability: profileWater(user),
      cropInterest: '',
      totalBudget: user?.totalBudget || '',
      budgetRange: '',
      objective: 'Balanced recommendation', previousCrop: '', sowingMonth: '', irrigationMethod: '',
    },
  })
  const formAnswers = watch()

  const conversationSteps = [
    ['Your farm location', 'Where is your farm? Add the state, district, taluka, and village for weather and market matching.'],
    ['Your farm area', 'How much land do you plan to cultivate? You can use acres or hectares.'],
    ['Crops in mind', 'How many crops are you considering? Add each crop you want to compare.'],
    ['Water and irrigation', 'How much water is available for this season?'],
    ['Soil information', 'Share soil details if you know them. You can skip any unknown test values.'],
    ['Season and planning', 'Which season are you planning for, and what crop was grown previously?'],
    ['Budget and objective', 'What is your total cultivation budget, and what matters most for your plan?'],
  ]
  const cropSearchTerm = cropSearch.trim().toLocaleLowerCase()
  const matchingCropCategories = CROP_CATEGORIES.map(([category, crops]) => [category, crops.filter((crop) => {
    const searchable = `${crop} ${CROP_LANGUAGE_ALIASES[crop] || ''}`.toLocaleLowerCase()
    return !cropSearchTerm || searchable.includes(cropSearchTerm)
  })]).filter(([, crops]) => crops.length)

  useEffect(() => {
    getCropRecommendationHistory().then(setRecommendationHistory).catch(() => {})
  }, [])

  useEffect(() => {
    const session = user?.activeCropRecommendation
    if (restoredSession) return
    if (!session) { setRestoredSession(true); return }
    Object.entries(session.answers || {}).forEach(([key, value]) => setValue(key, value))
    setFarmerCrops(session.farmerCrops || [])
    setPlanCrops(session.planCrops || [])
    setAllocation(session.allocation || {})
    setRecommendationInputs(session.recommendationInputs || null)
    setResults(session.results || null)
    setConversationStep(session.conversationStep || 0)
    setRestoredSession(true)
  }, [user?.activeCropRecommendation, restoredSession, setValue])

  const saveActiveSession = async (overrides = {}) => {
    const session = {
      answers: getValues(), farmerCrops, planCrops, allocation, recommendationInputs, results,
      conversationStep, updatedAt: new Date().toISOString(), ...overrides,
    }
    try {
      const updated = await updateProfile({ activeCropRecommendation: session })
      updateUserProfile(updated)
    } catch { /* local profile fallback in updateProfile retains the active session */ }
  }

  useEffect(() => {
    if (!restoredSession) return undefined
    const snapshot = JSON.stringify({ answers: formAnswers, farmerCrops, planCrops, allocation, recommendationInputs, results, conversationStep })
    if (snapshot === savedSessionKey.current) return undefined
    const timer = window.setTimeout(() => {
      savedSessionKey.current = snapshot
      saveActiveSession()
    }, 700)
    return () => window.clearTimeout(timer)
  }, [formAnswers, farmerCrops, planCrops, allocation, recommendationInputs, results, conversationStep, restoredSession])

  const addFarmerCrop = (cropName = cropDraft) => {
    const name = cropName.trim()
    if (!name || farmerCrops.some((crop) => crop.toLowerCase() === name.toLowerCase())) return
    const next = [...farmerCrops, name]
    setFarmerCrops(next)
    saveActiveSession({ farmerCrops: next })
    setCropDraft('')
  }

  const togglePlanCrop = (crop) => {
    setPlanCrops((current) => current.some((item) => item.crop_name === crop.crop_name)
      ? current.filter((item) => item.crop_name !== crop.crop_name)
      : [...current, crop])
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
    }
  }

  const selectedArea = Object.values(allocation).reduce((sum, value) => sum + (optionalNumber(value) || 0), 0)
  const availableArea = acreage(recommendationInputs?.farm_area)
  const selectedInvestment = planCrops.reduce((sum, crop) => sum + (crop.estimated_cost_per_acre || 0) * (optionalNumber(allocation[crop.crop_name]) || 0), 0)
  const planHasCompleteCostReferences = planCrops.every((crop) => Number(crop.estimated_cost_per_acre) > 0)
  const availableBudget = recommendationInputs?.total_budget || 0

  const savePlan = async () => {
    if (!planCrops.length) { showToast('Choose one or more crops for the final plan.', 'error'); return false }
    if (!availableArea || selectedArea <= 0) { showToast('Allocate land to each selected crop before saving.', 'error'); return false }
    if (selectedArea > availableArea + 0.001) { showToast('Allocated land exceeds your available farm area.', 'error'); return false }
    setSavingPlan(true)
    const finalPlan = planCrops.map((crop) => ({
      crop_id: crop.crop_id || String(crop.crop_name || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, ''),
      crop_name: crop.crop_name,
      acres: optionalNumber(allocation[crop.crop_name]) || 0,
      unit: 'acres',
      investment_per_acre: crop.estimated_cost_per_acre ?? null,
      estimated_investment: Math.round((crop.estimated_cost_per_acre || 0) * (optionalNumber(allocation[crop.crop_name]) || 0)),
      cost_reference_year: crop.cost_reference_year ?? null,
      cost_source_url: crop.cost_reference_source_url ?? null,
      expense_breakdown: {
        status: 'insufficient_component_data',
        note: 'The connected official reference provides a total cultivation-cost benchmark. It does not provide a verified crop-wise split for seed, land preparation, nutrients, plant protection, irrigation, labour, machinery, harvest, and transport.',
      },
      water_requirement: crop.water_requirement, risk_level: crop.risk_level, suitability_score: crop.recommendation_score,
    }))
    try {
      const record = await saveCropRecommendation({ farm_details: recommendationInputs, budget: availableBudget, farmer_selected_crops: farmerCrops, ai_alternatives: results.recommended_crops, final_plan: finalPlan, financial_summary: { total_investment: planHasCompleteCostReferences ? Math.round(selectedInvestment) : null, remaining_budget: planHasCompleteCostReferences ? Math.round(availableBudget - selectedInvestment) : null, allocated_acres: selectedArea, available_acres: availableArea } })
      setRecommendationHistory((records) => [record, ...records])
      const budgetPlan = { ...(user?.budgetPlan || {}), recommendationPlan: finalPlan, recommendationId: record.id, farmerSelectedCrops: farmerCrops, aiAlternatives: results.recommended_crops, recommendationFarmDetails: recommendationInputs, totalBudget: availableBudget, farmArea: recommendationInputs.farm_area, plannedTotal: planHasCompleteCostReferences ? Math.round(selectedInvestment) : null, savedAt: record.createdAt }
      const updated = await updateProfile({ totalBudget: availableBudget, farmArea: recommendationInputs.farm_area, budgetPlan, cropRecommendationInputs: recommendationInputs })
      updateUserProfile(updated)
      await saveActiveSession({ results, recommendationInputs, planCrops, allocation, farmerCrops })
      showToast('Final crop plan saved. Opening Budget Optimizer…', 'success')
      return record
    } catch (error) { showToast(error.response?.data?.detail || error.message || 'Could not save the crop plan.', 'error'); return null }
    finally { setSavingPlan(false) }
  }

  const onSubmit = async (form) => {
    setRequestError('')
    setResults(null)
    setRecommendationInputs(null)
    if (!(optionalNumber(form.totalBudget) ?? optionalNumber(form.budgetRange))) {
      setRequestError('Enter your available cultivation budget or select a budget range before requesting recommendations.')
      return
    }
    let weather = null
    try {
      const lookupLocation = [form.village, form.taluka, form.district, form.state].filter(Boolean).join(', ') || form.location?.trim()
      if (lookupLocation) weather = await getWeatherSnapshot(lookupLocation)
    } catch {
      // Continue with farmer-entered details and let the result mark weather as unavailable.
    }

    const forecast = weather?.forecast || []
    const summary = forecastSummary(forecast)
    const payload = {
      location: weather?.location || [form.village, form.taluka, form.district, form.state].filter(Boolean).join(', ') || form.location?.trim() || null,
      latitude: weather?.latitude ?? null,
      longitude: weather?.longitude ?? null,
      state_country: weather?.stateCountry || (user?.state ? `${user.state}, India` : null),
      district: form.district?.trim() || districtFromLocation(form.location, weather?.district, user),
      crop_interest: form.recommendationMode === 'evaluate' ? form.cropInterest.trim() : null,
      farmer_objective: form.objective || null,
      sowing_month: form.sowingMonth?.trim() || null,
      previous_crop: form.previousCrop?.trim() || null,
      irrigation_method: form.irrigationMethod?.trim() || null,
      season: form.season || null,
      soil_type: form.soilType?.trim() || null,
      soil_ph: optionalNumber(form.soilPh),
      nitrogen: form.nitrogen?.trim() || null,
      phosphorus: form.phosphorus?.trim() || null,
      potassium: form.potassium?.trim() || null,
      water_availability: form.waterAvailability || null,
      farm_area: form.farmArea?.trim() || null,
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
      await saveActiveSession({ recommendationInputs: payload, results: recommendationResults })
    } catch (error) {
      setRequestError(error.response?.data?.detail || 'The recommendation service is unavailable. Please try again.')
    }
  }

  return (
    <div>
      <SectionHeader
        eyebrow="AI Crop Recommendation"
        title="Match a crop to your farm conditions"
        description="Rank crops using your field conditions and recent official crop-production data for your district when available. Set and optimize your farm budget in AI Budget Optimizer."
      />

      {!results ? (
        <GlassCard className="mx-auto max-w-3xl p-5 sm:p-7">
          <div className="mb-6 flex items-center justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-wider text-agri">AgroTech AI conversation</p><h2 className="mt-1 font-display text-xl font-bold text-ink">{conversationSteps[conversationStep][0]}</h2></div><span className="rounded-full bg-emerald/10 px-3 py-1 text-xs font-bold text-agri">{conversationStep + 1} / {conversationSteps.length}</span></div>
          <div className="mb-6 h-1.5 overflow-hidden rounded-full bg-[var(--app-border)]"><motion.div className="h-full bg-gradient-to-r from-emerald to-forest" animate={{ width: `${((conversationStep + 1) / conversationSteps.length) * 100}%` }} /></div>
          <div className="flex items-start gap-3"><span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-emerald/10 text-agri"><Sprout className="h-5 w-5" /></span><div className="rounded-2xl rounded-tl-sm bg-[var(--app-surface)] px-4 py-3 text-sm text-ink">{conversationSteps[conversationStep][1]}</div></div>
          <form onSubmit={handleSubmit(onSubmit)} className="mt-6">
            {conversationStep === 0 && <div className="grid gap-3 sm:grid-cols-2">{[['state','State'],['district','District'],['taluka','Taluka'],['village','Village']].map(([key, text]) => <label key={key} className={label}>{text}<input className={`mt-1 ${field}`} {...register(key)} /></label>)}</div>}
            {conversationStep === 1 && <label className={label}>Farm area<input className={`mt-1 ${field}`} placeholder="e.g. 4 acres or 2 hectares" {...register('farmArea')} /></label>}
            {conversationStep === 2 && <div>
              <p className="text-sm text-ink-soft">Search and choose every crop you are considering. There is no selection limit; AI alternatives are added later separately.</p>
              <label className={`mt-4 block ${label}`}>Search crops<input value={cropSearch} onChange={(event) => setCropSearch(event.target.value)} className={`mt-1 ${field}`} placeholder="Search in English, हिंदी, or मराठी" /></label>
              <div className="mt-3 max-h-72 space-y-2 overflow-y-auto pr-1">
                {matchingCropCategories.map(([category, crops]) => <details key={category} open={Boolean(cropSearchTerm)} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)]">
                  <summary className="cursor-pointer px-3 py-2.5 text-sm font-bold text-ink">{category} <span className="text-xs font-normal text-ink-soft">({crops.length})</span></summary>
                  <div className="flex flex-wrap gap-2 border-t border-[var(--app-border)] p-3">{crops.map((crop) => { const selected = farmerCrops.some((item) => item.toLocaleLowerCase() === crop.toLocaleLowerCase()); return <button key={`${category}-${crop}`} type="button" disabled={selected} onClick={() => addFarmerCrop(crop)} className={`rounded-full border px-3 py-1.5 text-xs font-semibold transition ${selected ? 'cursor-default border-emerald/20 bg-emerald/10 text-agri opacity-75' : 'border-[var(--app-border)] bg-white text-ink hover:border-emerald/40 hover:text-agri'}`}>{crop}{CROP_LANGUAGE_ALIASES[crop] ? <span className="ml-1 text-[10px] font-normal text-ink-soft">· {CROP_LANGUAGE_ALIASES[crop]}</span> : ''}{selected ? ' ✓' : ''}</button>})}</div>
                </details>)}
                {!matchingCropCategories.length && <p className="rounded-xl bg-[var(--app-surface)] p-3 text-sm text-ink-soft">No listed crop matches this search. Add it below as a custom crop.</p>}
              </div>
              <div className="mt-4 rounded-xl border border-dashed border-emerald/30 bg-emerald/5 p-3"><p className="text-xs font-bold text-agri">Other / Add custom crop</p><div className="mt-2 flex gap-2"><input value={cropDraft} onChange={(event) => setCropDraft(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); addFarmerCrop() } }} className={field} placeholder="Type a crop not in the list" /><button type="button" onClick={() => addFarmerCrop()} className="shrink-0 rounded-xl border border-emerald/30 bg-white px-4 text-sm font-semibold text-agri">Add</button></div></div>
              <div className="mt-4 flex flex-wrap gap-2">{farmerCrops.map((crop) => <span key={crop} className="rounded-full bg-emerald/10 px-3 py-1.5 text-xs font-semibold text-agri">{crop} <button type="button" aria-label={`Remove ${crop}`} onClick={() => { const next = farmerCrops.filter((item) => item !== crop); setFarmerCrops(next); saveActiveSession({ farmerCrops: next }) }}>×</button></span>)}</div>
            </div>}
            {conversationStep === 3 && <div className="space-y-3"><div className="flex flex-wrap gap-2">{[['Low','Low / rain-fed only'],['Moderate','Moderate / limited irrigation'],['High','High / reliable irrigation']].map(([value, text]) => <button key={value} type="button" onClick={() => setValue('waterAvailability', value)} className={`rounded-xl border px-3 py-2 text-sm ${watch('waterAvailability') === value ? 'border-emerald bg-emerald/10 text-agri' : 'border-[var(--app-border)] text-ink'}`}>{text}</button>)}</div><label className={label}>Irrigation method (optional)<input className={`mt-1 ${field}`} placeholder="e.g. drip, canal, borewell" {...register('irrigationMethod')} /></label></div>}
            {conversationStep === 4 && <div className="grid gap-3 sm:grid-cols-2"><label className={label}>Soil type<input className={`mt-1 ${field}`} {...register('soilType')} /></label><label className={label}>Soil pH (optional)<input type="number" step="0.1" className={`mt-1 ${field}`} {...register('soilPh')} /></label><label className={label}>Nitrogen (optional)<input className={`mt-1 ${field}`} {...register('nitrogen')} /></label><label className={label}>Phosphorus (optional)<input className={`mt-1 ${field}`} {...register('phosphorus')} /></label><label className={label}>Potassium (optional)<input className={`mt-1 ${field}`} {...register('potassium')} /></label></div>}
            {conversationStep === 5 && <div className="grid gap-3 sm:grid-cols-2"><label className={label}>Season<select className={`mt-1 ${field}`} {...register('season')}><option value="">Choose</option><option>Kharif</option><option>Rabi</option><option>Zaid</option></select></label><label className={label}>Expected sowing month (optional)<input className={`mt-1 ${field}`} placeholder="e.g. June" {...register('sowingMonth')} /></label><label className={label}>Previous crop (optional)<input className={`mt-1 ${field}`} {...register('previousCrop')} /></label></div>}
            {conversationStep === 6 && <div className="space-y-3"><label className={label}>Total available cultivation budget (₹)<input type="number" min="1" className={`mt-1 ${field}`} {...register('totalBudget')} /></label><label className={label}>Or choose a budget range<select className={`mt-1 ${field}`} {...register('budgetRange')}><option value="">Custom amount above</option><option value="50000">Up to ₹50,000</option><option value="100000">Up to ₹1,00,000</option><option value="250000">Up to ₹2,50,000</option><option value="500000">Up to ₹5,00,000</option></select></label><label className={label}>Your main objective<select className={`mt-1 ${field}`} {...register('objective')}><option>Balanced recommendation</option><option>Maximum potential profit</option><option>Low investment</option><option>Low water consumption</option><option>Low cultivation risk</option></select></label></div>}
            {requestError && <p role="alert" className="mt-4 rounded-xl bg-danger/12 px-4 py-3 text-sm text-danger">{requestError}</p>}
            <div className="mt-7 flex justify-between gap-3"><button type="button" disabled={conversationStep === 0} onClick={() => { const next = conversationStep - 1; setConversationStep(next); saveActiveSession({ conversationStep: next }) }} className="rounded-xl border border-[var(--app-border)] px-4 py-2.5 text-sm font-semibold text-ink disabled:opacity-40">Back</button>{conversationStep < conversationSteps.length - 1 ? <button type="button" onClick={() => { const next = conversationStep + 1; setConversationStep(next); saveActiveSession({ conversationStep: next }) }} className="rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white">Continue <ArrowRight className="ml-1 inline h-4 w-4" /></button> : <button type="submit" disabled={isSubmitting} className="rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-60">{isSubmitting ? 'Analyzing farm conditions…' : 'Analyze my farm'}</button>}</div>
          </form>
        </GlassCard>
      ) : (
        <div>
          <div className="mb-4 flex justify-end">
            <button onClick={() => setResults(null)} className="inline-flex items-center gap-1.5 text-sm font-semibold text-ink-soft hover:text-agri">
              <RotateCcw className="h-3.5 w-3.5" /> Edit farm details
            </button>
          </div>

          <GlassCard className="mb-5 p-5">
            <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">Location & climate analysis</p>
            <h2 className="mt-1 flex items-center gap-2 font-display text-lg font-bold text-ink"><MapPin className="h-4 w-4 text-agri" />{results.location_analysis.location}</h2>
            <p className="mt-1 text-sm text-ink-soft">Season: {results.location_analysis.season}</p>
            <p className="mt-3 text-sm leading-relaxed text-ink">{results.location_analysis.climate_summary}</p>
          </GlassCard>

          {results.local_crop_context?.available ? (
            <GlassCard className="mb-5 p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">Crops reported in {results.local_crop_context.district}</p>
                  <h2 className="mt-1 font-display text-lg font-bold text-ink">Recent district production</h2>
                  <p className="mt-1 text-xs text-ink-soft">Official crop output for {results.local_crop_context.latest_year}; district-level data, not live field planting reports.</p>
                </div>
                <a className="text-xs font-semibold text-agri underline" href={results.local_crop_context.source_url} target="_blank" rel="noreferrer">View government source</a>
              </div>
              <div className="mt-4 grid grid-cols-2 gap-2 md:grid-cols-3">
                {results.local_crop_context.crops.slice(0, 6).map((crop) => (
                  <div key={crop.crop_name} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2.5">
                    <p className="text-sm font-bold text-ink">{crop.crop_name}</p>
                    <p className="mt-0.5 text-xs text-ink-soft">{crop.production_latest.toLocaleString('en-IN')} thousand tonnes</p>
                  </div>
                ))}
              </div>
              <p className="mt-3 text-[11px] leading-relaxed text-ink-soft">The figures show recorded production, not the number of farmers or what is being planted this season.</p>
            </GlassCard>
          ) : (
            <GlassCard className="mb-5 p-5 text-sm leading-relaxed text-ink-soft">
              {results.local_crop_context?.message || 'District crop-production data is unavailable for this location.'}
            </GlassCard>
          )}

          {results.crop_interest_assessment && (
            <GlassCard className="mb-5 border border-[var(--app-border)] bg-[var(--app-surface)] p-5">
              <p className="text-xs font-bold uppercase tracking-wide text-agri">Your crop in mind</p>
              <h2 className="mt-1 font-display text-xl font-extrabold text-ink">{results.crop_interest_assessment.crop_name}</h2>
              {results.crop_interest_assessment.status === 'not_in_starter_profiles' ? (
                <p className="mt-2 text-sm leading-relaxed text-ink">{results.crop_interest_assessment.reason} Please ask your local KVK or agriculture officer for crop-specific requirements.</p>
              ) : (
                <>
                  <p className="mt-2 text-sm leading-relaxed text-ink">{results.crop_interest_assessment.reason}</p>
                  {results.crop_interest_assessment.field_fit ? (
                    <div className="mt-4 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
                      <p className="text-sm font-bold text-agri">Field fit: {results.crop_interest_assessment.field_fit.suitability_score}</p>
                      <p className="mt-1 text-sm leading-relaxed text-ink">{results.crop_interest_assessment.field_fit.reason}</p>
                      <div className="mt-3 grid gap-3 text-xs sm:grid-cols-2">
                        <div><p className="font-bold text-ink-soft">Soil fit</p><p className="mt-0.5 text-ink">{results.crop_interest_assessment.field_fit.soil_compatibility}</p></div>
                        <div><p className="font-bold text-ink-soft">Water need</p><p className="mt-0.5 text-ink">{results.crop_interest_assessment.field_fit.water_requirement}</p></div>
                        <div><p className="font-bold text-ink-soft">Weather fit</p><p className="mt-0.5 text-ink">{results.crop_interest_assessment.field_fit.weather_compatibility}</p></div>
                      </div>
                    </div>
                  ) : (
                    <p className="mt-2 text-sm text-[var(--app-primary-dark)]">There is not enough farm information for a reliable field-fit score yet.</p>
                  )}
                  {results.crop_interest_assessment.crop_information && (
                    <div className="mt-4 grid gap-3 rounded-xl bg-[var(--app-surface)] p-4 text-xs sm:grid-cols-2">
                      <div><p className="font-bold text-ink-soft">Suitable seasons</p><p className="mt-0.5 text-ink">{results.crop_interest_assessment.crop_information.suitable_seasons.join(', ')}</p></div>
                      <div><p className="font-bold text-ink-soft">General climate</p><p className="mt-0.5 text-ink">{results.crop_interest_assessment.crop_information.climate}</p></div>
                      <div><p className="font-bold text-ink-soft">General soil needs</p><p className="mt-0.5 text-ink">{results.crop_interest_assessment.crop_information.ideal_soil}</p></div>
                      <div><p className="font-bold text-ink-soft">Water needs</p><p className="mt-0.5 text-ink">{results.crop_interest_assessment.crop_information.water_requirement}</p></div>
                      {results.crop_interest_assessment.crop_information.broad_ph_range && <div><p className="font-bold text-ink-soft">Broad pH range</p><p className="mt-0.5 text-ink">{results.crop_interest_assessment.crop_information.broad_ph_range.join('–')}</p></div>}
                    </div>
                  )}
                </>
              )}
            </GlassCard>
          )}

          {results.best_crop.crop_name && (
            <GlassCard className="mb-5 border border-[var(--app-border)] bg-[var(--app-surface)] p-5">
              <p className="text-xs font-bold uppercase tracking-wide text-agri">Top ranked option</p>
              <h2 className="mt-1 font-display text-xl font-extrabold text-ink">{results.best_crop.crop_name}</h2>
              <p className="mt-2 text-sm leading-relaxed text-ink">{results.best_crop.reason}</p>
              <p className="mt-2 text-xs leading-relaxed text-ink-soft">Expected conditions: {results.best_crop.expected_conditions}</p>
            </GlassCard>
          )}

          <div className="mb-1 flex items-center gap-2">
            <Sprout className="h-4 w-4 text-agri" />
            <h2 className="font-display text-base font-bold text-ink">Ranked crop options</h2>
          </div>
          {user?.currentCrop && <p className="mb-3 text-xs text-ink-soft">Currently selected for your farm: <span className="font-semibold text-agri">{user.currentCrop}</span></p>}
          <p className="mb-3 text-xs leading-relaxed text-ink-soft">Rank order uses environmental fit and district production evidence when available. Budget planning and historical cost comparisons are now in AI Budget Optimizer.</p>
          {results.recommended_crops.length ? (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 xl:grid-cols-3">
              {results.recommended_crops.map((crop, index) => <CropCard key={crop.crop_name} crop={crop} index={index} farmAreaText={recommendationInputs?.farm_area} totalBudget={recommendationInputs?.total_budget} district={recommendationInputs?.district} state={user?.state} />)}
            </div>
          ) : (
            <GlassCard className="p-5 text-sm leading-relaxed text-ink">No reliable crop ranking is available from the details supplied. Review the warnings and add the missing field information.</GlassCard>
          )}

          <div className="mt-7 grid gap-5 lg:grid-cols-2">
            <GlassCard className="p-5"><p className="text-xs font-bold uppercase tracking-wide text-agri">Your selected crops</p><h2 className="mt-1 font-display text-lg font-bold text-ink">Farmer choices</h2><div className="mt-4 space-y-2">{farmerCrops.length ? farmerCrops.map((name) => { const crop = farmerPlanOption(name); const connectedCrop = results.recommended_crops.find((item) => item.crop_name.toLowerCase() === name.toLowerCase()); const added = planCrops.some((item) => item.crop_name === crop.crop_name); return <div key={name} className="flex items-center justify-between gap-3 rounded-xl bg-[var(--app-surface)] p-3"><div><p className="text-sm font-bold text-ink">{name}</p><p className="mt-1 text-xs text-ink-soft">{connectedCrop ? `Suitability ${connectedCrop.recommendation_score} · ${connectedCrop.water_requirement} water · ₹${connectedCrop.estimated_cost_per_acre?.toLocaleString('en-IN') || 'insufficient data'} / acre` : 'Insufficient connected crop profile data. You may add it, but a verified cost reference is required before saving a budget plan.'}</p></div><button type="button" onClick={() => togglePlanCrop(crop)} className="shrink-0 rounded-lg border border-emerald/30 px-2.5 py-1.5 text-xs font-semibold text-agri">{added ? 'Remove' : 'Add'}</button></div> }) : <p className="text-sm text-ink-soft">No farmer-selected crops were added.</p>}</div></GlassCard>
            <GlassCard className="p-5"><p className="text-xs font-bold uppercase tracking-wide text-agri">AgroTech AI alternatives</p><h2 className="mt-1 font-display text-lg font-bold text-ink">Recommended crop options</h2><div className="mt-4 space-y-2">{results.recommended_crops.map((crop) => <div key={crop.crop_name} className="flex items-center justify-between gap-3 rounded-xl bg-[var(--app-surface)] p-3"><div><p className="text-sm font-bold text-ink">{crop.crop_name}</p><p className="text-xs text-ink-soft">Fit {crop.recommendation_score} · {crop.budget_fit}</p></div><button type="button" onClick={() => togglePlanCrop(crop)} className="shrink-0 rounded-lg border border-emerald/30 px-2.5 py-1.5 text-xs font-semibold text-agri">{planCrops.some((item) => item.crop_name === crop.crop_name) ? 'Remove' : 'Add'}</button></div>)}</div></GlassCard>
          </div>

          <GlassCard className="mt-5 border border-emerald/20 p-5">
            <p className="text-xs font-bold uppercase tracking-wide text-agri">Final crop plan and land allocation</p><h2 className="mt-1 font-display text-lg font-bold text-ink">Allocate your available land</h2><p className="mt-1 text-xs text-ink-soft">Available: {availableArea ? `${availableArea.toFixed(2)} acres` : 'enter a farm area'} · allocated: {selectedArea.toFixed(2)} acres</p>
            <div className="mt-4 space-y-3">{planCrops.length ? planCrops.map((crop) => <div key={crop.crop_name} className="grid items-center gap-3 rounded-xl bg-[var(--app-surface)] p-3 sm:grid-cols-[1fr_150px]"><p className="font-semibold text-ink">{crop.crop_name}</p><label className="text-xs text-ink-soft">Land (acres)<input type="number" min="0" step="0.1" value={allocation[crop.crop_name] || ''} onChange={(event) => setAllocation((current) => ({ ...current, [crop.crop_name]: event.target.value }))} className="mt-1 w-full rounded-lg border border-[var(--app-border)] bg-white px-2 py-2 text-sm text-ink" /></label></div>) : <p className="text-sm text-ink-soft">Add crops from either comparison column to create a final plan.</p>}</div>
            {planCrops.length > 0 && selectedArea > (availableArea || 0) && <div className="mt-4 rounded-xl bg-danger/10 p-3 text-sm text-danger">Allocated area exceeds your available farm area. Adjust the land amounts before saving.</div>}
            <div className="mt-4 flex flex-wrap gap-3"><button type="button" disabled={savingPlan || !planCrops.length} onClick={savePlan} className="rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-50">{savingPlan ? 'Saving plan…' : 'Save final crop plan'}</button><button type="button" disabled={savingPlan || !planCrops.length} onClick={async () => { const record = await savePlan(); if (record?.id) navigate(`/budget?recommendationId=${encodeURIComponent(record.id)}`) }} className="rounded-xl border border-emerald/30 px-5 py-2.5 text-sm font-semibold text-agri disabled:opacity-50">Save Final Crop Plan & Continue to Budget Optimizer</button></div>
          </GlassCard>

          {recommendationHistory.length > 0 && <GlassCard className="mt-5 p-5"><p className="text-xs font-bold uppercase tracking-wide text-agri">Recommendation history</p><h2 className="mt-1 font-display text-lg font-bold text-ink">Saved crop plans</h2><div className="mt-4 space-y-2">{recommendationHistory.slice(0, 6).map((record) => <div key={record.id} className="rounded-xl bg-[var(--app-surface)] p-3 text-sm"><p className="font-semibold text-ink">{record.final_plan?.map((item) => item.crop_name).join(', ') || 'Saved recommendation'}</p><p className="mt-1 text-xs text-ink-soft">{new Date(record.createdAt).toLocaleString()} · ₹{record.financial_summary?.total_investment?.toLocaleString('en-IN') || 0} estimated investment</p></div>)}</div></GlassCard>}


          {!!results.warnings.length && (
            <GlassCard className="mt-5 p-5">
              <h3 className="flex items-center gap-2 font-display text-sm font-bold text-[var(--app-primary-dark)]"><AlertTriangle className="h-4 w-4 text-lime" /> Information gaps and cautions</h3>
              <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink">
                {results.warnings.map((warning) => <li key={warning}>{warning}</li>)}
              </ul>
            </GlassCard>
          )}

          <GlassCard className="mt-5 p-5">
            <h3 className="font-display text-sm font-bold text-ink">Practical next steps</h3>
            <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink-soft">
              {results.farmer_advice.map((advice) => <li key={advice}>{advice}</li>)}
            </ul>
          </GlassCard>
          <p className="mt-3 text-[11px] leading-relaxed text-ink-soft">Recommendation fit is a comparison, not a yield or profit forecast. Cost references are historical; check current input prices and sowing advice with your district KVK or agriculture department.</p>
        </div>
      )}
    </div>
  )
}

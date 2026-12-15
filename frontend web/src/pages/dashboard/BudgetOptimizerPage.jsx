import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { ExternalLink, RefreshCw, Wallet } from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import StatsCard from '../../components/shared/StatsCard.jsx'
import MetricBar from '../../components/shared/MetricBar.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { areaAcres, estimateBudget, getBudgetPriceReference, getCropBudgetReference } from '../../services/budgetService.js'
import { getFarmerCropGuide } from '../../services/knowledgeService.js'
import { getCropRecommendation, getCropRecommendationHistory, updateProfile } from '../../services/farmerService.js'

const field = 'w-full rounded-xl border border-[var(--app-border)] bg-white px-3.5 py-2.5 text-sm text-ink placeholder:text-ink-soft/50 shadow-sm focus:border-emerald focus:outline-none'
const label = 'mb-1.5 block text-xs font-semibold text-ink-soft'
const rupees = (value) => `₹${Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
const budgetBarTones = ['from-agri to-emerald', 'from-sky to-emerald', 'from-wheat to-earth', 'from-emerald to-forest', 'from-red-400 to-rose-500', 'from-lime to-lime']
const EMPTY_OBJECT = Object.freeze({})

function cropLocation(user) {
  return user?.weatherLocation || user?.cropRecommendationInputs?.location || [user?.village, user?.district, user?.state].filter(Boolean).join(', ')
}

function locationParts(location, user) {
  const parts = String(location || '').split(',').map((part) => part.trim()).filter(Boolean)
  const district = parts.length >= 2 ? parts.at(-2) : user?.district
  const state = parts.length >= 2 ? parts.at(-1) : user?.state
  return { district, state }
}

function cropBudgetState(location, user) {
  const parts = String(location || '').split(',').map((part) => part.trim()).filter(Boolean)
  const normalize = (value) => String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase()
  const indiaIndex = parts.findIndex((part) => normalize(part) === 'india')
  if (indiaIndex > 0) return parts[indiaIndex - 1]

  const profileState = String(user?.state || '').trim()
  const locationState = parts.find((part) => normalize(part) === normalize(profileState))
  if (locationState) return locationState
  if (profileState) return profileState
  return parts.length >= 3 ? parts.at(-1) : (parts.at(-1) || '')
}

function nearbySearchUrl(query, location) {
  const search = `${query}${location?.trim() ? ` near ${location.trim()}` : ''}`
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(search)}`
}

function savedCategoryCost(plan, category) {
  if (plan[`${category}Cost`] !== undefined) return plan[`${category}Cost`]
  const quantity = Number(plan[`${category}Quantity`])
  const rate = Number(plan[`${category}UnitPrice`])
  return quantity > 0 && rate > 0 ? String(Math.round(quantity * rate)) : ''
}

function laborCostFor(inputs = {}) {
  const workers = Number(inputs.laborWorkerCount)
  const period = Number(inputs.laborPayMode === 'monthly' ? inputs.laborMonths : inputs.laborDays)
  const dailyRate = Number(inputs.laborDailyRate)
  const daysPerPeriod = inputs.laborPayMode === 'monthly' ? 30 : 1
  return workers > 0 && period > 0 && dailyRate > 0 ? String(Math.round(workers * period * daysPerPeriod * dailyRate)) : ''
}

function suggestedLaborPlan(area, cropCategory) {
  if (!area || area <= 0) return null
  const category = String(cropCategory || '').toLowerCase()
  // Planning estimate only: small crews for broad-acre crops, more hand work
  // for vegetables and fruit. Farmers can replace both values with their plan.
  const workersPerAcre = /vegetable|fruit|horticulture/.test(category) ? 2 : 1
  const daysPerAcre = /vegetable|fruit|horticulture/.test(category) ? 3 : 2
  return {
    workers: Math.max(1, Math.ceil(area * workersPerAcre)),
    days: Math.max(1, Math.ceil(area * daysPerAcre)),
  }
}

function budgetAllocationWeights(cropCategory) {
  const category = String(cropCategory || '').toLowerCase()
  if (/vegetable/.test(category)) return [10, 18, 6, 8, 22, 8, 12, 8, 4, 4]
  if (/fruit|horticulture/.test(category)) return [7, 15, 6, 7, 25, 12, 8, 12, 4, 4]
  return [12, 22, 10, 5, 18, 8, 8, 10, 4, 3]
}

export default function BudgetOptimizerPage() {
  const { user, updateUserProfile } = useAuth()
  const [searchParams] = useSearchParams()
  const requestedRecommendationId = searchParams.get('recommendationId')
  const storedPlan = user?.budgetPlan || {}
  const [planRecords, setPlanRecords] = useState([])
  const [selectedRecommendation, setSelectedRecommendation] = useState(null)
  const [planLoadState, setPlanLoadState] = useState('loading')
  const [planLoadError, setPlanLoadError] = useState('')
  const savedPlan = useMemo(() => {
    if (!selectedRecommendation) return {}
    const details = selectedRecommendation.farm_details || {}
    const summary = selectedRecommendation.financial_summary || {}
    return {
      ...storedPlan,
      recommendationId: selectedRecommendation.id,
      recommendationPlan: Array.isArray(selectedRecommendation.final_plan) ? selectedRecommendation.final_plan : [],
      recommendationFarmDetails: details,
      farmerSelectedCrops: selectedRecommendation.farmer_selected_crops || [],
      aiAlternatives: selectedRecommendation.ai_alternatives || [],
      totalBudget: selectedRecommendation.budget ?? storedPlan.totalBudget,
      farmArea: details.farm_area ?? storedPlan.farmArea,
      plannedTotal: summary.total_investment ?? storedPlan.plannedTotal,
    }
  }, [selectedRecommendation, storedPlan])
  const transferredCropPlan = Array.isArray(savedPlan.recommendationPlan) ? savedPlan.recommendationPlan : []
  const transferredPlanBudget = Number(savedPlan.plannedTotal) > 0 ? Number(savedPlan.plannedTotal) : null
  const isTransferredPlanBudget = Boolean(transferredPlanBudget)
  const savedRecommendation = user?.cropRecommendationInputs || EMPTY_OBJECT
  const [marketData, setMarketData] = useState(null)
  const [marketLoading, setMarketLoading] = useState(false)
  const [marketError, setMarketError] = useState('')
  const [savedMessage, setSavedMessage] = useState('')
  const [saveError, setSaveError] = useState('')
  const [cropGuide, setCropGuide] = useState(null)
  const [cropEstimate, setCropEstimate] = useState(null)
  const [cropEstimateState, setCropEstimateState] = useState('idle')
  const [cropEstimateError, setCropEstimateError] = useState('')
  const [expandedCrop, setExpandedCrop] = useState(null)
  const [showLocalCosts, setShowLocalCosts] = useState(false)
  const [planCostReferences, setPlanCostReferences] = useState({})
  const [planCostsLoading, setPlanCostsLoading] = useState(false)
  const initialFarmerBudget = savedPlan.farmerBudget
    ?? (savedPlan.budgetMode === 'ai' ? (savedRecommendation.total_budget ?? '') : (user?.totalBudget ?? savedRecommendation.total_budget ?? ''))
  const { register, handleSubmit, watch, setValue, formState: { isSubmitting } } = useForm({
    defaultValues: {
      budgetMode: savedPlan.budgetMode || (savedPlan.farmerBudget || user?.totalBudget ? 'farmer' : 'ai'),
      farmerBudget: initialFarmerBudget,
      farmArea: user?.farmArea || savedPlan.farmArea || savedRecommendation.farm_area || '',
      cropName: user?.currentCrop || savedPlan.cropName || savedRecommendation.crop_interest || '',
      location: cropLocation(user) || savedPlan.location || '',
      seedCost: savedCategoryCost(savedPlan, 'seed'),
      fertilizerCost: savedCategoryCost(savedPlan, 'fertilizer'),
      tractorCost: savedCategoryCost(savedPlan, 'tractor'),
      sowingCost: savedCategoryCost(savedPlan, 'sowing'),
      harvestingCost: savedCategoryCost(savedPlan, 'harvesting'),
      transportCost: savedCategoryCost(savedPlan, 'transport'),
      laborCost: savedPlan.laborCost ?? (Number(savedPlan.laborDailyRate) > 0 && Number(savedPlan.laborPersonDays) > 0 ? String(Math.round(Number(savedPlan.laborDailyRate) * Number(savedPlan.laborPersonDays))) : ''),
      laborPayMode: savedPlan.laborPayMode || 'daily',
      laborWorkerCount: savedPlan.laborWorkerCount ?? (Number(savedPlan.laborPersonDays) > 0 ? 1 : ''),
      laborDays: savedPlan.laborDays ?? savedPlan.laborPersonDays ?? '',
      laborDailyRate: savedPlan.laborDailyRate ?? (Number(savedPlan.laborMonthlyRate) > 0 ? String(Number(savedPlan.laborMonthlyRate) / 30) : ''),
      laborMonths: savedPlan.laborMonths ?? '',
      irrigationCost: savedCategoryCost(savedPlan, 'irrigation'),
      pesticideCost: savedCategoryCost(savedPlan, 'pesticide'),
      otherCost: savedPlan.otherCost ?? (Array.isArray(savedPlan.otherItems) ? String(savedPlan.otherItems.reduce((sum, item) => sum + Math.max(0, Number(item.amount) || 0), 0) || '') : ''),
    },
  })
  const values = watch()

  useEffect(() => {
    if (!transferredCropPlan.length) { setPlanCostReferences({}); return undefined }
    let active = true
    setPlanCostsLoading(true)
    const state = selectedRecommendation?.farm_details?.state_country || user?.state || ''
    Promise.all(transferredCropPlan.map(async (item) => {
      const key = item.crop_id || item.crop_name
      const acresForCrop = Number(item.acres)
      if (!item.crop_name || !(acresForCrop > 0)) return [key, { status: 'unavailable' }]
      try {
        const reference = await getCropBudgetReference({ crop: item.crop_name, farmArea: `${acresForCrop} acres`, state })
        const perAcre = Number(reference.cost_per_acre)
        const total = Number(reference.total_reference_cost)
        return [key, perAcre > 0 && total > 0 ? { status: 'ready', perAcre, total, year: reference.reference_year, sourceUrl: reference.source_url } : { status: 'unavailable' }]
      } catch {
        return [key, { status: 'unavailable' }]
      }
    })).then((entries) => {
      if (active) setPlanCostReferences(Object.fromEntries(entries))
    }).finally(() => { if (active) setPlanCostsLoading(false) })
    return () => { active = false }
  }, [selectedRecommendation?.id, user?.state])

  const planBudgetRows = useMemo(() => transferredCropPlan.map((item) => {
    const key = item.crop_id || item.crop_name
    const fetched = planCostReferences[key]
    const savedTotal = Number(item.estimated_investment)
    const savedPerAcre = Number(item.investment_per_acre)
    return {
      ...item,
      key,
      status: fetched?.status || (savedTotal > 0 ? 'ready' : 'loading'),
      perAcre: fetched?.perAcre || (savedPerAcre > 0 ? savedPerAcre : null),
      total: fetched?.total || (savedTotal > 0 ? savedTotal : null),
      year: fetched?.year || item.cost_reference_year || null,
      sourceUrl: fetched?.sourceUrl || item.cost_source_url || null,
    }
  }), [transferredCropPlan, planCostReferences])
  const completePlanBudget = planBudgetRows.length > 0 && planBudgetRows.every((item) => Number(item.total) > 0)
  const calculatedPlanBudget = completePlanBudget ? planBudgetRows.reduce((sum, item) => sum + item.total, 0) : null

  const loadSavedPlans = async () => {
    setPlanLoadState('loading')
    setPlanLoadError('')
    try {
      const preferredId = requestedRecommendationId || storedPlan.recommendationId
      const [records, preferredRecord] = await Promise.all([
        getCropRecommendationHistory(),
        preferredId ? getCropRecommendation(preferredId).catch(() => null) : Promise.resolve(null),
      ])
      setPlanRecords(records)
      const selected = preferredRecord || records.find((record) => record.id === preferredId) || records[0] || null
      setSelectedRecommendation(selected)
      setPlanLoadState(selected ? 'ready' : 'empty')
    } catch (error) {
      setPlanRecords([])
      setSelectedRecommendation(null)
      setPlanLoadState('error')
      setPlanLoadError(error.response?.data?.detail || error.message || 'Saved crop plans could not be loaded. Check your connection and try again.')
    }
  }

  const selectSavedPlan = async (recommendationId) => {
    const record = planRecords.find((item) => item.id === recommendationId)
    if (!record) return
    setSelectedRecommendation(record)
    try {
      const updated = await updateProfile({ budgetPlan: { ...storedPlan, recommendationId: record.id } })
      updateUserProfile(updated)
    } catch {
      // The selected record remains visible in this session; retry is available on a later save.
    }
  }

  useEffect(() => { loadSavedPlans() }, [requestedRecommendationId])

  useEffect(() => {
    if (!selectedRecommendation) return
    const details = selectedRecommendation.farm_details || {}
    const finalPlan = Array.isArray(selectedRecommendation.final_plan) ? selectedRecommendation.final_plan : []
    const firstCrop = finalPlan[0]?.crop_name || ''
    setValue('farmArea', details.farm_area || '')
    setValue('farmerBudget', selectedRecommendation.budget || '')
    setValue('location', details.location || '')
    setValue('cropName', firstCrop)
  }, [selectedRecommendation, setValue])
  const budgetMode = values.budgetMode || 'ai'
  const acres = areaAcres(values.farmArea)
  const farmerBudget = Number(values.farmerBudget) > 0 ? Number(values.farmerBudget) : null
  const savedEstimateMatches = String(savedPlan.cropName || '').trim().toLocaleLowerCase() === String(values.cropName || '').trim().toLocaleLowerCase()
    && String(savedPlan.farmArea || '').trim().toLocaleLowerCase() === String(values.farmArea || '').trim().toLocaleLowerCase()
  const activeAIReference = cropEstimate || (savedEstimateMatches ? savedPlan.aiReference : null)
  // A confirmed multi-crop plan is the most specific saved reference. Do not
  // replace it with a single-crop lookup when the optimizer opens.
  const aiBudget = calculatedPlanBudget || transferredPlanBudget || cropEstimate?.wholeFarmCost || (savedEstimateMatches ? Number(savedPlan.aiEstimatedBudget) : 0) || null
  const selectedBudget = budgetMode === 'farmer' ? farmerBudget : aiBudget
  const computedLaborCost = laborCostFor(values)
  const laborPlan = useMemo(() => suggestedLaborPlan(acres, cropGuide?.category), [acres, cropGuide?.category])
  const aiAllocation = useMemo(() => {
    if (!aiBudget) return []
    const names = ['Seeds', 'Fertilizer', 'Tractor / land preparation', 'Sowing / planting work', 'Labor', 'Irrigation', 'Pesticide', 'Harvest / threshing', 'Transport / farm work', 'Other costs']
    const weights = budgetAllocationWeights(cropGuide?.category)
    let remaining = Math.round(aiBudget)
    return names.map((name, index) => {
      const amount = index === names.length - 1 ? remaining : Math.round(aiBudget * weights[index] / 100)
      remaining -= amount
      return { name, amount, percent: weights[index] }
    })
  }, [aiBudget, cropGuide?.category])
  const result = useMemo(() => estimateBudget({ ...values, laborCost: computedLaborCost, totalBudget: selectedBudget || 0 }), [values, computedLaborCost, selectedBudget])
  const quoteRows = result.breakdown
  const fullyQuoted = result.incompleteCategories.length === 0
  const overBudget = fullyQuoted && result.remainingBudget !== null && result.remainingBudget < 0
  const spendPercent = fullyQuoted && selectedBudget > 0 ? Math.min(100, Math.round(result.quotedSubtotal / selectedBudget * 100)) : null

  useEffect(() => {
    let active = true
    const timer = window.setTimeout(() => {
      const cropName = String(values.cropName || '').trim()
      if (!cropName) {
        setCropGuide(null)
        setCropEstimate(null)
        setCropEstimateState('idle')
        return
      }
      getFarmerCropGuide(cropName === user?.currentCrop ? user?.currentCropId : null, cropName)
        .then((guide) => { if (active) setCropGuide(guide) })
        .catch(() => { if (active) setCropGuide(null) })
    }, 250)
    return () => { active = false; window.clearTimeout(timer) }
  }, [values.cropName, user?.currentCrop, user?.currentCropId])

  useEffect(() => {
    let active = true
    const cropName = String(values.cropName || '').trim()
    const farmArea = String(values.farmArea || '').trim()
    if (!cropName || !farmArea || !acres) {
      setCropEstimate(null)
      setCropEstimateState('missing')
      setCropEstimateError('')
      return undefined
    }
    setCropEstimate(null)
    setCropEstimateState('loading')
    setCropEstimateError('')
    const timer = window.setTimeout(async () => {
      try {
        const reference = await getCropBudgetReference({ crop: cropName, farmArea, state: cropBudgetState(values.location, user) })
        const perAcre = Number(reference.cost_per_acre)
        const wholeFarmCost = Number(reference.total_reference_cost)
        if (perAcre > 0 && wholeFarmCost > 0 && Number.isFinite(perAcre) && Number.isFinite(wholeFarmCost)) {
          if (active) {
            setCropEstimate({
              cropName: reference.crop_name,
              perAcre,
              wholeFarmCost,
              areaAcres: reference.farm_area_acres,
              year: reference.reference_year,
              geographicScope: reference.geographic_scope,
              sourceUrl: reference.source_url,
              basis: reference.basis,
            })
            setCropEstimateState('ready')
          }
        } else if (active) {
          setCropEstimate(null)
          setCropEstimateState('unavailable')
        }
      } catch (error) {
        if (active) {
          setCropEstimate(null)
          setCropEstimateState('unavailable')
          const detail = error.response?.data?.detail
          setCropEstimateError(detail || (!error.response
            ? 'Cannot reach the AgroTech API. Start the app with npm run dev from frontend web so it starts the API and website together.'
            : 'The crop budget reference could not be loaded. Try again or use your entered budget and local quotes.'))
        }
      }
    }, 450)
    return () => { active = false; window.clearTimeout(timer) }
  }, [values.cropName, values.farmArea, values.location, values.soilType, values.waterAvailability, values.season, user?.currentCrop, user?.district, user?.state, user?.soilType, user?.waterAvailability, user?.water, savedRecommendation])

  const onSubmit = async (form) => {
    setSavedMessage('')
    setSaveError('')
    const chosenBudget = form.budgetMode === 'farmer' ? Number(form.farmerBudget) : aiBudget
    if (!Number.isFinite(chosenBudget) || chosenBudget <= 0) {
      setSaveError(form.budgetMode === 'farmer' ? 'Enter a positive whole-farm budget.' : 'An AI cost reference is not available for this crop and farm area yet. Choose “Use my budget” or add the missing crop and area details.')
      return
    }
    try {
      const laborCost = laborCostFor(form)
      const calculated = estimateBudget({ ...form, laborCost, totalBudget: chosenBudget })
      const savedAt = new Date().toISOString()
      const budgetPlan = {
        ...savedPlan,
        ...form,
        recommendationPlan: transferredCropPlan,
        recommendationId: savedPlan.recommendationId || null,
        recommendationFarmDetails: savedPlan.recommendationFarmDetails || savedRecommendation,
        farmerSelectedCrops: savedPlan.farmerSelectedCrops || [],
        aiAlternatives: savedPlan.aiAlternatives || [],
        laborCost,
        budgetMode: form.budgetMode,
        farmerBudget: Number(form.farmerBudget) > 0 ? Number(form.farmerBudget) : null,
        aiEstimatedBudget: aiBudget,
        aiReference: activeAIReference,
        totalBudget: chosenBudget,
        farmArea: String(form.farmArea || '').trim(),
        cropName: String(form.cropName || '').trim(),
        location: String(form.location || '').trim(),
        plannedTotal: savedPlan.plannedTotal ?? calculated.quotedSubtotal,
        currentQuoteSubtotal: calculated.quotedSubtotal,
        savedAt,
      }
      const revision = {
        id: typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `budget-${Date.now()}`,
        savedAt,
        mode: form.budgetMode,
        selectedBudget: chosenBudget,
        quoteSubtotal: calculated.quotedSubtotal,
        remainingBudget: calculated.remainingBudget,
        laborCost: Number(laborCost) || 0,
        costsEntered: calculated.breakdown.filter((item) => item.complete).map((item) => item.name),
      }
      const updatedProfile = await updateProfile({
        totalBudget: chosenBudget,
        farmArea: budgetPlan.farmArea || user?.farmArea || '',
        budgetPlan,
        budgetRevisions: [revision, ...(Array.isArray(user?.budgetRevisions) ? user.budgetRevisions : [])].slice(0, 30),
      })
      updateUserProfile(updatedProfile)
      setSavedMessage(`${form.budgetMode === 'ai' ? 'AI recommended' : 'Your'} budget of ${rupees(chosenBudget)} is now set as your active farm budget. Both options and the cost plan are saved.`)
    } catch (error) {
      setSaveError(error.response?.data?.detail || error.message || 'Could not save your budget. Please try again.')
    }
  }

  const loadNearbyPrices = async () => {
    setMarketLoading(true)
    setMarketError('')
    const { district, state } = locationParts(values.location, user)
    try {
      const reference = await getBudgetPriceReference({ crop: values.cropName || user?.currentCrop, district, state })
      setMarketData(reference)
      if (!reference.configured || !reference.records?.length) setMarketError(reference.message)
    } catch (error) {
      setMarketData(null)
      setMarketError(error.response?.data?.detail || 'Nearby official crop prices could not be loaded. Try again later.')
    } finally {
      setMarketLoading(false)
    }
  }

  return (
    <div>
      <SectionHeader eyebrow="AI Budget Optimizer" title="Plan costs for your whole farm" description="Your saved crop, farm area, and location are filled in automatically. Compare the AI crop-cost reference with your own total budget, then add only the local quotes you know." />

      {planLoadState === 'loading' && <GlassCard className="mb-5 p-5 text-sm text-ink-soft">Loading your confirmed crop plan…</GlassCard>}
      {planLoadState === 'empty' && <GlassCard className="mb-5 border border-wheat/30 bg-wheat/10 p-5"><p className="font-semibold text-ink">No confirmed crop plan found. Please complete Crop Recommendation first.</p></GlassCard>}
      {planLoadState === 'error' && <GlassCard className="mb-5 border border-danger/20 bg-danger/5 p-5"><p className="font-semibold text-danger">{planLoadError}</p><button type="button" onClick={loadSavedPlans} className="mt-3 rounded-lg border border-danger/25 bg-white px-3 py-2 text-xs font-semibold text-danger">Retry saved-plan loading</button></GlassCard>}

      {planLoadState === 'ready' && planRecords.length > 1 && <GlassCard className="mb-5 p-4"><label className={label}>Confirmed crop plan to use</label><select value={selectedRecommendation?.id || ''} onChange={(event) => selectSavedPlan(event.target.value)} className={field}>{planRecords.map((record) => <option key={record.id} value={record.id}>{record.final_plan?.map((item) => item.crop_name).join(', ') || 'Saved crop plan'} · {new Date(record.createdAt).toLocaleDateString()}</option>)}</select><p className="mt-2 text-xs text-ink-soft">Only the crops in the selected confirmed plan are included in this budget.</p></GlassCard>}

      {planLoadState === 'ready' && transferredCropPlan.length > 0 && <GlassCard className="mb-5 border border-emerald/20 bg-emerald/5 p-5">
        <p className="text-xs font-bold uppercase tracking-wide text-agri">Transferred crop plan</p>
        <p className="mt-1 text-sm text-ink-soft">This confirmed plan came from AI Crop Recommendation. It stays linked here after navigation and refresh.</p>
        <div className="mt-3 overflow-x-auto rounded-xl border border-emerald/15 bg-white/80"><table className="min-w-full text-left text-sm"><thead className="border-b border-emerald/15 text-xs uppercase tracking-wide text-ink-soft"><tr><th className="px-3 py-2.5">Selected crop</th><th className="px-3 py-2.5">Land</th><th className="px-3 py-2.5">Cost / acre</th><th className="px-3 py-2.5">Crop budget</th><th className="px-3 py-2.5"></th></tr></thead><tbody>{planBudgetRows.map((item) => <tr key={item.key} className="border-b border-[var(--app-border)] last:border-0"><td className="px-3 py-3 font-semibold text-ink">{item.crop_name}</td><td className="px-3 py-3 text-ink-soft">{item.acres} acres</td><td className="px-3 py-3 text-ink-soft">{item.perAcre ? rupees(item.perAcre) : planCostsLoading ? 'Calculating…' : 'Insufficient data'}</td><td className="px-3 py-3 font-semibold text-agri">{item.total ? rupees(item.total) : planCostsLoading ? 'Calculating…' : 'Insufficient data'}</td><td className="px-3 py-3 text-right"><button type="button" onClick={() => setExpandedCrop(expandedCrop === item.key ? null : item.key)} className="text-xs font-semibold text-agri underline">{expandedCrop === item.key ? 'Hide details' : 'Details'}</button></td>{expandedCrop === item.key && <td colSpan="5" className="bg-emerald/5 px-3 pb-3 text-xs"><p className="leading-relaxed text-ink-soft">{item.expense_breakdown?.note || 'No verified itemised expense breakdown is available for this crop reference.'}</p>{item.sourceUrl && <a href={item.sourceUrl} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 font-semibold text-agri underline">Historical cost source ({item.year || 'reference year'}) <ExternalLink className="h-3 w-3" /></a>}</td>}</tr>)}</tbody></table></div>
        <div className="mt-3 grid gap-2 text-sm sm:grid-cols-3"><p className="rounded-lg bg-white/80 p-3 font-bold text-agri">Total selected-crop budget: {calculatedPlanBudget != null ? rupees(calculatedPlanBudget) : planCostsLoading ? 'Calculating…' : 'Insufficient data'}</p><p className="rounded-lg bg-white/80 p-3 font-bold text-ink">Available budget: {savedPlan.totalBudget != null ? rupees(savedPlan.totalBudget) : '—'}</p><p className={`rounded-lg p-3 font-bold ${calculatedPlanBudget != null && savedPlan.totalBudget != null && Number(savedPlan.totalBudget) - calculatedPlanBudget < 0 ? 'bg-danger/10 text-danger' : 'bg-emerald/10 text-agri'}`}>{calculatedPlanBudget != null && savedPlan.totalBudget != null ? Number(savedPlan.totalBudget) - calculatedPlanBudget >= 0 ? `Remaining: ${rupees(Number(savedPlan.totalBudget) - calculatedPlanBudget)}` : `Shortfall: ${rupees(calculatedPlanBudget - Number(savedPlan.totalBudget))}` : 'Remaining: calculate after all crop references load'}</p></div>
      </GlassCard>}

      <form onSubmit={handleSubmit(onSubmit)}>
        <GlassCard className="p-5 sm:p-6">
          {planLoadState === 'ready' && transferredCropPlan.length > 0 ? <>
            <input type="hidden" {...register('cropName')} />
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <div className="sm:col-span-2"><p className={label}>Confirmed selected crops and allocated land</p><div className="min-h-[52px] rounded-xl border border-[var(--app-border)] bg-white p-2.5"><div className="flex flex-wrap gap-2">{transferredCropPlan.map((item) => <span key={item.crop_id || item.crop_name} className="rounded-lg bg-emerald/10 px-3 py-1.5 text-sm font-semibold text-agri">{item.crop_name} <span className="font-normal text-ink-soft">· {item.acres} acres</span></span>)}</div></div></div>
              <div><p className={label}>Available farm budget</p><div className={`${field} flex items-center font-semibold`}>{savedPlan.totalBudget != null ? rupees(savedPlan.totalBudget) : 'Not entered'}</div></div>
            </div>
          </> : <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3"><div><label className={label}>Selected crop</label><input className={field} placeholder="Saved crop from AI Crop Recommendation" {...register('cropName')} /></div></div>}
          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div><label className={label}>Farm area</label><input className={field} placeholder="e.g. 6.4 acres" {...register('farmArea')} /></div>
            <div><label className={label}>Farm location</label><input className={field} placeholder="Village, district, state" {...register('location')} /></div>
          </div>
          <div className="mt-5 grid grid-cols-1 gap-3 md:grid-cols-2">
            <label className={`cursor-pointer rounded-2xl border p-4 ${budgetMode === 'ai' ? 'border-emerald bg-emerald/5 ring-1 ring-emerald/25' : 'border-[var(--app-border)] bg-white'}`}>
              <span className="flex items-start gap-3"><input type="radio" value="ai" className="mt-1 accent-emerald" {...register('budgetMode')} /><span><strong className="block text-sm text-ink">Use AI-recommended budget</strong><span className="mt-1 block text-xs leading-relaxed text-ink-soft">Uses published cultivation-cost references and the selected crop plan where available.</span></span></span>
              <span className="mt-3 block text-xl font-extrabold text-agri">{aiBudget ? rupees(aiBudget) : cropEstimateState === 'loading' ? 'Calculating…' : 'Not available yet'}</span>
              {activeAIReference && <span className="mt-1 block text-[11px] leading-relaxed text-ink-soft">{activeAIReference.cropName && activeAIReference.cropName !== values.cropName ? `Reference crop: ${activeAIReference.cropName}. ` : ''}{rupees(activeAIReference.perAcre)} per acre × {Number(activeAIReference.areaAcres || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })} acres = {rupees(activeAIReference.wholeFarmCost)} for your whole farm. {activeAIReference.geographicScope || 'State-level'} · {activeAIReference.year || 'historical reference'}.</span>}
              {activeAIReference?.sourceUrl && <a onClick={(event) => event.stopPropagation()} href={activeAIReference.sourceUrl} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-[11px] font-semibold text-agri underline">Cost reference <ExternalLink className="h-3 w-3" /></a>}
            </label>
            <label className={`cursor-pointer rounded-2xl border p-4 ${budgetMode === 'farmer' ? 'border-emerald bg-emerald/5 ring-1 ring-emerald/25' : 'border-[var(--app-border)] bg-white'}`}>
              <span className="flex items-start gap-3"><input type="radio" value="farmer" className="mt-1 accent-emerald" {...register('budgetMode')} /><span><strong className="block text-sm text-ink">Calculate my budget</strong><span className="mt-1 block text-xs leading-relaxed text-ink-soft">Review the transferred crop plan and enter the total amount you can spend across the farm.</span></span></span>
              <span className="mt-3 block"><span className={label}>Your whole-farm budget (₹)</span><input type="number" min="1" step="1" inputMode="numeric" className={field} placeholder="Enter your total amount" {...register('farmerBudget')} /></span>
            </label>
          </div>
          {budgetMode === 'ai' && aiBudget && !isTransferredPlanBudget && <section aria-label="AI budget allocation" className="mt-4 rounded-2xl border border-emerald/20 bg-emerald/5 p-4">
            <div className="flex flex-wrap items-start justify-between gap-2"><div><h2 className="font-display text-sm font-bold text-ink">AI recommended budget breakdown</h2><p className="mt-1 text-xs text-ink-soft">Planning split for {values.cropName || 'this crop'} · whole farm</p></div><strong className="text-sm text-agri">Total {rupees(aiBudget)}</strong></div>
            <div className="mt-3 grid grid-cols-1 gap-x-5 gap-y-2 sm:grid-cols-2">
              {aiAllocation.map((item) => <div key={item.name} className="flex items-center justify-between gap-3 border-b border-emerald/10 py-1.5 text-xs"><span className="text-ink-soft">{item.name}</span><span className="shrink-0 font-semibold text-ink">{rupees(item.amount)} <span className="font-normal text-ink-soft">({item.percent}%)</span></span></div>)}
            </div>
            <div className="mt-3 flex justify-between border-t border-emerald/20 pt-2 text-xs font-bold text-ink"><span>AI allocation subtotal</span><span>{rupees(aiBudget)} · 100%</span></div>
            <p className="mt-3 text-[11px] leading-relaxed text-ink-soft">The published reference provides a whole-farm total, not an itemized quote. These category amounts are indicative planning allocations, not supplier prices. Enter current local quotes below to replace the estimates.</p>
            <div className="mt-4 rounded-xl border border-white/80 bg-white p-3">
              <div className="flex flex-wrap items-center justify-between gap-2"><div><h3 className="text-xs font-bold text-ink">Labor planning</h3><p className="mt-0.5 text-[11px] text-ink-soft">Suggested starting crew: {laborPlan ? `${laborPlan.workers} workers for ${laborPlan.days} work days` : 'enter farm area for a suggestion'}.</p></div>{laborPlan && <button type="button" onClick={() => { setValue('laborWorkerCount', laborPlan.workers, { shouldDirty: true }); setValue('laborDays', laborPlan.days, { shouldDirty: true }); setValue('laborPayMode', 'daily', { shouldDirty: true }) }} className="rounded-lg border border-emerald/20 px-2.5 py-1.5 text-[11px] font-semibold text-agri hover:bg-emerald/5">Use suggestion</button>}</div>
              <p className="mt-1 text-[10px] text-ink-soft">Crew size and days are adjustable planning estimates based on farm area and broad crop type; actual labor varies by mechanization and field conditions.</p>
              <div className="mb-2 mt-3 grid grid-cols-2 gap-2">
                <label className={`cursor-pointer rounded-lg border px-2.5 py-2 text-xs font-semibold ${values.laborPayMode === 'daily' ? 'border-emerald bg-emerald/5 text-agri' : 'border-[var(--app-border)] text-ink-soft'}`}><input type="radio" value="daily" className="mr-1.5 accent-emerald" {...register('laborPayMode')} />By day</label>
                <label className={`cursor-pointer rounded-lg border px-2.5 py-2 text-xs font-semibold ${values.laborPayMode === 'monthly' ? 'border-emerald bg-emerald/5 text-agri' : 'border-[var(--app-border)] text-ink-soft'}`}><input type="radio" value="monthly" className="mr-1.5 accent-emerald" {...register('laborPayMode')} />By month (30 days)</label>
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3"><div><label className="mb-1 block text-[10px] text-ink-soft">Daily charge per worker (₹)</label><input type="number" min="0" step="1" inputMode="numeric" className={field} placeholder="Enter local daily wage" {...register('laborDailyRate')} /></div><div><label className="mb-1 block text-[10px] text-ink-soft">Workers</label><input type="number" min="1" step="1" className={field} placeholder={laborPlan ? String(laborPlan.workers) : 'e.g. 4'} {...register('laborWorkerCount')} /></div><div>{values.laborPayMode === 'monthly' ? <><label className="mb-1 block text-[10px] text-ink-soft">Months they will work</label><input type="number" min="0.5" step="0.5" className={field} placeholder="e.g. 2" {...register('laborMonths')} /></> : <><label className="mb-1 block text-[10px] text-ink-soft">Work days</label><input type="number" min="1" step="1" className={field} placeholder={laborPlan ? String(laborPlan.days) : 'e.g. 18'} {...register('laborDays')} /></>}</div></div>
              {Number(computedLaborCost) > 0 && <p className="mt-2 rounded-lg bg-emerald/10 px-3 py-2 text-xs font-bold text-agri">Labor estimate: {rupees(computedLaborCost)} = {values.laborWorkerCount || 0} workers × {values.laborPayMode === 'monthly' ? `${values.laborMonths || 0} months × 30 days` : `${values.laborDays || 0} days`} × {rupees(values.laborDailyRate)} per day</p>}
              <a href="https://www.labourbureau.gov.in/rural-wages" target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-[10px] font-semibold text-agri underline">Official state rural-wage reference <ExternalLink className="h-3 w-3" /></a>
            </div>
          </section>}
          {budgetMode === 'ai' && isTransferredPlanBudget && <p className="mt-4 rounded-2xl border border-emerald/20 bg-emerald/5 p-4 text-xs leading-relaxed text-ink-soft">Your AI-recommended budget is the saved total for the selected multi-crop plan: <strong className="text-agri">{rupees(transferredPlanBudget)}</strong>. Open each crop above for its verified whole-crop reference. An itemised category split is marked unavailable until verified local quotes are entered, so the app does not fabricate seed, fertilizer, pesticide, or labour amounts.</p>}
          {!aiBudget && cropEstimateState === 'unavailable' && <p role="alert" className="mt-3 rounded-xl bg-[var(--app-bg)] p-3 text-xs leading-relaxed text-ink-soft">{cropEstimateError || 'No published cultivation-cost reference is available for this crop. Use your own budget and the local quote calculator below; the system will not fabricate a rupee estimate.'}</p>}
          <p className="mt-3 text-xs text-ink-soft">Both totals remain visible. Where an official crop benchmark exists, the AI amount uses Maharashtra’s published 2018–19 all-classes cultivation cost per acre multiplied by your farm area. It is a historical planning figure, not a current local quote. Ollama is not used to invent prices.</p>
        </GlassCard>

        <GlassCard className="mt-5 p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="font-display text-base font-bold text-ink">Add the local costs you know</h2><p className="mt-1 text-xs leading-relaxed text-ink-soft">Enter only the current local quotes you know. You can add the remaining information whenever it is available.</p></div><button type="button" onClick={() => setShowLocalCosts((open) => !open)} className="rounded-xl border border-emerald/30 bg-emerald/5 px-4 py-2.5 text-sm font-semibold text-agri hover:bg-emerald/10">{showLocalCosts ? 'Hide local cost fields' : 'Add local costs'}</button></div>
          {showLocalCosts && <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[
              ['seedCost', 'Seeds total (₹)', 'Current whole-farm quote'],
              ['fertilizerCost', 'Fertilizer total (₹)', 'Current whole-farm quote'],
              ['tractorCost', 'Tractor / land preparation (₹)', 'Ploughing, harrowing, rotavator'],
              ['sowingCost', 'Sowing / planting work (₹)', 'Seed drill, transplanting, planting'],
              ['irrigationCost', 'Irrigation total (₹)', 'Current whole-farm quote'],
              ['pesticideCost', 'Pesticide total (₹)', 'Current whole-farm quote'],
              ['harvestingCost', 'Harvest / threshing (₹)', 'Harvesting, picking, threshing'],
              ['transportCost', 'Transport / farm work (₹)', 'Field-to-market or other work'],
              ['otherCost', 'Other costs (₹)', 'Unlisted whole-farm costs'],
            ].map(([name, title, placeholder]) => <div key={name}><label className={label}>{title}</label><input type="number" min="0" step="1" inputMode="numeric" className={field} placeholder={placeholder} {...register(name)} /></div>)}
            {budgetMode !== 'ai' && <div className="rounded-xl border border-[var(--app-border)] bg-white p-3">
              <p className={label}>Labor cost calculator (optional)</p>
              <div className="mb-3 grid grid-cols-2 gap-2">
                <label className={`cursor-pointer rounded-lg border px-2.5 py-2 text-xs font-semibold ${values.laborPayMode === 'daily' ? 'border-emerald bg-emerald/5 text-agri' : 'border-[var(--app-border)] text-ink-soft'}`}><input type="radio" value="daily" className="mr-1.5 accent-emerald" {...register('laborPayMode')} />By day</label>
                <label className={`cursor-pointer rounded-lg border px-2.5 py-2 text-xs font-semibold ${values.laborPayMode === 'monthly' ? 'border-emerald bg-emerald/5 text-agri' : 'border-[var(--app-border)] text-ink-soft'}`}><input type="radio" value="monthly" className="mr-1.5 accent-emerald" {...register('laborPayMode')} />By month</label>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div><label className="mb-1 block text-[10px] text-ink-soft">Number of workers</label><input type="number" min="1" step="1" className={field} placeholder="e.g. 4" {...register('laborWorkerCount')} /></div>
                {values.laborPayMode === 'monthly'
                  ? <div><label className="mb-1 block text-[10px] text-ink-soft">Months they will work</label><input type="number" min="0.5" step="0.5" className={field} placeholder="e.g. 2" {...register('laborMonths')} /></div>
                  : <div><label className="mb-1 block text-[10px] text-ink-soft">Days they will work</label><input type="number" min="1" step="1" className={field} placeholder="e.g. 18" {...register('laborDays')} /></div>}
                <div className="col-span-2"><label className="mb-1 block text-[10px] text-ink-soft">Cost per worker per day (₹)</label><input type="number" min="0" step="1" className={field} placeholder="Daily wage for one worker" {...register('laborDailyRate')} /></div>
              </div>
              {Number(computedLaborCost) > 0 && <p className="mt-3 rounded-lg bg-emerald/10 px-3 py-2 text-xs font-bold text-agri">Calculated labor total: {rupees(computedLaborCost)} = {values.laborWorkerCount} worker{Number(values.laborWorkerCount) === 1 ? '' : 's'} × {values.laborPayMode === 'monthly' ? `${values.laborMonths} month(s) × 30 days` : `${values.laborDays} day(s)`} × {rupees(values.laborDailyRate)} per worker/day</p>}
              <a href="https://www.labourbureau.gov.in/rural-wages" target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-[10px] font-semibold text-agri underline">Official state rural-wage reference <ExternalLink className="h-3 w-3" /></a>
            </div>}
          </div>}
          <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-center">
            <button disabled={isSubmitting} type="submit" className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-6 py-3 text-sm font-semibold text-white shadow-glow transition disabled:opacity-60 btn-primary"><Wallet className="h-4 w-4" />{isSubmitting ? 'Saving budget…' : budgetMode === 'ai' ? 'Set AI budget and save plan' : 'Set my budget and save plan'}</button>
            {savedMessage && <p role="status" className="text-sm font-semibold text-agri">{savedMessage}</p>}
            {saveError && <p role="alert" className="text-sm font-semibold text-danger">{saveError}</p>}
          </div>
        </GlassCard>
      </form>

      <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatsCard icon={Wallet} label="AI recommended budget" value={aiBudget ? rupees(aiBudget) : 'Not available'} tone="from-emerald to-forest" />
        <StatsCard icon={Wallet} label="Your entered budget" value={farmerBudget ? rupees(farmerBudget) : 'Not entered'} tone="from-sky to-emerald" />
        <StatsCard icon={Wallet} label="Selected final budget" value={selectedBudget ? rupees(selectedBudget) : 'Choose a budget'} tone="from-wheat to-earth" />
        <StatsCard icon={Wallet} label="Known local quotes" value={rupees(result.quotedSubtotal)} tone="from-agri to-emerald" />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <GlassCard className="p-5">
          <div className="flex items-start justify-between gap-4"><div><h2 className="font-display text-base font-bold text-ink">Nearby crop market prices</h2><p className="mt-1 text-xs text-ink-soft">Official daily wholesale records for {values.cropName || 'your selected crop'}, when available.</p></div><button type="button" onClick={loadNearbyPrices} disabled={marketLoading || !values.cropName} className="inline-flex shrink-0 items-center gap-2 rounded-xl border border-emerald/20 bg-white px-3 py-2 text-xs font-semibold text-agri hover:bg-emerald/5 disabled:opacity-50"><RefreshCw className={`h-3.5 w-3.5 ${marketLoading ? 'animate-spin' : ''}`} />{marketLoading ? 'Loading…' : 'Find area prices'}</button></div>
          {marketError && <p className="mt-4 rounded-xl bg-[var(--app-bg)] p-3 text-xs leading-relaxed text-ink-soft">{marketError} {!marketData?.configured && <a href="https://www.data.gov.in/help" target="_blank" rel="noreferrer" className="font-semibold text-agri underline">Get a data.gov.in API key <ExternalLink className="inline h-3 w-3" /></a>}</p>}
          {marketData?.records?.length > 0 && <><div className="mt-4 space-y-2">{marketData.records.slice(0, 8).map((record, index) => <div key={`${record.market}-${record.arrival_date}-${index}`} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[var(--app-bg)] p-3 text-xs"><div><p className="font-semibold text-ink">{record.market}{record.district ? ` · ${record.district}` : ''}</p><p className="mt-0.5 text-ink-soft">{record.commodity}{record.variety ? ` · ${record.variety}` : ''} · {record.arrival_date}</p></div><div className="text-right"><p className="font-bold text-ink">{rupees(record.modal_price)} / {record.unit}</p><p className="text-ink-soft">Range {rupees(record.min_price)}–{rupees(record.max_price)}</p></div></div>)}</div><p className="mt-3 text-[11px] leading-relaxed text-ink-soft">{marketData.message} Scope: {marketData.search_scope}. This is a wholesale market reference, not a farm input quote or promised sale price.</p><a href={marketData.source_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-agri underline">Source: AGMARKNET / data.gov.in <ExternalLink className="h-3 w-3" /></a></>}
          {!marketData && !marketError && <p className="mt-4 text-sm text-ink-soft">Load official area-market records to compare reported wholesale prices.</p>}
        </GlassCard>
        <GlassCard className="p-5"><h2 className="font-display text-base font-bold text-ink">Online price references</h2><div className="mt-3 space-y-3 text-sm leading-relaxed text-ink-soft"><p><strong className="text-ink">Labor:</strong> Labour Bureau rural-wage data gives a state-level comparison; confirm the actual daily village rate.</p><p><strong className="text-ink">Fertilizer:</strong> check the current printed MRP and subsidy information with an authorized dealer. Retail cost depends on product and pack size.</p><p><strong className="text-ink">Seeds, irrigation, pesticides, and other costs:</strong> these vary by supplier, product, and season. We show nearby quote searches instead of inventing current prices.</p></div><div className="mt-4 flex flex-wrap gap-x-4 gap-y-2 text-xs font-semibold"><a href="https://www.labourbureau.gov.in/rural-wages" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-agri underline">Labour Bureau <ExternalLink className="h-3 w-3" /></a><a href="https://www.fert.nic.in/" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-agri underline">Department of Fertilizers <ExternalLink className="h-3 w-3" /></a></div><div className="mt-4 border-t border-[var(--app-border)] pt-3"><p className="mb-2 text-[11px] font-bold uppercase tracking-wide text-ink-soft">Find nearby quote sources</p><div className="flex flex-wrap gap-2">{[['Seed shops', 'seed shops'], ['Fertilizer dealers', 'fertilizer dealers'], ['Irrigation services', 'irrigation pump rental and services'], ['Pesticide shops', 'agricultural pesticide shops'], ['Farm services', 'farm machinery and agricultural services']].map(([title, query]) => <a key={title} href={nearbySearchUrl(query, values.location)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-full border border-emerald/20 bg-white px-3 py-1.5 text-[11px] font-semibold text-agri hover:bg-emerald/5">{title}<ExternalLink className="h-3 w-3" /></a>)}</div><p className="mt-2 text-[11px] text-ink-soft">Search area: {values.location || 'set your farm location above'} · confirm current unit rates with suppliers.</p></div></GlassCard>
      </div>

      <GlassCard className="mt-6 p-5"><h2 className="font-display text-base font-bold text-ink">Crop requirements for {values.cropName || 'your selected crop'}</h2>{cropGuide ? <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3"><div className="rounded-xl bg-[var(--app-bg)] p-3"><p className="text-[10px] font-bold uppercase text-ink-soft">Fertilizer guide</p><p className="mt-1 text-sm leading-relaxed text-ink">{cropGuide.fertilizer?.npk || 'No crop-specific N-P-K quantity is listed in the catalog.'}</p></div><div className="rounded-xl bg-[var(--app-bg)] p-3"><p className="text-[10px] font-bold uppercase text-ink-soft">Water requirement</p><p className="mt-1 text-sm leading-relaxed text-ink">{cropGuide.water?.requirement || cropGuide.water_need || 'Not listed'}</p></div><div className="rounded-xl bg-[var(--app-bg)] p-3"><p className="text-[10px] font-bold uppercase text-ink-soft">Crop duration</p><p className="mt-1 text-sm leading-relaxed text-ink">{cropGuide.duration || 'Not listed'}</p></div></div> : <p className="mt-2 text-sm leading-relaxed text-ink-soft">Select a crop in AI Crop Recommendation or enter its name above to load catalog requirements where available. Check product rates with local suppliers and use soil-test advice for application amounts.</p>}</GlassCard>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <GlassCard className="p-5"><h2 className="mb-4 font-display text-base font-bold text-ink">Known local quote breakdown</h2><div className="space-y-4">{quoteRows.map((item, index) => <div key={item.name}><MetricBar label={`${item.name}${item.complete ? '' : ' · not entered'}`} value={result.quotedSubtotal ? Math.round(item.value / result.quotedSubtotal * 100) : 0} tone={budgetBarTones[index % budgetBarTones.length]} suffix="%" /><p className="mt-1 text-right text-xs font-semibold text-ink">{item.complete ? rupees(item.value) : '—'}</p></div>)}</div><div className="mt-4 border-t border-[var(--app-border)] pt-3 text-sm font-bold text-ink">Known quote subtotal <span className="float-right">{rupees(result.quotedSubtotal)}</span></div><p className="mt-2 text-[11px] leading-relaxed text-ink-soft">This is the subtotal of entered quotes. It is separate from both whole-farm budget totals and is partial until every cost is quoted.</p></GlassCard>
        <GlassCard className="p-5"><h2 className="font-display text-base font-bold text-ink">Budget check and actions</h2><div className="mt-4">{spendPercent !== null ? <MetricBar label="Known quotes compared with selected budget" value={spendPercent} tone={overBudget ? 'from-red-400 to-rose-500' : 'from-agri to-emerald'} /> : <p className="rounded-xl bg-[var(--app-bg)] p-3 text-sm text-ink-soft">Add all whole-farm cost totals to calculate an exact remaining budget. A partial quote subtotal is not treated as the final spend.</p>}</div><p className={`mt-3 rounded-xl p-3 text-sm font-semibold ${overBudget ? 'bg-danger/10 text-danger' : 'bg-emerald/10 text-agri'}`}>{selectedBudget ? fullyQuoted ? overBudget ? `${rupees(Math.abs(result.remainingBudget))} above the selected budget` : `${rupees(result.remainingBudget)} remaining after entered quotes` : `Selected final budget: ${rupees(selectedBudget)} · quote totals are partial` : 'Choose an AI reference budget or enter your own total.'}</p><ul className="mt-4 list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink-soft">{result.savingsTips.map((tip) => <li key={tip}>{tip}</li>)}</ul>{aiBudget && farmerBudget && <p className="mt-3 rounded-xl bg-[var(--app-bg)] p-3 text-sm text-ink">AI reference and your budget differ by <strong>{rupees(Math.abs(aiBudget - farmerBudget))}</strong> for this whole farm.</p>}</GlassCard>
      </div>
    </div>
  )
}

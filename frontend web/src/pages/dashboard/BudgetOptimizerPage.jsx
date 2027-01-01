import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  AlertTriangle,
  Calculator,
  CheckCircle2,
  ExternalLink,
  History,
  Info,
  Layers,
  Lock,
  Plus,
  RefreshCw,
  Scale,
  Sprout,
  Trash2,
  TrendingUp,
  Wallet,
} from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import StatsCard from '../../components/shared/StatsCard.jsx'
import MetricBar from '../../components/shared/MetricBar.jsx'
import { ProvenanceBadge } from '../../components/dashboard/CropComparisonPanel.jsx'
import BudgetVarianceDashboard from '../../components/dashboard/BudgetVarianceDashboard.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { APP_MODES, useAppMode } from '../../context/AppModeContext.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import {
  addActualExpenseRecord,
  calculateBudgetPlan,
  compareBudgetRevisions,
  getBudgetCategories,
  getBudgetDashboard,
  getBudgetHistory,
  getBudgetPriceReference,
  saveConfirmedBudgetPlan,
} from '../../services/budgetService.js'
import { getCropNames } from '../../services/knowledgeService.js'
import {
  getCropRecommendation,
  getCropRecommendationHistory,
  getFarmDashboardSummary,
} from '../../services/farmerService.js'

const field =
  'w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2 text-sm text-ink placeholder:text-ink-soft/50 shadow-sm focus:border-emerald focus:outline-none'
const label = 'mb-1 block text-xs font-semibold text-ink-soft'
const rupees = (val) =>
  val == null || !Number.isFinite(Number(val))
    ? 'Unavailable'
    : `₹${Number(val).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`

const DEFAULT_CATEGORIES = [
  { key: 'seeds_planting_material', label: 'Seeds and planting material' },
  { key: 'land_preparation', label: 'Land preparation' },
  { key: 'fertilizers', label: 'Fertilizers' },
  { key: 'organic_manure', label: 'Organic manure' },
  { key: 'pesticides_protection', label: 'Pesticides and crop protection' },
  { key: 'irrigation_water', label: 'Irrigation and water' },
  { key: 'electricity_fuel', label: 'Electricity and fuel' },
  { key: 'labour', label: 'Labour' },
  { key: 'machinery_rental', label: 'Machinery and equipment rental' },
  { key: 'transportation', label: 'Transportation' },
  { key: 'packaging', label: 'Packaging' },
  { key: 'storage', label: 'Storage' },
  { key: 'other_expenses', label: 'Other expenses' },
]

function emptyCropEntry(cropName = '', acres = '1', plotId = '', allocationId = '') {
  return {
    allocation_id: allocationId || '',
    crop_name: cropName,
    acres: String(acres || '1'),
    plot_id: plotId || '',
    review_required: false,
    review_note: '',
    expense_input_mode: 'total',
    use_historical_reference: true,
    expenses: {},
    expected_yield_per_acre: '',
    expected_price_per_quintal: '',
    verified_market_price_per_quintal: '',
    verified_price_source_note: '',
    actual_expenses: [],
  }
}

function buildPayloadCrops(cropDrafts) {
  return cropDrafts
    .filter((c) => c.crop_name.trim() && Number(c.acres) > 0)
    .map((c) => {
      const cleanedExpenses = {}
      Object.entries(c.expenses || {}).forEach(([k, v]) => {
        if (v !== '' && v !== null && v !== undefined && Number.isFinite(Number(v))) {
          cleanedExpenses[k] = Number(v)
        }
      })
      return {
        allocation_id: c.allocation_id || null,
        crop_name: c.crop_name.trim(),
        acres: Number(c.acres),
        plot_id: c.plot_id || null,
        review_required: Boolean(c.review_required),
        review_note: c.review_note || null,
        expense_input_mode: c.expense_input_mode || 'total',
        use_historical_reference: Boolean(c.use_historical_reference),
        expenses: cleanedExpenses,
        expected_yield_per_acre:
          c.expected_yield_per_acre !== '' && Number(c.expected_yield_per_acre) > 0
            ? Number(c.expected_yield_per_acre)
            : null,
        expected_price_per_quintal:
          c.expected_price_per_quintal !== '' && Number(c.expected_price_per_quintal) > 0
            ? Number(c.expected_price_per_quintal)
            : null,
        verified_market_price_per_quintal:
          c.verified_market_price_per_quintal !== '' && Number(c.verified_market_price_per_quintal) > 0
            ? Number(c.verified_market_price_per_quintal)
            : null,
        verified_price_source_note: c.verified_price_source_note || null,
        actual_expenses: Array.isArray(c.actual_expenses) ? c.actual_expenses : [],
      }
    })
}

export default function BudgetOptimizerPage() {
  const { user, updateUserProfile } = useAuth()
  const { appMode, isDailyUse, setAppMode } = useAppMode()
  const { showToast } = useToast()
  const [searchParams] = useSearchParams()
  const requestedRecommendationId = searchParams.get('recommendationId')

  const [categories, setCategories] = useState(DEFAULT_CATEGORIES)
  const [catalogNames, setCatalogNames] = useState([])
  const [farmDashboard, setFarmDashboard] = useState(null)
  const [budgetDashboard, setBudgetDashboard] = useState(null)
  const [planRecords, setPlanRecords] = useState([])
  const [selectedRecommendationId, setSelectedRecommendationId] = useState('')
  const [revisions, setRevisions] = useState([])
  const [revisionCompare, setRevisionCompare] = useState(null)
  const [compareRevA, setCompareRevA] = useState('')
  const [compareRevB, setCompareRevB] = useState('')

  const [cropDrafts, setCropDrafts] = useState(() => [emptyCropEntry(user?.currentCrop || 'Soybean', 2)])
  const [newCropName, setNewCropName] = useState('')
  const [newCropAcres, setNewCropAcres] = useState('1')
  const [newCropPlotId, setNewCropPlotId] = useState('')
  const [sharedExpenses, setSharedExpenses] = useState([])
  const [sharedDraft, setSharedDraft] = useState({ label: '', category: 'other_expenses', amount: '' })
  const [availableBudget, setAvailableBudget] = useState(user?.totalBudget ? String(user.totalBudget) : '')
  const [revisionNote, setRevisionNote] = useState('')

  const [calculated, setCalculated] = useState(null)
  const [calcLoading, setCalcLoading] = useState(false)
  const [calcError, setCalcError] = useState('')

  const [budgetConfirmed, setBudgetConfirmed] = useState(false)
  const [savingBudget, setSavingBudget] = useState(false)

  const [actualDraft, setActualDraft] = useState({
    allocation_id: '',
    crop_name: '',
    category: 'seeds_planting_material',
    amount: '',
    quantity: '',
    unit: '',
    vendor: '',
    notes: '',
    paid_at: '',
  })
  const [actualConfirmed, setActualConfirmed] = useState(false)
  const [savingActual, setSavingActual] = useState(false)

  const [marketLoadingIndex, setMarketLoadingIndex] = useState(null)
  const [marketInfoByCrop, setMarketInfoByCrop] = useState({})

  const recalculate = useCallback(async (draftsToUse, sharedToUse, stateVal, availOverride) => {
    const payloadCrops = buildPayloadCrops(draftsToUse)
    if (!payloadCrops.length) {
      setCalculated(null)
      return
    }
    setCalcLoading(true)
    setCalcError('')
    try {
      const cleanedShared = sharedToUse
        .filter((s) => s.label.trim() && Number(s.amount) >= 0)
        .map((s) => ({
          id: s.id,
          category: s.category || 'other_expenses',
          label: s.label.trim(),
          amount: Number(s.amount),
          note: s.note || undefined,
        }))
      const rawAvail = availOverride !== undefined ? availOverride : availableBudget
      const availNum = Number(rawAvail) > 0 ? Number(rawAvail) : undefined
      const res = await calculateBudgetPlan(
        {
          crops: payloadCrops,
          shared_expenses: cleanedShared,
          state_country: isDailyUse ? undefined : (stateVal || undefined),
          ...(availNum ? { available_budget: availNum } : {}),
        },
        appMode
      )
      setCalculated(res)
    } catch (err) {
      setCalcError(err?.response?.data?.detail || 'Could not compute budget calculation.')
    } finally {
      setCalcLoading(false)
    }
  }, [appMode, availableBudget, isDailyUse])

  // Initial hydration from farm profile, confirmed recommendation, and saved budget history (My Farm mode only)
  useEffect(() => {
    let active = true
    getBudgetCategories()
      .then((res) => {
        if (active && Array.isArray(res?.categories)) setCategories(res.categories)
      })
      .catch(() => {})
    getCropNames()
      .then((items) => {
        if (active && Array.isArray(items)) setCatalogNames(items)
      })
      .catch(() => {})

    if (isDailyUse) {
      // Never load private farm financial records automatically in Daily Use mode
      setBudgetDashboard(null)
      setFarmDashboard(null)
      setPlanRecords([])
      setRevisions([])
      return () => { active = false }
    }

    const hasToken = Boolean(typeof window !== 'undefined' && localStorage.getItem('agrotech_token'))
    if (!user && !hasToken) return undefined

    Promise.all([
      getFarmDashboardSummary().catch(() => null),
      getCropRecommendationHistory().catch(() => []),
      getBudgetHistory(appMode).catch(() => null),
      getBudgetDashboard(appMode).catch(() => null),
      requestedRecommendationId ? getCropRecommendation(requestedRecommendationId).catch(() => null) : Promise.resolve(null),
    ]).then(([summary, recs, budgetHist, dashData, explicitRec]) => {
      if (!active) return
      if (summary) setFarmDashboard(summary)
      if (dashData) setBudgetDashboard(dashData)
      const allRecs = Array.isArray(recs) ? recs : []
      setPlanRecords(allRecs)
      const revList = Array.isArray(budgetHist?.revisions) ? budgetHist.revisions : []
      setRevisions(revList)
      if (revList.length >= 2) {
        setCompareRevB(revList[0].id)
        setCompareRevA(revList[1].id)
      }

      const targetRec = explicitRec || allRecs.find((r) => r.id === requestedRecommendationId) || null
      if (targetRec && Array.isArray(targetRec.final_plan || targetRec.finalPlan) && (targetRec.final_plan || targetRec.finalPlan).length) {
        setSelectedRecommendationId(targetRec.id)
        const planItems = (targetRec.final_plan || targetRec.finalPlan).map((p) =>
          emptyCropEntry(p.crop_name, p.acres, p.plot_id || '', p.allocation_id || '')
        )
        setCropDrafts(planItems)
        if (targetRec.budget > 0) setAvailableBudget(String(targetRec.budget))
        recalculate(planItems, [], summary?.location?.state || user?.state, targetRec.budget > 0 ? targetRec.budget : undefined)
      } else if (budgetHist?.activePlan?.cropsInput?.length) {
        const savedInputs = budgetHist.activePlan.cropsInput.map((c) => ({
          ...emptyCropEntry(c.crop_name, c.acres, c.plot_id || '', c.allocation_id || ''),
          review_required: Boolean(c.review_required),
          review_note: c.review_note || '',
          expense_input_mode: c.expense_input_mode || 'total',
          use_historical_reference: c.use_historical_reference ?? true,
          expenses: c.expenses || {},
          expected_yield_per_acre: c.expected_yield_per_acre ?? '',
          expected_price_per_quintal: c.expected_price_per_quintal ?? '',
          verified_market_price_per_quintal: c.verified_market_price_per_quintal ?? '',
          verified_price_source_note: c.verified_price_source_note || '',
          actual_expenses: c.actual_expenses || [],
        }))
        setCropDrafts(savedInputs)
        const sh = Array.isArray(budgetHist.activePlan.sharedExpenses) ? budgetHist.activePlan.sharedExpenses : []
        setSharedExpenses(sh)
        if (budgetHist.activePlan.availableBudget) setAvailableBudget(String(budgetHist.activePlan.availableBudget))
        recalculate(savedInputs, sh, summary?.location?.state || user?.state, budgetHist.activePlan.availableBudget)
      } else if (allRecs[0] && Array.isArray(allRecs[0].final_plan || allRecs[0].finalPlan) && (allRecs[0].final_plan || allRecs[0].finalPlan).length) {
        setSelectedRecommendationId(allRecs[0].id)
        const planItems = (allRecs[0].final_plan || allRecs[0].finalPlan).map((p) =>
          emptyCropEntry(p.crop_name, p.acres, p.plot_id || '', p.allocation_id || '')
        )
        setCropDrafts(planItems)
        if (allRecs[0].budget > 0) setAvailableBudget(String(allRecs[0].budget))
        recalculate(planItems, [], summary?.location?.state || user?.state, allRecs[0].budget > 0 ? allRecs[0].budget : undefined)
      } else if (Array.isArray(summary?.allocations) && summary.allocations.length) {
        const allocItems = summary.allocations
          .filter((a) => ['active', 'planned'].includes(String(a.cropStatus || '').toLowerCase()))
          .map((a) => emptyCropEntry(a.cropName, a.allocatedAcres, a.plotId || '', a.id))
        const initial = allocItems.length ? allocItems : [emptyCropEntry(user?.currentCrop || 'Soybean', summary?.remainingAcres || 2)]
        setCropDrafts(initial)
        recalculate(initial, [], summary?.location?.state || user?.state)
      } else {
        const initial = [emptyCropEntry(user?.currentCrop || 'Soybean', summary?.remainingAcres || 2)]
        setCropDrafts(initial)
        recalculate(initial, [], summary?.location?.state || user?.state)
      }
    })

    return () => { active = false }
  }, [user, requestedRecommendationId, recalculate, isDailyUse, appMode])

  const loadAllActiveAllocations = () => {
    const activeAllocs = (farmDashboard?.allocations || []).filter((a) =>
      ['active', 'planned'].includes(String(a.cropStatus || '').toLowerCase())
    )
    if (!activeAllocs.length) {
      showToast('No active or planned crop allocations found in your Farm Profile.', 'error')
      return
    }
    const next = activeAllocs.map((a) =>
      emptyCropEntry(a.cropName, a.allocatedAcres, a.plotId || '', a.id)
    )
    setCropDrafts(next)
    setBudgetConfirmed(false)
    recalculate(next, sharedExpenses, farmDashboard?.location?.state || user?.state)
    showToast(`Loaded ${next.length} crop allocation(s) into the budget workspace.`, 'success')
  }

  const loadRecommendationIntoBudget = (recId) => {
    setSelectedRecommendationId(recId)
    const rec = planRecords.find((r) => r.id === recId)
    if (!rec) return
    const items = (rec.final_plan || rec.finalPlan || []).map((p) =>
      emptyCropEntry(p.crop_name, p.acres, p.plot_id || '')
    )
    if (items.length) {
      setCropDrafts(items)
      setBudgetConfirmed(false)
      if (rec.budget > 0) setAvailableBudget(String(rec.budget))
      recalculate(items, sharedExpenses, farmDashboard?.location?.state || user?.state)
    }
  }

  const updateCropDraft = (idx, patch) => {
    setBudgetConfirmed(false)
    setCropDrafts((prev) => prev.map((item, i) => (i === idx ? { ...item, ...patch } : item)))
  }

  const updateExpenseCategory = (idx, catKey, rawVal) => {
    setBudgetConfirmed(false)
    setCropDrafts((prev) =>
      prev.map((item, i) =>
        i === idx ? { ...item, expenses: { ...item.expenses, [catKey]: rawVal } } : item
      )
    )
  }

  const handleAddCrop = () => {
    const cname = newCropName.trim()
    const ac = Number(newCropAcres)
    if (!cname || !Number.isFinite(ac) || ac <= 0) {
      showToast('Enter a valid crop name and positive acreage (> 0).', 'error')
      return
    }
    setBudgetConfirmed(false)
    const next = [...cropDrafts, emptyCropEntry(cname, ac, newCropPlotId)]
    setCropDrafts(next)
    setNewCropName('')
    setNewCropAcres('1')
    setNewCropPlotId('')
    recalculate(next, sharedExpenses, farmDashboard?.location?.state || user?.state)
  }

  const handleRemoveCrop = (idx) => {
    if (cropDrafts.length <= 1) {
      showToast('Keep at least one crop in the budget plan.', 'error')
      return
    }
    setBudgetConfirmed(false)
    const next = cropDrafts.filter((_, i) => i !== idx)
    setCropDrafts(next)
    recalculate(next, sharedExpenses, farmDashboard?.location?.state || user?.state)
  }

  const handleAddSharedExpense = () => {
    const amt = Number(sharedDraft.amount)
    if (!sharedDraft.label.trim() || !Number.isFinite(amt) || amt <= 0) {
      showToast('Enter a label and positive amount for the shared farm expense.', 'error')
      return
    }
    setBudgetConfirmed(false)
    const next = [
      ...sharedExpenses,
      { id: `sh_${Date.now()}`, category: sharedDraft.category, label: sharedDraft.label.trim(), amount: amt },
    ]
    setSharedExpenses(next)
    setSharedDraft({ label: '', category: 'other_expenses', amount: '' })
    recalculate(cropDrafts, next, farmDashboard?.location?.state || user?.state)
  }

  const handleLoadMandiPrice = async (idx) => {
    const item = cropDrafts[idx]
    if (!item?.crop_name?.trim()) return
    setMarketLoadingIndex(idx)
    try {
      const res = await getBudgetPriceReference({
        crop: item.crop_name.trim(),
        district: farmDashboard?.location?.district || user?.district,
        state: farmDashboard?.location?.state || user?.state,
      })
      setMarketInfoByCrop((prev) => ({ ...prev, [item.crop_name]: res }))
      const topRec = res?.records?.[0]
      if (topRec?.modal_price > 0) {
        const next = cropDrafts.map((c, i) =>
          i === idx
            ? {
                ...c,
                verified_market_price_per_quintal: String(topRec.modal_price),
                verified_price_source_note: `AGMARKNET (${topRec.market || 'Mandi'}, ${topRec.arrival_date || 'latest'})`,
              }
            : c
        )
        setCropDrafts(next)
        recalculate(next, sharedExpenses, farmDashboard?.location?.state || user?.state)
        showToast(`Loaded verified mandi price ₹${topRec.modal_price}/quintal for ${item.crop_name}.`, 'success')
      } else {
        showToast(res?.message || 'No live mandi record available; enter your expected price manually if known.', 'error')
      }
    } catch {
      showToast('Official mandi prices could not be loaded.', 'error')
    } finally {
      setMarketLoadingIndex(null)
    }
  }

  const handleSaveConfirmedBudget = async () => {
    const payloadCrops = buildPayloadCrops(cropDrafts)
    if (!payloadCrops.length) {
      showToast('Add at least one crop with positive acreage before saving.', 'error')
      return
    }
    if (!budgetConfirmed) {
      showToast('Please tick the explicit confirmation checkbox before saving your financial plan.', 'error')
      return
    }
    setSavingBudget(true)
    try {
      const cleanedShared = sharedExpenses
        .filter((s) => s.label?.trim() && Number(s.amount) >= 0)
        .map((s) => ({
          id: s.id,
          category: s.category || 'other_expenses',
          label: s.label.trim(),
          amount: Number(s.amount),
        }))
      const res = await saveConfirmedBudgetPlan({
        confirmed: true,
        crops: payloadCrops,
        shared_expenses: cleanedShared,
        state_country: farmDashboard?.location?.state || user?.state || undefined,
        available_budget: Number(availableBudget) > 0 ? Number(availableBudget) : null,
        recommendation_id: selectedRecommendationId || null,
        revision_note: revisionNote.trim() || 'Confirmed crop-wise budget plan',
      }, appMode)
      setRevisions(res.revisions || [])
      if (res.revisions?.length >= 2) {
        setCompareRevB(res.revisions[0].id)
        setCompareRevA(res.revisions[1].id)
      }
      if (res.activePlan?.calculated) setCalculated(res.activePlan.calculated)
      const dash = await getBudgetDashboard(appMode).catch(() => null)
      if (dash) setBudgetDashboard(dash)
      if (user) {
        updateUserProfile({
          ...user,
          budgetPlan: res.activePlan,
          budgetRevisions: res.revisions,
        })
      }
      setRevisionNote('')
      showToast(`Budget plan v${res.revision?.version || ''} confirmed and saved!`, 'success')
    } catch (err) {
      const detail = err?.response?.data?.detail
      const msg = typeof detail === 'object' ? detail?.message : detail
      showToast(msg || 'Could not save budget plan.', 'error')
    } finally {
      setSavingBudget(false)
    }
  }

  const handleAddActualExpense = async (e) => {
    e.preventDefault()
    if (isDailyUse) {
      showToast('Switch to My Farm mode to record private actual farm expenses.', 'error')
      return
    }
    if (!actualConfirmed) {
      showToast('Confirm before recording an actual expense entry.', 'error')
      return
    }
    const amt = Number(actualDraft.amount)
    const selectedCropDraft =
      cropDrafts.find((c) => c.allocation_id && c.allocation_id === actualDraft.allocation_id) ||
      cropDrafts.find((c) => c.crop_name === actualDraft.crop_name) ||
      cropDrafts[0]
    const targetCrop = selectedCropDraft?.crop_name || actualDraft.crop_name
    if (!targetCrop || !Number.isFinite(amt) || amt <= 0) {
      showToast('Select a saved crop and enter a positive amount (> 0).', 'error')
      return
    }
    const qtyVal = actualDraft.quantity !== '' ? Number(actualDraft.quantity) : undefined
    if (qtyVal !== undefined && (!Number.isFinite(qtyVal) || qtyVal <= 0)) {
      showToast('Quantity must be greater than 0 when provided.', 'error')
      return
    }
    setSavingActual(true)
    try {
      const res = await addActualExpenseRecord({
        confirmed: true,
        allocation_id: selectedCropDraft?.allocation_id || undefined,
        crop_name: targetCrop,
        category: actualDraft.category,
        amount: amt,
        quantity: qtyVal,
        unit: actualDraft.unit.trim() || undefined,
        vendor: actualDraft.vendor.trim() || undefined,
        notes: actualDraft.notes.trim() || undefined,
        description: actualDraft.notes.trim() || undefined,
        paid_at: actualDraft.paid_at || undefined,
      }, appMode)
      setRevisions(res.revisions || [])
      if (res.activePlan?.calculated) setCalculated(res.activePlan.calculated)
      if (res.activePlan?.cropsInput) {
        setCropDrafts((prev) =>
          prev.map((item) => {
            const match = res.activePlan.cropsInput.find(
              (c) => c.crop_name?.toLowerCase() === item.crop_name?.toLowerCase()
            )
            return match ? { ...item, actual_expenses: match.actual_expenses || [] } : item
          })
        )
      }
      const dash = await getBudgetDashboard(appMode).catch(() => null)
      if (dash) setBudgetDashboard(dash)
      setActualDraft((prev) => ({
        ...prev,
        amount: '',
        quantity: '',
        unit: '',
        vendor: '',
        notes: '',
      }))
      setActualConfirmed(false)
      showToast('Actual expense recorded & budget revision updated.', 'success')
    } catch (err) {
      const detail = err?.response?.data?.detail
      const msg = typeof detail === 'object' ? detail?.message : detail
      showToast(msg || 'Could not record actual expense (save your budget plan first).', 'error')
    } finally {
      setSavingActual(false)
    }
  }

  const handleCompareRevisions = async () => {
    if (!compareRevA || !compareRevB) return
    try {
      const res = await compareBudgetRevisions(compareRevA, compareRevB, appMode)
      setRevisionCompare(res)
    } catch (err) {
      showToast(err?.response?.data?.detail || 'Need two saved revisions to compare.', 'error')
    }
  }

  const loadRevisionIntoEditor = (rev) => {
    if (!Array.isArray(rev?.crops_input) || !rev.crops_input.length) return
    const next = rev.crops_input.map((c) => ({
      ...emptyCropEntry(c.crop_name, c.acres, c.plot_id || ''),
      expense_input_mode: c.expense_input_mode || 'total',
      use_historical_reference: c.use_historical_reference ?? true,
      expenses: c.expenses || {},
      expected_yield_per_acre: c.expected_yield_per_acre ?? '',
      expected_price_per_quintal: c.expected_price_per_quintal ?? '',
      verified_market_price_per_quintal: c.verified_market_price_per_quintal ?? '',
      verified_price_source_note: c.verified_price_source_note || '',
      actual_expenses: c.actual_expenses || [],
    }))
    setCropDrafts(next)
    setSharedExpenses(rev.shared_expenses || [])
    if (rev.availableBudget) setAvailableBudget(String(rev.availableBudget))
    setBudgetConfirmed(false)
    recalculate(next, rev.shared_expenses || [], farmDashboard?.location?.state || user?.state)
    showToast(`Loaded budget revision v${rev.version} into the editor.`, 'success')
  }

  const plots = Array.isArray(farmDashboard?.plots) ? farmDashboard.plots : []
  const availableBudgetNum = Number(availableBudget) > 0 ? Number(availableBudget) : null

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="Session 5 · Budget Optimizer & Expense Variance"
        title="AI Budget Optimizer & Actual Expense Intelligence"
        description="Plan 13-category crop budgets from farm allocations, record verified actual payments, monitor remaining budget & category variance, and track revisions without fabricated costs or profits."
      />

      {isDailyUse && (
        <GlassCard className="border border-amber-500/35 bg-amber-500/10 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-ink">
            <div className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-amber-600 shrink-0" />
              <span>
                <strong>Daily Use mode active:</strong> Private farm budgets, recorded actual expenses, and saved revisions stay locked in My Farm mode. You can still run stand-alone what-if calculations below.
              </span>
            </div>
            <button
              type="button"
              onClick={() => setAppMode(APP_MODES.MY_FARM)}
              className="rounded-xl bg-gradient-to-r from-emerald to-forest px-3.5 py-2 font-semibold text-white"
            >
              Switch to My Farm
            </button>
          </div>
        </GlassCard>
      )}

      {/* Connected Confirmed Crop Plan / Farm Context */}
      {!isDailyUse && (
        <GlassCard className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-start gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald/10 text-agri">
                <Layers className="h-5 w-5" />
              </span>
              <div className="text-xs">
                <p className="font-bold text-ink">
                  {farmDashboard
                    ? `${farmDashboard.farmerName} · Total ${farmDashboard.totalAcres ?? '—'} ac (${farmDashboard.remainingAcres ?? '—'} ac free, ${plots.length} plot${plots.length === 1 ? '' : 's'})`
                    : 'Stand-alone & Saved Crop Plan Calculator'}
                </p>
                <p className="mt-0.5 text-ink-soft">
                  Load your actual crop allocations or a confirmed crop recommendation plan to calculate budgets, track actual spend, and inspect category variance.
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-end gap-3">
              {Array.isArray(farmDashboard?.allocations) && farmDashboard.allocations.length > 0 && (
                <button
                  type="button"
                  onClick={loadAllActiveAllocations}
                  className="rounded-xl border border-emerald/35 bg-emerald/10 px-3.5 py-2 text-xs font-semibold text-agri hover:bg-emerald/15"
                >
                  Sync Active Crop Allocations ({farmDashboard.allocations.length})
                </button>
              )}
              {planRecords.length > 0 && (
                <div className="w-full sm:w-72">
                  <label className={label}>Load Confirmed Crop Plan</label>
                  <select
                    value={selectedRecommendationId}
                    onChange={(e) => loadRecommendationIntoBudget(e.target.value)}
                    className={field}
                  >
                    <option value="">Custom selection</option>
                    {planRecords.map((rec) => (
                      <option key={rec.id} value={rec.id}>
                        {(rec.final_plan || rec.finalPlan || []).map((i) => `${i.crop_name} (${i.acres} ac)`).join(', ')} ·{' '}
                        {new Date(rec.createdAt).toLocaleDateString()}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
          </div>
        </GlassCard>
      )}

      {/* Top KPI Cards (real computed outputs only) */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatsCard
          icon={Wallet}
          label="Total Farm Investment"
          value={rupees(calculated?.total_farm_investment)}
          tone="from-emerald to-forest"
        />
        <StatsCard
          icon={Calculator}
          label="Weighted Per-Acre Cost"
          value={
            calculated?.weighted_per_acre_investment != null
              ? `${rupees(calculated.weighted_per_acre_investment)} / ac`
              : 'Unavailable'
          }
          tone="from-sky to-emerald"
        />
        <StatsCard
          icon={TrendingUp}
          label="Total Expected Revenue"
          value={
            calculated?.total_expected_revenue?.status === 'available'
              ? rupees(calculated.total_expected_revenue.total)
              : 'Unavailable'
          }
          tone="from-wheat to-earth"
        />
        <StatsCard
          icon={Sprout}
          label="Overall Est. Profit / Loss"
          value={
            calculated?.overall_estimated_profit?.status === 'available'
              ? rupees(calculated.overall_estimated_profit.total)
              : 'Unavailable'
          }
          tone="from-agri to-emerald"
        />
      </div>

      {/* Add Crop / Acreage / Plot Toolbar */}
      <GlassCard className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] pb-3">
          <div>
            <h2 className="font-display text-base font-bold text-ink">Crop &amp; Acreage Selector</h2>
            <p className="text-xs text-ink-soft">
              Add crops from your farm plan, choose acreage &amp; plot, then calculate expenses across all 13 categories.
            </p>
          </div>
          <button
            type="button"
            disabled={calcLoading}
            onClick={() => recalculate(cropDrafts, sharedExpenses, farmDashboard?.location?.state || user?.state)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white shadow-glow disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${calcLoading ? 'animate-spin' : ''}`} />
            {calcLoading ? 'Calculating…' : 'Recalculate Budget'}
          </button>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-4">
          <div className="sm:col-span-2">
            <label className={label}>Add crop</label>
            <input
              list="agrotech-budget-crop-list"
              value={newCropName}
              onChange={(e) => setNewCropName(e.target.value)}
              placeholder="e.g. Soybean, Onion, Wheat"
              className={field}
            />
            <datalist id="agrotech-budget-crop-list">
              {catalogNames.map((c) => (
                <option key={c.id} value={c.name} />
              ))}
            </datalist>
          </div>
          <div>
            <label className={label}>Acres</label>
            <input
              type="number"
              step="0.01"
              min="0.01"
              value={newCropAcres}
              onChange={(e) => setNewCropAcres(e.target.value)}
              className={field}
            />
          </div>
          <div>
            <label className={label}>Plot (Optional)</label>
            <select value={newCropPlotId} onChange={(e) => setNewCropPlotId(e.target.value)} className={field}>
              <option value="">Farm-level</option>
              {plots.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.plotName} ({p.acres} ac)
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={handleAddCrop}
            className="inline-flex items-center gap-1.5 rounded-xl border border-emerald/40 bg-emerald/10 px-4 py-2 text-xs font-semibold text-agri hover:bg-emerald/15"
          >
            <Plus className="h-3.5 w-3.5" /> Add Crop to Budget
          </button>
          <div className="flex items-center gap-2">
            <label className="text-xs font-semibold text-ink-soft">Available Cash Budget (₹ optional):</label>
            <input
              type="number"
              min="1"
              step="1"
              value={availableBudget}
              onChange={(e) => setAvailableBudget(e.target.value)}
              placeholder="e.g. 150000"
              className="w-36 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1.5 text-xs text-ink"
            />
          </div>
        </div>
        {calcError && (
          <p role="alert" className="mt-3 flex items-center gap-2 rounded-xl bg-danger/10 p-3 text-xs text-danger">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{calcError}</span>
          </p>
        )}
      </GlassCard>

      {/* Per-Crop 13-Category Expense Editor + Yield/Price + Scenarios */}
      {cropDrafts.map((crop, idx) => {
        const resultCrop = calculated?.crop_budgets?.[idx]
        const histRef = resultCrop?.historical_reference
        const marketData = marketInfoByCrop[crop.crop_name]
        return (
          <GlassCard key={`${crop.crop_name}-${idx}`} className="p-5 sm:p-6 space-y-5">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--app-border)] pb-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="font-display text-lg font-bold text-ink">
                    {crop.crop_name || `Crop #${idx + 1}`}
                  </h3>
                  <span className="rounded-full bg-emerald/10 px-2.5 py-0.5 text-xs font-bold text-agri">
                    {crop.acres} acres
                  </span>
                  {resultCrop && (
                    <ProvenanceBadge
                      provenance={
                        resultCrop.expense_source === 'farmer_entered'
                          ? 'verified_live_mandi'
                          : resultCrop.expense_source === 'verified_historical_reference'
                          ? 'verified_historical_reference'
                          : 'unavailable'
                      }
                    />
                  )}
                </div>
                {histRef?.status === 'available' ? (
                  <p className="mt-1 text-xs text-ink-soft">
                    Historical {histRef.reference_year} ref: {rupees(histRef.per_acre)}/ac ({rupees(histRef.total_for_acres)} total) — {histRef.geographic_scope}.{' '}
                    {histRef.source_url && (
                      <a href={histRef.source_url} target="_blank" rel="noreferrer" className="font-semibold text-agri underline inline-flex items-center gap-1">
                        Source <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                  </p>
                ) : (
                  <p className="mt-1 text-xs text-ink-soft">
                    No published historical cost benchmark available for this crop; enter itemized local quotes below.
                  </p>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  value={crop.acres}
                  onChange={(e) => updateCropDraft(idx, { acres: e.target.value })}
                  className="w-24 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-1.5 text-xs font-semibold text-ink"
                  aria-label="Allocated acres"
                />
                <select
                  value={crop.plot_id}
                  onChange={(e) => updateCropDraft(idx, { plot_id: e.target.value })}
                  className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-1.5 text-xs text-ink"
                >
                  <option value="">Farm-level</option>
                  {plots.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.plotName} ({p.acres} ac)
                    </option>
                  ))}
                </select>
                {cropDrafts.length > 1 && (
                  <button
                    type="button"
                    onClick={() => handleRemoveCrop(idx)}
                    className="inline-flex items-center gap-1 rounded-lg border border-danger/30 px-2.5 py-1.5 text-xs font-semibold text-danger hover:bg-danger/10"
                  >
                    <Trash2 className="h-3.5 w-3.5" /> Remove
                  </button>
                )}
              </div>
            </div>

            {/* Expense Input Options */}
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-[var(--app-bg)] p-3 text-xs">
              <div className="flex flex-wrap items-center gap-3">
                <label className="font-semibold text-ink">Expense entry mode:</label>
                <label className="inline-flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="radio"
                    checked={(crop.expense_input_mode || 'total') === 'total'}
                    onChange={() => updateCropDraft(idx, { expense_input_mode: 'total' })}
                    className="accent-emerald"
                  />
                  Whole crop (₹)
                </label>
                <label className="inline-flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="radio"
                    checked={crop.expense_input_mode === 'per_acre'}
                    onChange={() => updateCropDraft(idx, { expense_input_mode: 'per_acre' })}
                    className="accent-emerald"
                  />
                  Per acre (₹/ac)
                </label>
              </div>
              <label className="inline-flex items-center gap-2 cursor-pointer text-ink-soft">
                <input
                  type="checkbox"
                  checked={Boolean(crop.use_historical_reference)}
                  onChange={(e) => updateCropDraft(idx, { use_historical_reference: e.target.checked })}
                  className="accent-emerald"
                />
                Fallback to 2018-19 historical benchmark when itemized quotes are empty
              </label>
            </div>

            {/* 13 Expense Categories Grid */}
            <div>
              <p className="mb-2 text-xs font-bold uppercase tracking-wider text-ink-soft">
                13-Category Crop Expense Breakdown ({resultCrop?.entered_categories_count ?? 0}/{categories.length} farmer quotes entered)
              </p>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                {categories.map((cat) => {
                  const row = resultCrop?.expense_breakdown?.find((b) => b.key === cat.key)
                  return (
                    <div key={cat.key} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3">
                      <label className="mb-1 block text-[11px] font-semibold text-ink">{cat.label}</label>
                      <input
                        type="number"
                        min="0"
                        step="1"
                        placeholder={crop.expense_input_mode === 'per_acre' ? '₹ / acre' : '₹ whole crop'}
                        value={crop.expenses?.[cat.key] ?? ''}
                        onChange={(e) => updateExpenseCategory(idx, cat.key, e.target.value)}
                        className={field}
                      />
                      {row?.entered && (
                        <p className="mt-1 text-[10px] text-agri">
                          Per acre: {rupees(row.per_acre)} · Total: {rupees(row.total)}
                        </p>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>

            {/* Yield & Market Price Assumptions */}
            <div className="grid grid-cols-1 gap-4 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-4 lg:grid-cols-3">
              <div>
                <label className={label}>Expected yield (quintals / acre)</label>
                <input
                  type="number"
                  step="0.1"
                  min="0.1"
                  value={crop.expected_yield_per_acre}
                  onChange={(e) => updateCropDraft(idx, { expected_yield_per_acre: e.target.value })}
                  placeholder={
                    resultCrop?.yield_data?.per_acre_quintals != null
                      ? `Ref midpoint: ${resultCrop.yield_data.per_acre_quintals} q/ac`
                      : 'Enter expected q/acre'
                  }
                  className={field}
                />
                <p className="mt-1 text-[10px] text-ink-soft">{resultCrop?.yield_data?.note}</p>
              </div>

              <div>
                <label className={label}>Expected selling price (₹ / quintal)</label>
                <input
                  type="number"
                  step="1"
                  min="1"
                  value={crop.expected_price_per_quintal}
                  onChange={(e) => updateCropDraft(idx, { expected_price_per_quintal: e.target.value })}
                  placeholder="Enter expected mandi rate (₹/q)"
                  className={field}
                />
                <p className="mt-1 text-[10px] text-ink-soft">{resultCrop?.price_data?.note}</p>
              </div>

              <div className="flex flex-col justify-between gap-2">
                <div>
                  <label className={label}>Verified AGMARKNET mandi reference</label>
                  <button
                    type="button"
                    disabled={marketLoadingIndex === idx || !crop.crop_name}
                    onClick={() => handleLoadMandiPrice(idx)}
                    className="w-full rounded-xl border border-emerald/35 bg-emerald/10 px-3 py-2 text-xs font-semibold text-agri hover:bg-emerald/15 disabled:opacity-50"
                  >
                    {marketLoadingIndex === idx ? 'Checking AGMARKNET…' : 'Check Live Official Mandi Price'}
                  </button>
                </div>
                {crop.verified_market_price_per_quintal && (
                  <p className="text-[11px] font-semibold text-agri">
                    Loaded: {rupees(crop.verified_market_price_per_quintal)}/q ({crop.verified_price_source_note})
                  </p>
                )}
                {marketData && !marketData.records?.length && (
                  <p className="text-[10px] text-ink-soft">{marketData.message}</p>
                )}
              </div>
            </div>

            {/* Crop Financial Output Summary & Break-Even */}
            {resultCrop && (
              <div className="space-y-4">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3.5">
                    <p className="text-[10px] font-bold uppercase text-ink-soft">Crop Total Investment</p>
                    <p className="mt-1 font-display text-base font-bold text-ink">{rupees(resultCrop.total_investment)}</p>
                    <p className="mt-0.5 text-ink-soft">
                      {resultCrop.per_acre_investment != null ? `${rupees(resultCrop.per_acre_investment)} / ac` : 'Cost unavailable'}
                    </p>
                  </div>

                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3.5">
                    <p className="text-[10px] font-bold uppercase text-ink-soft">Break-Even Selling Price</p>
                    <p className="mt-1 font-display text-base font-bold text-agri">
                      {resultCrop.break_even_price?.status === 'available'
                        ? `${rupees(resultCrop.break_even_price.price_per_quintal)} / q`
                        : 'Unavailable'}
                    </p>
                    <p className="mt-0.5 text-[10px] text-ink-soft">
                      {resultCrop.break_even_price?.note || resultCrop.break_even_price?.reason}
                    </p>
                  </div>

                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3.5">
                    <p className="text-[10px] font-bold uppercase text-ink-soft">Expected Revenue</p>
                    <p className="mt-1 font-display text-base font-bold text-ink">
                      {resultCrop.expected_revenue?.status === 'available'
                        ? rupees(resultCrop.expected_revenue.total)
                        : 'Unavailable'}
                    </p>
                    <p className="mt-0.5 text-[10px] text-ink-soft">
                      {resultCrop.expected_revenue?.status === 'available'
                        ? `${rupees(resultCrop.expected_revenue.per_acre)}/ac (${resultCrop.expected_revenue.total_yield_quintals} q)`
                        : resultCrop.expected_revenue?.reason}
                    </p>
                  </div>

                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3.5">
                    <p className="text-[10px] font-bold uppercase text-ink-soft">Estimated Profit / Loss</p>
                    <p
                      className={`mt-1 font-display text-base font-bold ${
                        resultCrop.estimated_profit?.is_loss ? 'text-danger' : 'text-agri'
                      }`}
                    >
                      {resultCrop.estimated_profit?.status === 'available'
                        ? rupees(resultCrop.estimated_profit.total)
                        : 'Unavailable'}
                    </p>
                    <p className="mt-0.5 text-[10px] text-ink-soft">
                      {resultCrop.estimated_profit?.status === 'available'
                        ? `${rupees(resultCrop.estimated_profit.per_acre)}/ac (${resultCrop.estimated_profit.margin_pct}% margin)`
                        : resultCrop.estimated_profit?.reason}
                    </p>
                  </div>
                </div>

                {/* Conservative / Expected / Optimistic Scenarios */}
                <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                    <p className="font-display text-sm font-bold text-ink">Financial Scenarios ({crop.crop_name})</p>
                    <span className="text-[11px] text-ink-soft">Indicative only — never guaranteed returns</span>
                  </div>
                  {resultCrop.scenarios?.status === 'available' ? (
                    <div className="grid grid-cols-1 gap-3 md:grid-cols-3 text-xs">
                      {resultCrop.scenarios.items.map((sc) => (
                        <div key={sc.id} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3">
                          <p className="font-bold text-ink">{sc.label}</p>
                          <p className="mt-1 text-ink-soft">
                            Yield: <strong>{sc.yield_quintals} q</strong> · Price: <strong>{rupees(sc.price_per_quintal)}/q</strong>
                          </p>
                          <p className="text-ink-soft">
                            Expenses: <strong>{rupees(sc.expenses)}</strong> · Revenue: <strong>{rupees(sc.revenue)}</strong>
                          </p>
                          <p className={`mt-1 text-sm font-bold ${sc.profit_or_loss < 0 ? 'text-danger' : 'text-agri'}`}>
                            Est. Net: {rupees(sc.profit_or_loss)}
                          </p>
                          <p className="mt-1 text-[10px] text-ink-soft">{sc.assumptions}</p>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-ink-soft">{resultCrop.scenarios?.reason}</p>
                  )}
                </div>
              </div>
            )}
          </GlassCard>
        )
      })}

      {/* Shared Whole-Farm Expenses (Zero Double Counting) & Plot-Wise Breakdown */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <GlassCard className="p-5">
          <h2 className="font-display text-base font-bold text-ink">Shared Farm Expenses (Counted Once)</h2>
          <p className="mt-1 text-xs text-ink-soft">
            Add whole-farm expenses shared across crops (e.g., pump electricity, tractor maintenance). Counted once in Total Farm Investment to prevent double-counting.
          </p>
          <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
            <input
              value={sharedDraft.label}
              onChange={(e) => setSharedDraft((p) => ({ ...p, label: e.target.value }))}
              placeholder="Expense description"
              className={field}
            />
            <select
              value={sharedDraft.category}
              onChange={(e) => setSharedDraft((p) => ({ ...p, category: e.target.value }))}
              className={field}
            >
              {categories.map((c) => (
                <option key={c.key} value={c.key}>{c.label}</option>
              ))}
            </select>
            <div className="flex gap-2">
              <input
                type="number"
                min="0"
                value={sharedDraft.amount}
                onChange={(e) => setSharedDraft((p) => ({ ...p, amount: e.target.value }))}
                placeholder="₹ amount"
                className={field}
              />
              <button
                type="button"
                onClick={handleAddSharedExpense}
                className="shrink-0 rounded-xl bg-emerald/15 px-3 text-xs font-semibold text-agri hover:bg-emerald/25"
              >
                Add
              </button>
            </div>
          </div>

          <div className="mt-3 space-y-2">
            {sharedExpenses.length === 0 ? (
              <p className="text-xs text-ink-soft">No shared farm expenses added.</p>
            ) : (
              sharedExpenses.map((sh) => (
                <div key={sh.id} className="flex items-center justify-between rounded-xl bg-[var(--app-surface)] px-3 py-2 text-xs">
                  <span className="font-semibold text-ink">{sh.label}</span>
                  <div className="flex items-center gap-3">
                    <span className="font-bold text-agri">{rupees(sh.amount)}</span>
                    <button
                      type="button"
                      onClick={() => {
                        const next = sharedExpenses.filter((s) => s.id !== sh.id)
                        setSharedExpenses(next)
                        recalculate(cropDrafts, next, farmDashboard?.location?.state || user?.state)
                      }}
                      className="text-danger hover:underline"
                    >
                      Remove
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </GlassCard>

        <GlassCard className="p-5">
          <h2 className="font-display text-base font-bold text-ink">Plot-Wise &amp; Multi-Crop Investment Summary</h2>
          {calculated ? (
            <div className="mt-3 space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-2">
                <div className="rounded-xl bg-[var(--app-surface)] p-3">
                  <p className="text-ink-soft">Crop Direct Investment</p>
                  <p className="mt-0.5 font-bold text-ink">{rupees(calculated.crop_direct_investment)}</p>
                </div>
                <div className="rounded-xl bg-[var(--app-surface)] p-3">
                  <p className="text-ink-soft">Shared Farm Expenses</p>
                  <p className="mt-0.5 font-bold text-ink">{rupees(calculated.shared_farm_expenses_total)}</p>
                </div>
              </div>

              {availableBudgetNum != null && calculated.total_farm_investment != null && (
                <div>
                  <MetricBar
                    label="Planned investment vs available budget"
                    value={Math.min(100, Math.round((calculated.total_farm_investment / availableBudgetNum) * 100))}
                    tone={calculated.total_farm_investment > availableBudgetNum ? 'from-red-400 to-rose-500' : 'from-agri to-emerald'}
                  />
                  <p className={`mt-1 font-semibold ${calculated.total_farm_investment > availableBudgetNum ? 'text-danger' : 'text-agri'}`}>
                    {calculated.total_farm_investment > availableBudgetNum
                      ? `Shortfall of ${rupees(calculated.total_farm_investment - availableBudgetNum)} vs entered budget`
                      : `${rupees(availableBudgetNum - calculated.total_farm_investment)} remaining within available budget`}
                  </p>
                </div>
              )}

              <div className="space-y-1.5">
                <p className="font-bold text-ink-soft">By Plot:</p>
                {(calculated.plot_wise_investment || []).map((pw, idx) => (
                  <div key={`${pw.plot_name}-${idx}`} className="flex items-center justify-between rounded-lg bg-[var(--app-surface)] px-3 py-2">
                    <span className="font-semibold text-ink">
                      {pw.plot_name} ({pw.allocated_acres} ac · {pw.crops.join(', ')})
                    </span>
                    <span className="font-bold text-agri">
                      {pw.estimated_investment != null ? rupees(pw.estimated_investment) : 'Incomplete cost'}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <p className="mt-2 text-xs text-ink-soft">Click Recalculate Budget above to view plot-wise totals.</p>
          )}
        </GlassCard>
      </div>

      {!isDailyUse && (
        <BudgetVarianceDashboard
          calculated={calculated}
          dashboardData={budgetDashboard}
          ledger={budgetDashboard?.actual_expenses_ledger || []}
          cropChangeNotices={budgetDashboard?.crop_change_notices || []}
        />
      )}

      {/* Explicit Confirmation & Save Versioned Budget */}
      {!isDailyUse && (
        <GlassCard className="border border-emerald/25 p-5 sm:p-6">
        <h2 className="font-display text-base font-bold text-ink">Confirm &amp; Save Versioned Financial Plan</h2>
        <p className="mt-1 text-xs text-ink-soft">
          Saving creates a new tracked revision so you can inspect previous estimates or update actual expenses during cultivation.
        </p>

        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <div>
            <label className={label}>Revision Note (Optional)</label>
            <input
              value={revisionNote}
              onChange={(e) => setRevisionNote(e.target.value)}
              placeholder="e.g. Verified local dealer quotes for Kharif Soybean"
              className={field}
            />
          </div>
          <div className="flex items-end">
            <label className="flex items-start gap-2.5 text-xs font-semibold text-ink cursor-pointer">
              <input
                type="checkbox"
                checked={budgetConfirmed}
                onChange={(e) => setBudgetConfirmed(e.target.checked)}
                className="mt-0.5 h-4 w-4 accent-emerald"
              />
              <span>
                I confirm these expense assumptions, historical/reference labels, and acknowledge revenue &amp; profit scenarios are non-guaranteed estimates.
              </span>
            </label>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap gap-3">
          <button
            type="button"
            disabled={savingBudget || !budgetConfirmed}
            onClick={handleSaveConfirmedBudget}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white shadow-glow disabled:opacity-50"
          >
            <CheckCircle2 className="h-4 w-4" />
            {savingBudget ? 'Saving Revision…' : 'Confirm & Save Budget Plan'}
          </button>
        </div>
      </GlassCard>
      )}

      {/* Log Actual Expenses Later + Budget Revision History & Comparison */}
      {!isDailyUse && (
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <GlassCard className="p-5">
          <h2 className="font-display text-base font-bold text-ink">Record Actual Payment / Expense</h2>
          <p className="mt-1 text-xs text-ink-soft">
            Track real cash spent on a saved budget crop without losing your earlier planned estimate ({rupees(calculated?.actual_spent_total || 0)} actual spent so far).
          </p>
          <form onSubmit={handleAddActualExpense} className="mt-4 space-y-3">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className={label}>Saved Crop *</label>
                <select
                  value={actualDraft.crop_name || cropDrafts[0]?.crop_name || ''}
                  onChange={(e) => {
                    const chosen = cropDrafts.find((c) => c.crop_name === e.target.value)
                    setActualDraft((p) => ({
                      ...p,
                      crop_name: e.target.value,
                      allocation_id: chosen?.allocation_id || '',
                    }))
                  }}
                  className={field}
                >
                  {cropDrafts.map((c, i) => (
                    <option key={`${c.crop_name}-${i}`} value={c.crop_name}>
                      {c.crop_name} ({c.acres} ac)
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className={label}>Category *</label>
                <select
                  value={actualDraft.category}
                  onChange={(e) => setActualDraft((p) => ({ ...p, category: e.target.value }))}
                  className={field}
                >
                  {categories.map((c) => (
                    <option key={c.key} value={c.key}>{c.label}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className={label}>Actual Amount Paid (₹) *</label>
                <input
                  type="number"
                  min="0.01"
                  step="0.01"
                  value={actualDraft.amount}
                  onChange={(e) => setActualDraft((p) => ({ ...p, amount: e.target.value }))}
                  placeholder="e.g. 4200"
                  className={field}
                />
              </div>
              <div>
                <label className={label}>Payment Date *</label>
                <input
                  type="date"
                  value={actualDraft.paid_at}
                  onChange={(e) => setActualDraft((p) => ({ ...p, paid_at: e.target.value }))}
                  className={field}
                />
              </div>
              <div>
                <label className={label}>Quantity (optional)</label>
                <input
                  type="number"
                  min="0.01"
                  step="0.01"
                  value={actualDraft.quantity}
                  onChange={(e) => setActualDraft((p) => ({ ...p, quantity: e.target.value }))}
                  placeholder="e.g. 25"
                  className={field}
                />
              </div>
              <div>
                <label className={label}>Unit (optional)</label>
                <input
                  value={actualDraft.unit}
                  onChange={(e) => setActualDraft((p) => ({ ...p, unit: e.target.value }))}
                  placeholder="e.g. kg, bags, litres"
                  className={field}
                />
              </div>
              <div>
                <label className={label}>Vendor / Supplier</label>
                <input
                  value={actualDraft.vendor}
                  onChange={(e) => setActualDraft((p) => ({ ...p, vendor: e.target.value }))}
                  placeholder="e.g. Agro Seva Kendra"
                  className={field}
                />
              </div>
              <div>
                <label className={label}>Notes / Receipt Ref</label>
                <input
                  value={actualDraft.notes}
                  onChange={(e) => setActualDraft((p) => ({ ...p, notes: e.target.value }))}
                  placeholder="e.g. Receipt #104, batch 2"
                  className={field}
                />
              </div>
            </div>
            <label className="flex items-center gap-2 text-xs font-semibold text-ink cursor-pointer">
              <input
                type="checkbox"
                checked={actualConfirmed}
                onChange={(e) => setActualConfirmed(e.target.checked)}
                className="h-4 w-4 accent-emerald"
              />
              Confirm recording this actual payment entry
            </label>
            <button
              type="submit"
              disabled={savingActual || !actualConfirmed}
              className="rounded-xl border border-emerald/40 bg-emerald/10 px-4 py-2 text-xs font-semibold text-agri hover:bg-emerald/15 disabled:opacity-50"
            >
              {savingActual ? 'Recording…' : 'Record Actual Expense'}
            </button>
          </form>
        </GlassCard>

        <GlassCard className="p-5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <History className="h-4 w-4 text-agri" />
              <h2 className="font-display text-base font-bold text-ink">Budget Version History ({revisions.length})</h2>
            </div>
          </div>
          {revisions.length === 0 ? (
            <p className="mt-3 text-xs text-ink-soft">
              No saved budget versions yet. Confirm and save a budget above to track revisions over time.
            </p>
          ) : (
            <div className="mt-3 space-y-2.5">
              {revisions.slice(0, 6).map((rev) => (
                <div key={rev.id} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-bold text-ink">
                      v{rev.version || '?'} · {rev.note || 'Budget snapshot'}
                    </p>
                    <button
                      type="button"
                      onClick={() => loadRevisionIntoEditor(rev)}
                      className="rounded-lg border border-emerald/30 px-2.5 py-1 text-[11px] font-semibold text-agri hover:bg-emerald/10"
                    >
                      Load in Editor
                    </button>
                  </div>
                  <p className="mt-1 text-ink-soft">
                    Saved {new Date(rev.savedAt).toLocaleString()} · Investment: {rupees(rev.total_farm_investment)} · Actual Spent: {rupees(rev.actual_spent_total)}
                  </p>
                </div>
              ))}
            </div>
          )}

          {revisions.length >= 2 && (
            <div className="mt-4 border-t border-[var(--app-border)] pt-3 space-y-2">
              <div className="flex items-center gap-2">
                <Scale className="h-4 w-4 text-agri" />
                <p className="text-xs font-bold text-ink">Compare Two Revisions</p>
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                <select value={compareRevA} onChange={(e) => setCompareRevA(e.target.value)} className={field}>
                  {revisions.map((r) => (
                    <option key={r.id} value={r.id}>v{r.version} ({new Date(r.savedAt).toLocaleDateString()})</option>
                  ))}
                </select>
                <select value={compareRevB} onChange={(e) => setCompareRevB(e.target.value)} className={field}>
                  {revisions.map((r) => (
                    <option key={r.id} value={r.id}>v{r.version} ({new Date(r.savedAt).toLocaleDateString()})</option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={handleCompareRevisions}
                  className="rounded-xl bg-emerald/15 px-3 py-2 text-xs font-semibold text-agri hover:bg-emerald/25"
                >
                  Compare Delta
                </button>
              </div>
              {revisionCompare && (
                <div className="rounded-xl bg-[var(--app-bg)] p-3 text-xs space-y-1">
                  <p>
                    <strong>Investment Delta:</strong>{' '}
                    {revisionCompare.deltas?.investment_delta != null
                      ? `${revisionCompare.deltas.investment_delta >= 0 ? '+' : ''}${rupees(revisionCompare.deltas.investment_delta)}`
                      : 'Unavailable'}
                  </p>
                  <p>
                    <strong>Actual Spent Delta:</strong>{' '}
                    {revisionCompare.deltas?.actual_spent_delta >= 0 ? '+' : ''}
                    {rupees(revisionCompare.deltas?.actual_spent_delta)}
                  </p>
                  <p>
                    <strong>Profit Estimate Delta:</strong>{' '}
                    {revisionCompare.deltas?.estimated_profit_delta != null
                      ? `${revisionCompare.deltas.estimated_profit_delta >= 0 ? '+' : ''}${rupees(revisionCompare.deltas.estimated_profit_delta)}`
                      : 'Unavailable without complete revenue data'}
                  </p>
                </div>
              )}
            </div>
          )}
        </GlassCard>
      </div>
      )}

      <div className="flex items-start gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5 text-xs text-ink-soft">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-agri" />
        <p>
          {calculated?.disclaimer ||
            'Historical 2018-19 Maharashtra Cost-C figures are reference benchmarks only, not verified local quotes. Revenue, break-even, and financial scenarios are analytical estimates and are never guaranteed.'}
        </p>
      </div>
    </div>
  )
}

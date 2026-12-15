import { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle, CalendarCheck, CalendarDays, CheckCircle2, ChevronLeft, ChevronRight,
  Clock3, CloudSun, Droplets, ExternalLink, Info, LoaderCircle, MapPin, RefreshCw, Save,
  Sprout, Tractor, Wheat,
} from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import { getCropNames, getFarmerCropGuide } from '../../services/knowledgeService.js'
import { updateProfile } from '../../services/farmerService.js'
import { getWeatherSnapshot } from '../../services/weatherService.js'

const MONTHS = {
  jan: 0, january: 0, feb: 1, february: 1, mar: 2, march: 2, apr: 3, april: 3,
  may: 4, jun: 5, june: 5, jul: 6, july: 6, aug: 7, august: 7,
  sep: 8, sept: 8, september: 8, oct: 9, october: 9, nov: 10, november: 10,
  dec: 11, december: 11,
}
const MONTH_PATTERN = 'Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?'

function localIsoDate(date) {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function monthIndex(name) {
  return MONTHS[String(name || '').toLowerCase().replace('.', '')]
}

function fullDate(iso) {
  if (!iso) return 'Choose a date'
  const [year, month, day] = iso.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString(undefined, { month: 'long', day: 'numeric', year: 'numeric' })
}

function addDays(iso, days) {
  const [year, month, day] = iso.split('-').map(Number)
  const date = new Date(year, month - 1, day)
  date.setDate(date.getDate() + days)
  return localIsoDate(date)
}

function addMonths(iso, months) {
  const [year, month, day] = iso.split('-').map(Number)
  const date = new Date(year, month - 1, day)
  const targetDay = date.getDate()
  date.setDate(1)
  date.setMonth(date.getMonth() + months)
  const lastDay = new Date(date.getFullYear(), date.getMonth() + 1, 0).getDate()
  date.setDate(Math.min(targetDay, lastDay))
  return localIsoDate(date)
}

function getPlantingWindows(text = '') {
  const source = String(text)
  const windows = []
  const rangePattern = new RegExp(`\\b(${MONTH_PATTERN})\\.?\\s*(\\d{1,2})?\\s*(?:–|—|-|\\bto\\b)\\s*(?:(${MONTH_PATTERN})\\.?\\s*)?(\\d{1,2})?`, 'gi')
  let match
  while ((match = rangePattern.exec(source))) {
    const startMonth = monthIndex(match[1])
    const endMonth = monthIndex(match[3]) ?? startMonth
    if (startMonth === undefined || endMonth === undefined) continue
    const startDay = Math.max(1, Number(match[2] || 1))
    const endDay = Math.max(1, Number(match[4] || (match[3] ? new Date(2024, endMonth + 1, 0).getDate() : startDay)))
    windows.push({ startMonth, startDay, endMonth, endDay, source: match[0].trim() })
  }

  // If the guide only gives a month (for example, “beginning of monsoon (July to September)”),
  // use each month as a broad window so the farmer still gets an editable date suggestion.
  if (!windows.length) {
    const monthPattern = new RegExp(`\\b(${MONTH_PATTERN})\\.?`, 'gi')
    while ((match = monthPattern.exec(source))) {
      const month = monthIndex(match[1])
      if (month !== undefined && !windows.some((window) => window.startMonth === month)) {
        windows.push({ startMonth: month, startDay: 1, endMonth: month, endDay: new Date(2024, month + 1, 0).getDate(), source: match[0] })
      }
    }
  }
  return windows
}

function nextPlantingWindow(crop, today = new Date()) {
  const text = crop?.sowing?.time || ''
  const windows = getPlantingWindows(text)
  if (!windows.length) return null
  const todayIso = localIsoDate(today)
  const options = windows.map((window) => {
    let year = today.getFullYear()
    let start = new Date(year, window.startMonth, window.startDay)
    let endYear = year + (window.endMonth < window.startMonth ? 1 : 0)
    let end = new Date(endYear, window.endMonth, window.endDay)
    if (localIsoDate(end) < todayIso) {
      year += 1
      start = new Date(year, window.startMonth, window.startDay)
      endYear = year + (window.endMonth < window.startMonth ? 1 : 0)
      end = new Date(endYear, window.endMonth, window.endDay)
    }
    const suggested = start < today ? today : start
    return { ...window, start: localIsoDate(suggested), end: localIsoDate(end) }
  }).sort((a, b) => a.start.localeCompare(b.start))
  return options[0] || null
}

function selectedDateMatchesWindow(crop, isoDate) {
  if (!isoDate) return true
  const windows = getPlantingWindows(crop?.sowing?.time || '')
  if (!windows.length) return null
  const [year, month, day] = isoDate.split('-').map(Number)
  const date = new Date(year, month - 1, day)
  return windows.some((window) => {
    for (const startYear of [year - 1, year]) {
      const start = new Date(startYear, window.startMonth, window.startDay)
      const endYear = startYear + (window.endMonth < window.startMonth ? 1 : 0)
      const end = new Date(endYear, window.endMonth, window.endDay)
      if (date >= start && date <= end) return true
    }
    return false
  })
}

function durationInfo(crop) {
  if (!crop || crop.category === 'fruit' || /perennial|from flowering|from fruit set/i.test(crop.duration || '')) return null
  const text = String(crop.duration || '')
  const range = text.match(/(\d+)\s*(?:–|—|-|to)\s*(\d+)\s*(days?|months?)/i)
  if (range) return { min: Number(range[1]), max: Number(range[2]), unit: range[3].toLowerCase().startsWith('month') ? 'months' : 'days' }
  const single = text.match(/(\d+)\s*(days?|months?)/i)
  return single ? { min: Number(single[1]), max: Number(single[1]), unit: single[2].toLowerCase().startsWith('month') ? 'months' : 'days' } : null
}

function cropPlanDuration(crop) {
  const text = String(crop?.duration || '')
  const perennial = crop?.category === 'fruit' || /perennial/i.test(text)
  const stageAnchor = text.match(/from\s+(flowering|fruit\s+set|fruit\s+pruning|pruning)\s+to/i)
  const anchor = stageAnchor ? stageAnchor[1].toLowerCase() : 'sowing / planting'
  const isPlantingAnchor = !stageAnchor
  const productiveRange = text.match(/productive\s+for\s+(\d+)\s*(?:–|—|-|to)\s*(\d+)\s*days?/i)
  const firstCut = text.match(/(\d+)\s*days?\s+to\s+(?:1st|first)\s+cutting/i)
  if (productiveRange && firstCut) {
    return { days: Number(firstCut[1]) + Number(productiveRange[2]), label: text, perennial, anchor, isPlantingAnchor }
  }
  const range = text.match(/(\d+)\s*(?:–|—|-|to)\s*(\d+)\s*(days?|months?)/i)
  if (range) {
    const max = Number(range[2])
    const days = range[3].toLowerCase().startsWith('month') ? Math.round(max * 30.4375) : max
    return { days, label: text, perennial, anchor, isPlantingAnchor }
  }
  const single = text.match(/(\d+)\s*(days?|months?)/i)
  if (single) {
    const amount = Number(single[1])
    return { days: single[2].toLowerCase().startsWith('month') ? Math.round(amount * 30.4375) : amount, label: text, perennial, anchor, isPlantingAnchor }
  }
  // Orchard guides without a first-harvest duration still get a useful first-year
  // maintenance calendar; the interface explicitly marks it as an annual view.
  return { days: 365, label: text || 'Duration not listed', perennial, anchor, isPlantingAnchor }
}

function operationDays(text = '') {
  const days = new Set()
  const source = String(text)
  const dasPattern = /(\d{1,3})(?:\s*(?:–|—|-|to)\s*(\d{1,3}))?\s*(?:DAS|days?\s+after\s+sowing|days?\s+after\s+planting)/gi
  let match
  while ((match = dasPattern.exec(source))) days.add(match[2] ? Math.round((Number(match[1]) + Number(match[2])) / 2) : Number(match[1]))
  const weekPattern = /(\d{1,2})(?:st|nd|rd|th)?\s*weeks?/gi
  while ((match = weekPattern.exec(source))) days.add(Number(match[1]) * 7)
  const monthPattern = /(\d{1,2})(?:st|nd|rd|th)?\s*months?/gi
  while ((match = monthPattern.exec(source))) days.add(Number(match[1]) * 30)
  return [...days].filter((day) => day > 0).sort((a, b) => a - b)
}

function growthPhase(crop, day, durationDays, anchor = 'sowing / planting') {
  const anchorLabel = `${anchor.charAt(0).toUpperCase()}${anchor.slice(1)}`
  if (day < 0) return anchor === 'sowing / planting' ? 'Land preparation' : `Prepare for ${anchor}`
  if (day === 0) return anchor === 'sowing / planting' ? 'Sowing / planting' : `${anchorLabel} begins`
  if (day <= Math.max(7, Math.round(durationDays * 0.08))) return 'Establishment'
  const progress = day / durationDays
  if (progress < 0.35) return 'Vegetative growth'
  if (progress < 0.6) return crop?.category === 'fruit' ? 'Flowering / fruit set' : 'Flowering / marketable-part formation'
  if (progress < 0.84) return crop?.category === 'field_crop' ? 'Pod / grain filling' : 'Fruit / head / bulb development'
  return crop?.category === 'fruit' ? 'Fruit maturity / harvest preparation' : 'Maturity / harvest preparation'
}

function buildDailyPlan(crop, startDate) {
  if (!crop || !startDate) return []
  const cycle = cropPlanDuration(crop)
  const pests = crop.pest_disease?.pests || []
  const diseases = crop.pest_disease?.diseases || []
  const symptoms = [...pests, ...diseases].slice(0, 3).map((issue) => issue.name).filter(Boolean)
  const events = new Map()
  const addEvent = (day, title, detail) => {
    if (!Number.isFinite(day) || day < -7 || day > cycle.days) return
    if (!events.has(day)) events.set(day, [])
    events.get(day).push({ title, detail })
  }

  if (cycle.isPlantingAnchor && crop.soil?.preparation) addEvent(-7, 'Prepare the field', crop.soil.preparation)
  else addEvent(-7, 'Prepare for the crop-cycle start', `Confirm the ${cycle.anchor} stage, irrigation access, orchard/field sanitation, and local weather outlook before this plan begins.`)
  if (cycle.isPlantingAnchor) {
    addEvent(-6, 'Check field readiness', `Review the soil and pH guidance (${crop.soil?.type || 'soil type not listed'}${crop.soil?.ph ? `; pH ${crop.soil.ph}` : ''}), drainage, irrigation access, and the local weather outlook before planting.`)
    addEvent(-5, 'Arrange healthy planting material', `Use the crop guide seed rate (${crop.sowing?.seed_rate || 'not listed'}). Confirm the selected variety and seed/planting material suit your district and season.`)
    addEvent(-3, 'Prepare the planting layout', [crop.sowing?.spacing, crop.sowing?.depth, crop.sowing?.method].filter(Boolean).join(' ') || 'Confirm planting depth, spacing, and method with the local crop package of practices.')
    addEvent(3, 'Check crop establishment', 'Inspect representative parts of the field for germination or transplant survival, gaps, crusting, standing water, and moisture stress. Correct only where needed.')
  } else {
    addEvent(-6, 'Check orchard / field condition', `Review crop-specific soil (${crop.soil?.type || 'not listed'}${crop.soil?.ph ? `; pH ${crop.soil.ph}` : ''}), moisture, drainage, and canopy condition before the ${cycle.anchor} stage.`)
    addEvent(-5, 'Prepare for the crop stage', 'Arrange clean tools and any needed harvest bags or support materials. Confirm the crop stage in the field before following this calendar.')
    addEvent(-3, 'Review the crop protection plan', 'Check crop-specific pest symptoms and confirm that any treatment is currently approved for this crop and stage before use.')
    addEvent(3, 'Recheck the crop-cycle stage', `Check whether the crop is progressing through ${cycle.anchor} and note fruit set, crop condition, and moisture.`)
  }
  if (cycle.isPlantingAnchor) {
    addEvent(0, 'Sow / plant the selected crop', `${crop.sowing?.time ? `The crop guide planting window is ${crop.sowing.time}. ` : ''}${[crop.sowing?.method, crop.sowing?.seed_rate, crop.sowing?.spacing, crop.sowing?.depth].filter(Boolean).join(' · ') || 'Follow the local crop package of practices and use healthy planting material.'}`)
    if (crop.fertilizer?.basal) addEvent(0, 'Nutrition at planting', `${crop.fertilizer.basal}${crop.fertilizer.npk ? ` Guide N–P₂O₅–K₂O reference: ${crop.fertilizer.npk}.` : ''} Base quantities on a recent soil test and local university advice.`)
  } else {
    addEvent(0, `Start the ${cycle.anchor} crop-cycle clock`, `This crop guide measures ${crop.duration} from ${cycle.anchor}, not from planting. Select the date this stage begins to align the dates below; orchard establishment and care start earlier and continue after this cycle.`)
  }
  addEvent(3, 'Check crop establishment', 'Inspect representative parts of the field for germination or transplant survival, gaps, crusting, standing water, and moisture stress. Correct only where needed.')
  addEvent(7, 'First weekly field walk', 'Check early weeds and crop stand. Remove weeds while small using a method known to be safe for this crop and growth stage; avoid disturbing crop roots.')

  for (const stage of crop.water?.critical_stages || []) {
    const offset = stageOffset(stage)
    if (offset !== null) addEvent(offset, 'Crop-guide critical stage', `${stage}. Check the crop and root-zone moisture. Irrigate only when field condition, rainfall, and the crop guide indicate a need; avoid waterlogging.`)
  }
  const topDressing = String(crop.fertilizer?.top_dressing || '')
  const stageTerms = ['crown root initiation', 'cri', 'tillering', 'jointing', 'panicle initiation', 'knee-high', 'knee high', 'tasselling', 'tasseling', 'flowering', 'pod formation', 'pod filling', 'fruit set', 'fruit development', 'heading', 'booting', 'branching']
  for (const stage of crop.water?.critical_stages || []) {
    const offset = stageOffset(stage)
    const stageText = stage.toLowerCase()
    const matchedTerm = stageTerms.find((term) => stageText.includes(term) && topDressing.toLowerCase().includes(term))
    if (offset !== null && matchedTerm) addEvent(offset, 'Nutrition aligned to crop stage', `${topDressing} Use soil-test and local extension guidance for the rate.`)
  }
  for (const day of operationDays(crop.fertilizer?.top_dressing || '')) {
    addEvent(day, 'Crop-guide nutrition timing', `${crop.fertilizer.top_dressing} Use a soil-test based quantity and follow local extension recommendations before applying.`)
  }
  if (cycle.isPlantingAnchor && crop.fertilizer?.organic) addEvent(-4, 'Organic matter and soil preparation', `${crop.fertilizer.organic} Check the local package of practices and soil test before application.`)
  if (crop.fertilizer?.micronutrients) addEvent(Math.round(cycle.days * 0.25), 'Micronutrient note', `${crop.fertilizer.micronutrients} Apply only when the deficiency/soil test and local recommendation support it.`)
  if (crop.pest_disease?.general_care) addEvent(Math.round(cycle.days * 0.25), 'Crop-protection scouting note', crop.pest_disease.general_care)
  if (crop.harvesting?.indicators) addEvent(Math.max(1, cycle.days - 7), 'Check harvest maturity', `${crop.harvesting.indicators} Use crop maturity signs, not the estimated date alone.`)
  if (crop.harvesting?.method) addEvent(cycle.days, 'Harvest / first picking window', `${crop.harvesting.method}. Guide duration: ${crop.duration || 'not listed'}; the calendar end is an estimate, so harvest only when crop maturity indicators are met.`)

  const result = []
  for (let day = -7; day <= cycle.days; day += 1) {
    const phase = growthPhase(crop, day, cycle.days, cycle.anchor)
    const routine = day < 0
      ? 'Check field access, drainage, soil moisture, and weather; avoid field work on unsafe or saturated ground.'
      : `Walk representative field areas and inspect ${phase.toLowerCase()} progress. Check root-zone moisture and rainfall/forecast before irrigation; do not irrigate by a fixed calendar when the soil is already wet.`
    const scout = day < 0
      ? 'Keep planting material and tools clean. Note any existing pest or disease history for this field.'
      : `Scout for ${symptoms.length ? symptoms.join(', ') : 'unusual spots, insects, wilting, or nutrient stress'}. Record what you see; do not apply a pesticide just because a date appears on this calendar.`
    const scheduled = events.get(day) || []
    const dayTitle = day < 0 ? `${Math.abs(day)} day${day === -1 ? '' : 's'} before ${cycle.anchor}` : day === 0 ? `Day 0 · ${cycle.anchor}` : `Day ${day}`
    result.push({ day, date: addDays(startDate, day), dayTitle, phase, routine, scout, scheduled })
  }
  return result
}

function groupDailyPlan(days, anchor = 'planting') {
  if (!days.length) return []
  const groups = []
  const before = days.filter((item) => item.day < 0)
  if (before.length) groups.push({ title: `Before ${anchor}`, range: `Day −${Math.abs(before[0].day)} to −1`, days: before })
  const after = days.filter((item) => item.day >= 0)
  for (let index = 0; index < after.length; index += 7) {
    const week = after.slice(index, index + 7)
    groups.push({ title: `Week ${Math.floor(week[0].day / 7) + 1}`, range: `Day ${week[0].day}–${week.at(-1).day}`, days: week })
  }
  return groups
}

function farmAreaAcres(profile) {
  const text = String(profile?.farmArea || profile?.cropRecommendationInputs?.farm_area || '').trim()
  const match = text.match(/[\d,]+(?:\.\d+)?/)
  if (!match) return null
  const amount = Number(match[0].replace(/,/g, ''))
  const unit = text.slice(match.index + match[0].length).toLowerCase()
  if (!Number.isFinite(amount) || amount <= 0) return null
  if (/\b(ha|hectare|hectares)\b/.test(unit)) return amount * 2.47105
  if (/\b(ac|acre|acres)\b/.test(unit)) return amount
  return null
}

function scaledNpkGuide(npkText, acres) {
  if (!acres || !/kg\s*\/\s*acre/i.test(npkText || '')) return null
  const ratios = [...String(npkText || '').matchAll(/(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)/g)]
  if (ratios.length !== 1) return null
  const match = ratios[0]
  if (!match) return null
  return [Number(match[1]), Number(match[2]), Number(match[3])].map((amount) => Math.round(amount * acres * 100) / 100)
}

function stageOffset(stage = '') {
  const text = String(stage)
  if (/\b(before|prior to)\s+(harvest|picking)\b/i.test(text)) return null
  const range = text.match(/(\d{1,3})\s*(?:–|—|-|to)\s*(\d{1,3})\s*(?:DAS|days?\s+after\s+sowing|days?)/i)
  if (range) return Math.round((Number(range[1]) + Number(range[2])) / 2)
  const single = text.match(/(?:first\s+)?(\d{1,3})\s*(?:DAS|days?\s+after\s+sowing|days?)/i)
  return single ? Number(single[1]) : null
}

function farmLocation(profile) {
  return profile?.weatherLocation || profile?.cropRecommendationInputs?.location || [profile?.village, profile?.district, profile?.state].filter(Boolean).join(', ') || 'Location not set'
}

function normalize(value = '') {
  return String(value).toLocaleLowerCase().replace(/[^\p{L}\p{N}]/gu, '')
}

function categoryLabel(category) {
  if (category === 'vegetable') return 'Vegetable'
  if (category === 'fruit') return 'Fruit'
  return 'Field crop'
}

function InfoTile({ icon: Icon, label, value }) {
  return (
    <div className="rounded-2xl border border-[var(--app-border)] bg-[var(--app-bg)] p-4">
      <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald/10 text-agri"><Icon className="h-4 w-4" /></span>
      <p className="mt-3 text-[10px] font-bold uppercase tracking-wide text-ink-soft">{label}</p>
      <p className="mt-1 text-sm font-semibold leading-relaxed text-ink">{value || 'Not provided in crop guide'}</p>
    </div>
  )
}

function TimelineItem({ icon: Icon, title, date, detail, isLast }) {
  return (
    <div className="relative flex gap-3 pb-5 last:pb-0">
      {!isLast && <span className="absolute left-[17px] top-9 h-[calc(100%-20px)] w-px bg-emerald/20" />}
      <span className="relative z-10 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-emerald to-forest text-white shadow-glow"><Icon className="h-4 w-4" /></span>
      <div className="min-w-0 flex-1 rounded-xl border border-[var(--app-border)] bg-white p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm font-bold text-ink">{title}</p>
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald/10 px-2.5 py-1 text-[11px] font-semibold text-agri"><CalendarDays className="h-3 w-3" />{date}</span>
        </div>
        <p className="mt-1.5 text-xs leading-relaxed text-ink-soft">{detail}</p>
      </div>
    </div>
  )
}

export default function SeasonalPlannerPage() {
  const { user, updateUserProfile } = useAuth()
  const { showToast } = useToast()
  const savedPlan = user?.seasonalPlan || {}
  const [cropOptions, setCropOptions] = useState([])
  const [cropId, setCropId] = useState(savedPlan.cropId || user?.currentCropId || '')
  const [cropGuide, setCropGuide] = useState(null)
  const [startDate, setStartDate] = useState(savedPlan.startDate || '')
  const [customStart, setCustomStart] = useState(Boolean(savedPlan.customStart))
  const [activePlanWeek, setActivePlanWeek] = useState(0)
  const [weatherSnapshot, setWeatherSnapshot] = useState(null)
  const [weatherLoadError, setWeatherLoadError] = useState('')
  const [loadingCrops, setLoadingCrops] = useState(true)
  const [loadingGuide, setLoadingGuide] = useState(false)
  const [saving, setSaving] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [savedSnapshot, setSavedSnapshot] = useState(JSON.stringify({
    cropId: savedPlan.cropId || user?.currentCropId || '',
    startDate: savedPlan.startDate || '',
    customStart: Boolean(savedPlan.customStart),
    cropName: savedPlan.cropName || user?.currentCrop || '',
  }))

  useEffect(() => {
    let active = true
    getCropNames()
      .then((items) => {
        if (!active) return
        setCropOptions(items)
        const savedCropName = savedPlan.cropName || user?.currentCrop || ''
        const preferred = items.find((item) => item.id === cropId)
          || items.find((item) => normalize(item.name) === normalize(savedCropName))
          || items[0]
        if (preferred && !cropId) setCropId(preferred.id)
      })
      .catch((error) => { if (active) setLoadError(error.response?.data?.detail || 'Crop timing data could not be loaded. Check the app connection and try again.') })
      .finally(() => { if (active) setLoadingCrops(false) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!cropId) return undefined
    let active = true
    setLoadingGuide(true)
    setLoadError('')
    getFarmerCropGuide(cropId, '')
      .then((guide) => {
        if (!active) return
        setCropGuide(guide)
        if (!startDate) {
          const window = nextPlantingWindow(guide)
          setStartDate(window?.start || localIsoDate(new Date()))
        }
      })
      .catch((error) => { if (active) { setCropGuide(null); setLoadError(error.response?.data?.detail || 'The crop-specific growing guide could not be loaded.') } })
      .finally(() => { if (active) setLoadingGuide(false) })
    return () => { active = false }
  }, [cropId])

  useEffect(() => {
    const location = farmLocation(user)
    if (!location || location === 'Location not set') {
      setWeatherSnapshot(null)
      setWeatherLoadError('Add a village or district in your profile to include local forecast details.')
      return undefined
    }
    let active = true
    setWeatherLoadError('')
    getWeatherSnapshot({ ...user, weatherLocation: location })
      .then((snapshot) => { if (active) setWeatherSnapshot(snapshot) })
      .catch((error) => { if (active) { setWeatherSnapshot(null); setWeatherLoadError(error.response?.data?.detail || error.message || 'Local weather is unavailable right now.') } })
    return () => { active = false }
  }, [user?.weatherLocation, user?.village, user?.district, user?.state])

  const selectedCrop = cropOptions.find((item) => item.id === cropId)
  const suggestedWindow = useMemo(() => nextPlantingWindow(cropGuide), [cropGuide])
  const plannedDate = startDate || suggestedWindow?.start || localIsoDate(new Date())
  const cycleInfo = useMemo(() => cropPlanDuration(cropGuide), [cropGuide])
  const selectedDateFit = cycleInfo.isPlantingAnchor ? selectedDateMatchesWindow(cropGuide, plannedDate) : null
  const areaAcres = farmAreaAcres(user)
  const npkTotals = scaledNpkGuide(cropGuide?.fertilizer?.npk, areaAcres)
  const timeline = useMemo(() => {
    if (!cropGuide || !plannedDate) return []
    const items = [
      { date: addDays(plannedDate, -10), title: cycleInfo.isPlantingAnchor ? 'Prepare the field' : `Prepare for ${cycleInfo.anchor}`, detail: cycleInfo.isPlantingAnchor ? `Check drainage, field access, and required inputs before ${cropGuide.name} planting. Use the guide’s soil notes and your farm conditions.` : `Confirm ${cycleInfo.anchor} stage, orchard/field condition, moisture, and required inputs before this crop-cycle window.` , icon: Tractor },
      { date: plannedDate, title: cycleInfo.isPlantingAnchor ? 'Sowing / planting' : `${cycleInfo.anchor} stage begins`, detail: cycleInfo.isPlantingAnchor ? (cropGuide.sowing?.time ? `Crop guide: ${cropGuide.sowing.time}${cropGuide.sowing.method ? ` Method: ${cropGuide.sowing.method}.` : ''}` : 'Follow the local crop calendar and use healthy planting material.') : `The guide measures crop duration from ${cycleInfo.anchor}. Change the selected start date to the observed stage start to align this cycle.`, icon: Sprout },
      { date: addDays(plannedDate, 7), title: cycleInfo.isPlantingAnchor ? 'Check establishment' : 'Check crop-cycle progress', detail: cycleInfo.isPlantingAnchor ? 'Inspect emergence or transplant survival, replace gaps where needed, and check soil moisture and drainage.' : `Inspect the crop’s ${cycleInfo.anchor} progress, moisture, and early signs of pest or disease.`, icon: CheckCircle2 },
    ]
    const criticalStages = cropGuide.water?.critical_stages || []
    criticalStages.forEach((stage, index) => {
      const offset = stageOffset(stage)
      if (offset !== null) items.push({ date: addDays(plannedDate, offset), title: `Crop stage: ${stage.replace(/\s*\([^)]*\)/g, '').trim()}`, detail: 'Check the crop at this guide-listed critical stage and adjust irrigation or field care to observed conditions.', icon: Droplets, order: index })
    })
    const duration = durationInfo(cropGuide)
    if (duration && !/nursery|transplant/i.test(cropGuide.sowing?.time || '')) {
      const atMin = duration.unit === 'days' ? addDays(plannedDate, duration.min) : addMonths(plannedDate, duration.min)
      const atMax = duration.unit === 'days' ? addDays(plannedDate, duration.max) : addMonths(plannedDate, duration.max)
      items.push({ date: atMin, endDate: atMax, title: 'Estimated harvest window', detail: `The crop guide lists ${cropGuide.duration}. Inspect crop maturity indicators before harvesting; dates are estimates.`, icon: Wheat })
    }
    return items.sort((a, b) => a.date.localeCompare(b.date)).map((item) => ({
      ...item,
      label: item.endDate ? `${fullDate(item.date)} – ${fullDate(item.endDate)}` : fullDate(item.date),
    }))
  }, [cropGuide, plannedDate, cycleInfo])
  const dailyPlan = useMemo(() => buildDailyPlan(cropGuide, plannedDate), [cropGuide, plannedDate])
  const planWeeks = useMemo(() => groupDailyPlan(dailyPlan, cycleInfo.anchor), [dailyPlan, cycleInfo])
  const visibleWeekIndex = Math.min(activePlanWeek, Math.max(0, planWeeks.length - 1))
  const visibleWeek = planWeeks[visibleWeekIndex]
  const officialCropCalculatorCrops = ['rice', 'cotton', 'pigeon_pea', 'groundnut', 'tomato', 'soybean', 'chickpea', 'green_chilli', 'okra', 'cabbage', 'cauliflower', 'brinjal']
  const hasICARCropCalculator = officialCropCalculatorCrops.includes(cropGuide?.id)
  const isMaharashtra = /maharashtra/i.test(`${user?.state || ''} ${farmLocation(user)}`)

  useEffect(() => { setActivePlanWeek(0) }, [cropId, plannedDate])

  const farmFacts = [
    { icon: MapPin, label: 'Farm location', value: farmLocation(user) },
    { icon: Tractor, label: 'Farm area', value: user?.farmArea || user?.cropRecommendationInputs?.farm_area || 'Not saved in profile' },
    { icon: Droplets, label: 'Farm water', value: user?.waterAvailability || user?.water || user?.cropRecommendationInputs?.water_availability || 'Not saved in profile' },
    { icon: Sprout, label: 'Farm soil', value: user?.soilType || user?.cropRecommendationInputs?.soil_type || 'Not saved in profile' },
  ]
  const currentSnapshot = JSON.stringify({ cropId, startDate: plannedDate, customStart, cropName: cropGuide?.name || selectedCrop?.name || '' })
  const hasUnsavedChanges = currentSnapshot !== savedSnapshot
  const nextMilestone = timeline.find((item) => item.date >= localIsoDate(new Date())) || timeline.at(-1)

  const handleCropChange = (event) => {
    setCropId(event.target.value)
    setCropGuide(null)
    setCustomStart(false)
    setStartDate('')
  }

  const handleModeChange = (isCustom) => {
    setCustomStart(isCustom)
    if (!isCustom) setStartDate(suggestedWindow?.start || localIsoDate(new Date()))
    else if (!startDate) setStartDate(suggestedWindow?.start || localIsoDate(new Date()))
  }

  const handleSave = async () => {
    if (!cropGuide || !plannedDate) return
    setSaving(true)
    const plan = {
      cropId: cropGuide.id,
      cropName: cropGuide.name,
      startDate: plannedDate,
      customStart,
      recommendedWindow: suggestedWindow ? { start: suggestedWindow.start, end: suggestedWindow.end, label: suggestedWindow.source } : null,
      location: farmLocation(user),
      savedAt: new Date().toISOString(),
    }
    try {
      const updatedProfile = await updateProfile({ seasonalPlan: plan })
      updateUserProfile(updatedProfile)
      setSavedSnapshot(currentSnapshot)
      showToast(`${cropGuide.name} season plan saved to your profile.`, 'success')
    } catch (error) {
      showToast(error.message || 'Could not save the seasonal plan. Try again.', 'error')
    } finally {
      setSaving(false)
    }
  }

  const groupedCrops = ['field_crop', 'vegetable', 'fruit'].map((category) => ({
    category,
    label: category === 'field_crop' ? 'Field crops & grains' : category === 'vegetable' ? 'Vegetables' : 'Fruits',
    items: cropOptions.filter((crop) => crop.category === category),
  }))

  return (
    <div className="space-y-5 pb-8">
      <SectionHeader
        eyebrow="Seasonal planner"
        title="Build a clear crop-season plan"
        description="Set the crop and start date once, then use the dated milestones and weekly field plan through harvest."
      />

      {loadError && (
        <GlassCard className="flex items-start gap-3 border-l-4 border-l-lime p-4">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-lime" />
          <div className="min-w-0 flex-1"><p className="text-sm font-semibold text-ink">Planner data needs attention</p><p className="mt-1 text-xs text-ink-soft">{loadError}</p></div>
          <button type="button" onClick={() => window.location.reload()} className="inline-flex items-center gap-1 rounded-lg border border-[var(--app-border)] px-3 py-2 text-xs font-semibold text-agri hover:bg-emerald/5"><RefreshCw className="h-3.5 w-3.5" /> Retry</button>
        </GlassCard>
      )}

      <GlassCard className="overflow-hidden p-0">
        <div className="border-b border-emerald/10 bg-gradient-to-r from-primary-dark via-primary to-primary-bright p-5 text-white sm:p-6">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div className="flex gap-3">
              <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-white/15 text-white"><CalendarCheck className="h-5 w-5" /></span>
              <div>
                <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-white/70">Active season plan</p>
                <h2 className="mt-1 font-display text-xl font-bold text-white">{cropGuide?.name || selectedCrop?.name || 'Select a crop to begin'}</h2>
                <p className="mt-1 text-sm text-white/75">{selectedCrop ? `${categoryLabel(selectedCrop.category)} · ${cropGuide?.season || selectedCrop.season || 'Season not listed'}` : 'Use the crop library to load planning guidance.'}</p>
              </div>
            </div>
            <div className="flex items-center gap-2 rounded-xl border border-white/15 bg-white/10 px-3 py-2 text-xs text-white/85"><MapPin className="h-4 w-4 text-accent" /><span className="max-w-[260px] truncate">{farmLocation(user)}</span></div>
          </div>
        </div>

        <div className="grid gap-5 p-5 sm:p-6 lg:grid-cols-[minmax(0,0.95fr)_minmax(0,1.05fr)]">
          <div className="space-y-4">
            <div className="rounded-2xl border border-border bg-surface p-4">
              <div className="mb-3 flex items-center justify-between"><label htmlFor="planner-crop" className="text-xs font-bold text-ink">1. Crop selection</label><span className="text-[10px] font-semibold uppercase tracking-wide text-muted">Required</span></div>
              <select id="planner-crop" value={cropId} onChange={handleCropChange} disabled={loadingCrops || !cropOptions.length} className="w-full rounded-xl border border-[var(--app-border)] bg-white px-3.5 py-3 text-sm text-ink focus:border-emerald focus:outline-none disabled:opacity-60">
                <option value="">{loadingCrops ? 'Loading crop library…' : 'Choose a crop'}</option>
                {groupedCrops.map((group) => group.items.length > 0 && <optgroup key={group.category} label={group.label}>{group.items.map((crop) => <option key={crop.id} value={crop.id}>{crop.name}</option>)}</optgroup>)}
              </select>
              {selectedCrop?.local_names && <p className="mt-1.5 text-[11px] text-ink-soft">Also known as: {selectedCrop.local_names}</p>}
            </div>

            <div className="rounded-2xl border border-emerald/15 bg-[var(--app-bg)] p-4">
              <div className="flex items-start gap-3">
                <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-white text-agri"><Sprout className="h-4 w-4" /></span>
                <div className="min-w-0">
                  <p className="text-[10px] font-bold uppercase tracking-wide text-agri">Crop guide planting window</p>
                  <p className="mt-1 text-sm font-semibold leading-relaxed text-ink">{cropGuide?.sowing?.time || (loadingGuide ? 'Loading the crop calendar…' : 'The guide does not list a specific planting window for this crop.')}</p>
                  {suggestedWindow && <p className="mt-2 text-xs text-ink-soft">Next start suggestion: <strong className="text-agri">{fullDate(suggestedWindow.start)}{suggestedWindow.end !== suggestedWindow.start ? ` – ${fullDate(suggestedWindow.end)}` : ''}</strong></p>}
                </div>
              </div>
            </div>

            <div className="rounded-2xl border border-border bg-surface p-4">
              <div className="mb-3 flex items-center justify-between"><p className="text-xs font-bold text-ink">2. Plan start date</p><span className="text-[10px] text-muted">Day 0 anchors every task</span></div>
              <div className="grid gap-2 sm:grid-cols-2">
                <button type="button" onClick={() => handleModeChange(false)} className={`rounded-xl border p-3 text-left transition ${!customStart ? 'border-emerald bg-emerald/5 ring-1 ring-emerald/20' : 'border-[var(--app-border)] bg-white hover:border-emerald/40'}`}>
                  <span className="flex items-center gap-2 text-xs font-bold text-ink"><CheckCircle2 className={`h-4 w-4 ${!customStart ? 'text-agri' : 'text-ink-soft/50'}`} />Use suggested timing</span>
                  <span className="mt-1 block pl-6 text-[11px] leading-relaxed text-ink-soft">Use the next planting window from this crop guide.</span>
                </button>
                <button type="button" onClick={() => handleModeChange(true)} className={`rounded-xl border p-3 text-left transition ${customStart ? 'border-emerald bg-emerald/5 ring-1 ring-emerald/20' : 'border-[var(--app-border)] bg-white hover:border-emerald/40'}`}>
                  <span className="flex items-center gap-2 text-xs font-bold text-ink"><CalendarDays className={`h-4 w-4 ${customStart ? 'text-agri' : 'text-ink-soft/50'}`} />I’ll choose my date</span>
                  <span className="mt-1 block pl-6 text-[11px] leading-relaxed text-ink-soft">Set your own start date and see if it matches the guide.</span>
                </button>
              </div>
              {customStart && (
                <div className="mt-3">
                  <label htmlFor="planner-start-date" className="mb-1.5 block text-xs font-semibold text-ink-soft">Your planned start date</label>
                  <input id="planner-start-date" type="date" value={plannedDate} onChange={(event) => setStartDate(event.target.value)} className="w-full rounded-xl border border-[var(--app-border)] bg-white px-3.5 py-3 text-sm focus:border-emerald focus:outline-none" />
                </div>
              )}
              {selectedDateFit === false && customStart && (
                <div className="mt-3 flex gap-2 rounded-xl border border-lime/25 bg-lime/10 p-3 text-xs leading-relaxed text-ink">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-lime" />
                  <p>This date falls outside the planting window listed in the crop guide. Check local rainfall, irrigation, variety, and advice from your KVK before deciding.</p>
                </div>
              )}
              {selectedDateFit === null && customStart && (
                <p className="mt-2 flex items-start gap-1.5 text-[11px] leading-relaxed text-ink-soft"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />No date window is listed for this crop, so the date can’t be checked against the guide.</p>
              )}
            </div>

            <button type="button" onClick={handleSave} disabled={!cropGuide || !plannedDate || saving || loadingGuide} className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-3 text-sm font-bold text-white shadow-glow transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-60">
              {saving ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}{saving ? 'Saving your plan…' : hasUnsavedChanges ? 'Save seasonal plan' : 'Plan saved'}
            </button>
            <p className="text-center text-[10px] leading-relaxed text-ink-soft">The calendar is saved with your farmer profile so it remains available after you reload.</p>
          </div>

          <div className="space-y-4">
            <GlassCard className="border-emerald/15 bg-[var(--app-bg)] p-4 sm:p-5">
              <div className="grid gap-4 sm:grid-cols-2">
                <div><p className="text-[10px] font-bold uppercase tracking-wide text-ink-soft">Crop-plan day 0</p><p className="mt-1 font-display text-2xl font-bold text-ink">{fullDate(plannedDate)}</p><p className="mt-1 text-xs text-ink-soft">{customStart ? 'Your chosen date' : suggestedWindow ? 'Suggested from the crop’s listed planting window' : 'Date selected by you'}</p></div>
                <div className="rounded-xl border border-border bg-white p-3"><p className="text-[10px] font-bold uppercase tracking-wide text-muted">Next milestone</p><p className="mt-1 text-sm font-bold text-ink">{nextMilestone?.title || 'Plan is preparing'}</p><p className="mt-1 text-[11px] text-ink-soft">{nextMilestone?.label || '—'}</p></div>
              </div>
              {cropGuide?.duration && <p className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-white px-3 py-1.5 text-[11px] font-semibold text-agri"><Clock3 className="h-3.5 w-3.5" />Crop guide duration: {cropGuide.duration}</p>}
              {cropGuide && !cycleInfo.isPlantingAnchor && <p className="mt-3 rounded-xl border border-lime/25 bg-lime/10 p-3 text-[11px] leading-relaxed text-ink">This guide counts {cycleInfo.label} from {cycleInfo.anchor}. Set day 0 to when that stage begins; the planting window above is for crop establishment.</p>}
              {cropGuide && cycleInfo.perennial && !/\d+\s*(?:–|—|-|to)\s*\d+\s*(?:days?|months?)/i.test(cycleInfo.label) && <p className="mt-2 text-[10px] leading-relaxed text-ink-soft">Perennial crop: this view covers the first year of field care. The plant continues beyond this plan and may not produce a commercial harvest in year one.</p>}
            </GlassCard>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {farmFacts.map((fact) => <InfoTile key={fact.label} {...fact} />)}
            </div>
          </div>
        </div>
      </GlassCard>

      {cropGuide && (
        <>
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1.25fr)_minmax(300px,0.75fr)]">
          <GlassCard className="p-5 sm:p-6">
            <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
              <div><p className="text-[10px] font-bold uppercase tracking-wide text-agri">Your season at a glance</p><h2 className="mt-1 font-display text-lg font-bold text-ink">Key crop milestones</h2></div>
              <p className="text-xs text-ink-soft">Dates move when you change your start date.</p>
            </div>
            {timeline.length ? <div>{timeline.map((item, index) => <TimelineItem key={`${item.title}-${item.date}`} icon={item.icon} title={item.title} date={item.label} detail={item.detail} isLast={index === timeline.length - 1} />)}</div> : <p className="text-sm text-ink-soft">The crop timeline is being prepared.</p>}
          </GlassCard>

          <div className="space-y-5">
            <GlassCard className="p-5">
              <div className="flex items-center gap-2"><Wheat className="h-4 w-4 text-agri" /><h2 className="font-display text-sm font-bold text-ink">Crop requirements</h2></div>
              <div className="mt-3 space-y-3 text-xs leading-relaxed">
                <div><p className="font-bold text-ink-soft">Seed rate</p><p className="mt-0.5 text-ink">{cropGuide.sowing?.seed_rate || 'Not listed in the crop guide'}</p></div>
                <div><p className="font-bold text-ink-soft">Spacing, depth & planting method</p><p className="mt-0.5 text-ink">{[cropGuide.sowing?.spacing, cropGuide.sowing?.depth, cropGuide.sowing?.method].filter(Boolean).join(' · ') || 'Not listed in the crop guide'}</p></div>
                <div><p className="font-bold text-ink-soft">Soil fit</p><p className="mt-0.5 text-ink">{cropGuide.soil?.type || 'Not listed in the crop guide'}{cropGuide.soil?.ph ? ` · pH ${cropGuide.soil.ph}` : ''}</p></div>
                {cropGuide.soil?.preparation && <div><p className="font-bold text-ink-soft">Field preparation</p><p className="mt-0.5 text-ink">{cropGuide.soil.preparation}</p></div>}
                {(cropGuide.varieties?.length > 0) && <div><p className="font-bold text-ink-soft">Varieties in the crop guide</p><ul className="mt-0.5 space-y-1 text-ink">{cropGuide.varieties.slice(0, 4).map((variety) => <li key={variety.name}><strong>{variety.name}</strong>{variety.features ? ` · ${variety.features}` : ''}</li>)}</ul><p className="mt-1 text-[10px] text-ink-soft">Confirm variety approval and local adaptation with your state agriculture department or KVK.</p></div>}
                {(cropGuide.climate?.temperature || cropGuide.climate?.rainfall || cropGuide.climate?.notes || user?.selectedCropRequirements?.weatherCompatibility) && <div><p className="font-bold text-ink-soft">Climate fit</p><p className="mt-0.5 text-ink">{[cropGuide.climate?.temperature, cropGuide.climate?.rainfall, cropGuide.climate?.notes, user?.selectedCropRequirements?.weatherCompatibility].filter(Boolean).join(' · ')}</p></div>}
                <div><p className="font-bold text-ink-soft">Water requirement</p><p className="mt-0.5 text-ink">{cropGuide.water?.requirement || cropGuide.water_need || 'Not listed in the crop guide'}</p></div>
                {cropGuide.fertilizer?.npk && <div><p className="font-bold text-ink-soft">Fertilizer reference</p><p className="mt-0.5 text-ink">{cropGuide.fertilizer.npk}</p>{npkTotals && <div className="mt-2 rounded-xl bg-[var(--app-bg)] p-3"><p className="font-semibold text-ink">Guide nutrients for your saved area ({areaAcres.toLocaleString(undefined, { maximumFractionDigits: 2 })} acres)</p><p className="mt-1 text-ink-soft">Nitrogen (N): {npkTotals[0]} kg · Phosphate (P₂O₅): {npkTotals[1]} kg · Potash (K₂O): {npkTotals[2]} kg</p><p className="mt-1 text-[10px] text-ink-soft">Scaled from the crop guide’s per-acre N–P₂O₅–K₂O rate. This is nutrient content, not fertilizer bag weight; use a soil test and local agricultural university recommendations to set products and split doses.</p></div>}</div>}
                {cropGuide.fertilizer?.basal && <div><p className="font-bold text-ink-soft">At planting</p><p className="mt-0.5 text-ink">{cropGuide.fertilizer.basal}</p></div>}
                {cropGuide.fertilizer?.top_dressing && <div><p className="font-bold text-ink-soft">Nutrition timing</p><p className="mt-0.5 text-ink">{cropGuide.fertilizer.top_dressing}</p></div>}
                {cropGuide.fertilizer?.organic && <div><p className="font-bold text-ink-soft">Organic matter</p><p className="mt-0.5 text-ink">{cropGuide.fertilizer.organic}</p></div>}
                {cropGuide.fertilizer?.micronutrients && <div><p className="font-bold text-ink-soft">Micronutrients</p><p className="mt-0.5 text-ink">{cropGuide.fertilizer.micronutrients}</p></div>}
                {cropGuide.harvesting?.expected_yield && <div><p className="font-bold text-ink-soft">Guide yield range</p><p className="mt-0.5 text-ink">{cropGuide.harvesting.expected_yield} (guide reference, not a guarantee)</p></div>}
                {cropGuide.harvesting?.indicators && <div><p className="font-bold text-ink-soft">Maturity indicators</p><p className="mt-0.5 text-ink">{cropGuide.harvesting.indicators}</p></div>}
                {cropGuide.harvesting?.method && <div><p className="font-bold text-ink-soft">Harvest method</p><p className="mt-0.5 text-ink">{cropGuide.harvesting.method}</p></div>}
                {cropGuide.storage && <div><p className="font-bold text-ink-soft">After-harvest handling</p><p className="mt-0.5 text-ink">{[cropGuide.storage.curing_drying, cropGuide.storage.conditions].filter(Boolean).join(' ') || 'Not listed in the crop guide'}</p></div>}
                {cropGuide.market_tips && <div><p className="font-bold text-ink-soft">Market / quality notes</p><p className="mt-0.5 text-ink">{cropGuide.market_tips}</p></div>}
              </div>
            </GlassCard>

            <GlassCard className="p-5">
              <div className="flex items-center gap-2"><Sprout className="h-4 w-4 text-agri" /><h2 className="font-display text-sm font-bold text-ink">Saved soil readings</h2></div>
              <p className="mt-1 text-[11px] leading-relaxed text-ink-soft">From your latest AI Crop Recommendation details. Use a current soil test when deciding input quantities.</p>
              <div className="mt-3 grid grid-cols-2 gap-2">
                {[
                  ['Soil pH', user?.cropRecommendationInputs?.soil_ph],
                  ['Nitrogen (N)', user?.cropRecommendationInputs?.nitrogen],
                  ['Phosphorus (P)', user?.cropRecommendationInputs?.phosphorus],
                  ['Potassium (K)', user?.cropRecommendationInputs?.potassium],
                ].map(([label, value]) => <div key={label} className="rounded-xl bg-[var(--app-bg)] p-3"><p className="text-[10px] font-bold uppercase tracking-wide text-ink-soft">{label}</p><p className="mt-1 text-xs font-semibold text-ink">{value || 'Not provided'}</p></div>)}
              </div>
            </GlassCard>

            <GlassCard className="p-5">
              <div className="flex items-center gap-2"><Droplets className="h-4 w-4 text-agri" /><h2 className="font-display text-sm font-bold text-ink">Critical stages to watch</h2></div>
              {cropGuide.water?.critical_stages?.length ? (
                <ul className="mt-3 space-y-2">{cropGuide.water.critical_stages.map((stage) => <li key={stage} className="flex gap-2 text-xs leading-relaxed text-ink"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald" />{stage}</li>)}</ul>
              ) : <p className="mt-2 text-xs text-ink-soft">No crop-specific critical stage list is available.</p>}
              {cropGuide.water?.method && <p className="mt-3 rounded-xl bg-[var(--app-bg)] p-3 text-xs leading-relaxed text-ink-soft"><strong className="text-ink">Suggested method:</strong> {cropGuide.water.method} Irrigate according to measured field moisture and local rainfall; the guide does not provide a daily fixed water quantity.</p>}
            </GlassCard>

            <GlassCard className="p-5">
              <div className="flex items-center gap-2"><AlertTriangle className="h-4 w-4 text-agri" /><h2 className="font-display text-sm font-bold text-ink">Pest, disease & spray guidance</h2></div>
              <p className="mt-2 text-[11px] leading-relaxed text-ink-soft">Use the crop-listed symptoms to scout and identify a problem first. This plan does not schedule preventive sprays or repeat unverified legacy doses. Check an official crop-specific advisory for a treatment; chemical choice and dose must be approved for this crop, pest, and stage on the product label.</p>
              {cropGuide.pest_disease?.general_care && <p className="mt-3 rounded-xl bg-[var(--app-bg)] p-3 text-xs leading-relaxed text-ink"><strong>Crop guide scouting note:</strong> {cropGuide.pest_disease.general_care}</p>}
              <div className="mt-3 space-y-3">
                {[...(cropGuide.pest_disease?.pests || []).map((item) => ({ ...item, kind: 'Pest' })), ...(cropGuide.pest_disease?.diseases || []).map((item) => ({ ...item, kind: 'Disease' }))].map((issue) => <div key={`${issue.kind}-${issue.name}`} className="rounded-xl border border-[var(--app-border)] bg-white p-3"><p className="text-xs font-bold text-ink">{issue.kind}: {issue.name}</p><p className="mt-1 text-xs leading-relaxed text-ink-soft">Symptoms to check: {issue.symptoms || 'No symptoms listed in this crop guide.'}</p></div>)}
                {!cropGuide.pest_disease?.pests?.length && !cropGuide.pest_disease?.diseases?.length && <p className="text-xs text-ink-soft">No crop-specific pest or disease entries are available in the current guide.</p>}
              </div>
              <div className="mt-3 rounded-xl border border-lime/25 bg-lime/10 p-3 text-[11px] leading-relaxed text-ink"><strong>Before any spray:</strong> confirm the diagnosis with your KVK or crop specialist, verify the crop and pest appear on the current label, and follow label dose, protective equipment, weather restrictions, and pre-harvest interval. Never use a pesticide just because it is listed for a different crop.</div>
              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-[11px] font-semibold">
                <a href="https://icar.gov.in/hi/node/10817" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-agri underline">ICAR-NRIIPM crop pesticide calculators <ExternalLink className="h-3 w-3" /></a>
                <a href="https://nriipm.res.in/databasenetworking.aspx" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-agri underline">ICAR-NRIIPM / CROPSAP advisory tools <ExternalLink className="h-3 w-3" /></a>
                <a href="https://ppqs.gov.in/divisions/integrated-pest-management" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-agri underline">Government crop-wise IPM packages <ExternalLink className="h-3 w-3" /></a>
                <a href="https://ppqs.gov.in/sites/default/files/list_of_pesticides_which_are_banned_refused_registration_and_restricted_in_use_0.pdf" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-agri underline">Restricted-use list (updated 2024) <ExternalLink className="h-3 w-3" /></a>
                {isMaharashtra && ['mango', 'pomegranate', 'banana', 'citrus_orange', 'tomato', 'okra'].includes(cropGuide.id) && <a href="https://nriipm.res.in/Horticulture/Default.aspx" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-agri underline">Maharashtra HORTSAP advisories <ExternalLink className="h-3 w-3" /></a>}
              </div>
              <p className="mt-2 text-[10px] leading-relaxed text-ink-soft">{hasICARCropCalculator ? `The ICAR/NRIIPM calculator resources include ${cropGuide.name}; verify the pest, crop, formulation, and current product label before treatment.` : `A crop calculator may not cover ${cropGuide.name}. Use a current crop-wise IPM or state/university advisory and verify the product label before treatment.`}</p>
            </GlassCard>
          </div>
        </div>
        <GlassCard className="p-5 sm:p-6">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
            <div><p className="text-[10px] font-bold uppercase tracking-wide text-agri">Weekly work plan</p><h2 className="mt-1 font-display text-lg font-bold text-ink">Field actions for {cropGuide.name}</h2><p className="mt-1 text-xs leading-relaxed text-ink-soft">{cycleInfo.days} days from {cycleInfo.anchor}, plus 7 preparation days. Select one week at a time to keep the plan practical in the field.</p></div>
            <div className="flex items-center gap-2">
              <button type="button" aria-label="Previous plan week" disabled={!visibleWeekIndex} onClick={() => setActivePlanWeek((index) => Math.max(0, index - 1))} className="flex h-9 w-9 items-center justify-center rounded-lg border border-[var(--app-border)] bg-white text-agri disabled:opacity-40"><ChevronLeft className="h-4 w-4" /></button>
              <label className="sr-only" htmlFor="planner-week">Choose plan week</label>
              <select id="planner-week" value={visibleWeekIndex} onChange={(event) => setActivePlanWeek(Number(event.target.value))} className="min-w-44 rounded-lg border border-[var(--app-border)] bg-white px-3 py-2 text-xs font-semibold text-ink focus:border-emerald focus:outline-none">
                {planWeeks.map((week, index) => <option key={week.title} value={index}>{week.title} · {week.range}</option>)}
              </select>
              <button type="button" aria-label="Next plan week" disabled={visibleWeekIndex >= planWeeks.length - 1} onClick={() => setActivePlanWeek((index) => Math.min(planWeeks.length - 1, index + 1))} className="flex h-9 w-9 items-center justify-center rounded-lg border border-[var(--app-border)] bg-white text-agri disabled:opacity-40"><ChevronRight className="h-4 w-4" /></button>
            </div>
          </div>
          {weatherSnapshot?.current && <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 rounded-xl border border-sky/20 bg-sky/5 px-3 py-2 text-xs text-ink"><span className="inline-flex items-center gap-1.5 font-bold text-agri"><CloudSun className="h-4 w-4" />Local weather · {weatherSnapshot.location}</span><span>{weatherSnapshot.current.temperature ?? '—'}°C · {weatherSnapshot.current.condition}</span><span>Humidity {weatherSnapshot.current.humidity ?? '—'}%</span><span>Rain chance {weatherSnapshot.current.rainChance ?? '—'}%</span><span className="text-[10px] text-ink-soft">Source: {weatherSnapshot.source || 'weather service'}</span></div>}
          {weatherLoadError && <p className="mt-3 rounded-lg bg-[var(--app-bg)] px-3 py-2 text-[11px] text-ink-soft">Local forecast unavailable: {weatherLoadError} The crop calendar remains available without it.</p>}
          {visibleWeek ? <div className="mt-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[var(--app-bg)] px-3 py-2 text-xs"><strong className="text-ink">{visibleWeek.title} · {visibleWeek.range}</strong><span className="text-ink-soft">{fullDate(visibleWeek.days[0].date)}{visibleWeek.days.length > 1 ? ` – ${fullDate(visibleWeek.days.at(-1).date)}` : ''}</span></div>
            {visibleWeek.days.map((day) => {
              const forecast = weatherSnapshot?.forecast?.find((item) => item.day === day.date)
              return <article key={day.day} className="grid gap-3 rounded-xl border border-[var(--app-border)] bg-white p-3 sm:grid-cols-[145px_minmax(0,1fr)] sm:p-4">
                <div className="sm:border-r sm:border-[var(--app-border)] sm:pr-3"><p className="text-xs font-bold text-agri">{day.dayTitle}</p><p className="mt-1 text-[11px] text-ink-soft">{fullDate(day.date)}</p><span className="mt-2 inline-flex rounded-full bg-emerald/10 px-2 py-1 text-[10px] font-semibold text-agri">{day.phase}</span></div>
                <div className="space-y-2 text-xs leading-relaxed"><p className="text-ink"><strong>Today:</strong> {day.routine}</p><p className="text-ink-soft"><strong className="text-ink">Scout:</strong> {day.scout}</p>{forecast && <p className="rounded-lg border border-sky/15 bg-sky/5 px-3 py-2 text-ink"><strong>Weather for this date:</strong> {forecast.condition}; {forecast.temp ?? '—'}° / {forecast.low ?? '—'}°C; rain chance {forecast.rain ?? '—'}%; rainfall {forecast.rainfallMm ?? '—'} mm. Check soil moisture before irrigation and obey any product-label rain-free interval.</p>}{day.scheduled.map((item, index) => <div key={`${item.title}-${index}`} className="rounded-lg bg-[var(--app-bg)] px-3 py-2"><p className="font-bold text-ink">{item.title}</p><p className="mt-0.5 text-ink-soft">{item.detail}</p></div>)}</div>
              </article>
            })}
          </div> : <p className="mt-4 text-sm text-ink-soft">Select a crop to build its daily plan.</p>}
          <p className="mt-4 text-[10px] leading-relaxed text-ink-soft">Day numbers are estimates anchored to the selected start date. The live forecast is shown only for dates in its 7-day range; later dates are not forecast. Rain, variety, soil test, irrigation method, and local recommendations can change the work. On a given day, skip irrigation or treatment when crop and field conditions do not call for it.</p>
        </GlassCard>
        </>
      )}

      <div className="flex items-start gap-2 rounded-xl border border-[var(--app-border)] bg-white/70 px-4 py-3 text-[11px] leading-relaxed text-ink-soft">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-agri" />
        <p>
          Crop timings and requirements are general references from the AgroTech crop guide; local sowing, irrigation, fertilizer, and harvest dates vary with district, variety, soil test, and weather. The seven-day forecast is live; longer-range daily weather is not available. Follow local advisories and current product labels. Estimated dates do not guarantee yield or harvest.
          {' '}Sources: <a className="font-semibold text-agri underline decoration-emerald/30 underline-offset-2" href="https://nriipm.res.in/databasenetworking.aspx" target="_blank" rel="noreferrer">ICAR-NRIIPM CROPSAP / HORTSAP</a> · <a className="font-semibold text-agri underline decoration-emerald/30 underline-offset-2" href="https://mpkv.ac.in/Extension/ExtensionPublication" target="_blank" rel="noreferrer">MPKV seasonal crop publications</a> · <a className="font-semibold text-agri underline decoration-emerald/30 underline-offset-2" href="https://ppqs.gov.in/divisions/integrated-pest-management" target="_blank" rel="noreferrer">Government IPM packages</a> · <a className="font-semibold text-agri underline decoration-emerald/30 underline-offset-2" href="https://icar.gov.in/en/integrated-pest-management-sustainable-approach-responsible-pest-management" target="_blank" rel="noreferrer">ICAR IPM guidance</a> · <a className="font-semibold text-agri underline decoration-emerald/30 underline-offset-2" href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo forecast</a>.
        </p>
      </div>
    </div>
  )
}

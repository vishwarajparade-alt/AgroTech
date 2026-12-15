import { useEffect, useMemo, useRef, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { AlertTriangle, Apple, BookOpen, Carrot, Check, LoaderCircle, Search, ShieldAlert, Sprout, Wheat } from 'lucide-react'
import GlassCard from '../shared/GlassCard.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useToast } from '../shared/Toast.jsx'
import { getCropDetail, getCropNames } from '../../services/knowledgeService.js'
import { updateProfile } from '../../services/farmerService.js'
import { API_BASE_URL } from '../../services/api.js'

/** Resolve a crop/disease image path — local /static paths get prefixed with the backend base URL and cache-busting */
function resolveImg(src) {
  if (!src) return null
  if (src.startsWith('/static/')) {
    const sep = src.includes('?') ? '&' : '?'
    return `${API_BASE_URL}${src}${sep}v=20261012`
  }
  return src
}


const PRODUCE_GROUPS = [
  { id: 'vegetable', label: 'Vegetables', icon: Carrot },
  { id: 'fruit', label: 'Fruits', icon: Apple },
]

function GuideBlock({ title, children }) {
  if (!children) return null
  return (
    <section className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-4">
      <h4 className="text-xs font-bold uppercase tracking-wide text-agri">{title}</h4>
      <div className="mt-2 text-sm leading-relaxed text-ink">{children}</div>
    </section>
  )
}

function ValueList({ items, titleKey = 'name', detailKey = 'features' }) {
  if (!Array.isArray(items) || !items.length) return null
  return (
    <ul className="space-y-3">
      {items.map((item, index) => (
        <li key={`${item?.[titleKey] || item}-${index}`}>
          {typeof item === 'string' ? (
            <p>{item}</p>
          ) : (
            <div>
              <span className="font-semibold">{item?.[titleKey]}</span>
              {item?.[detailKey] && <span>: {item[detailKey]}</span>}
              {item?.control && (
                <span className="block mt-1 text-sm"><strong className="text-agri">Management:</strong> {item.control}</span>
              )}
            </div>
          )}
        </li>
      ))}
    </ul>
  )
}

function CropGuide({ crop, isSaved, onSave, saving }) {
  const soil = crop.soil || {}
  const climate = crop.climate || {}
  const sowing = crop.sowing || {}
  const water = crop.water || {}
  const fertilizer = crop.fertilizer || {}
  const harvesting = crop.harvesting || {}
  const pestDisease = crop.pest_disease || {}
  const pestItems = pestDisease.pests || []
  const diseaseItems = pestDisease.diseases || []

  return (
    <article className="scroll-mt-24" aria-live="polite">
      <GlassCard className="p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--app-border)] pb-4">
          <div className="flex items-start gap-3">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-[var(--app-tint)] text-2xl" aria-hidden="true">{crop.icon || '🌱'}</span>
            <div>
              <p className="text-[10px] font-bold uppercase tracking-wider text-agri">{crop.category_name || crop.category || 'Crop guide'}</p>
              <h3 className="mt-1 font-display text-xl font-bold text-ink">{crop.name}</h3>
              {crop.local_names && <p className="mt-1 text-sm text-ink-soft">Local names: {crop.local_names}</p>}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => onSave(crop)} disabled={isSaved || saving} className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-3 py-2 text-xs font-semibold text-white shadow-glow transition hover:brightness-105 disabled:cursor-default disabled:opacity-70">
              <Check className="h-4 w-4" />{isSaved ? 'Selected for your farm' : saving ? 'Saving…' : 'Use as my farm crop'}
            </button>
            <BookOpen className="h-5 w-5 text-agri" aria-hidden="true" />
          </div>
        </div>

        {crop.image && (
          <div className="mt-4 overflow-hidden rounded-2xl">
            <img src={resolveImg(crop.image)} alt={crop.name} className="h-48 w-full object-cover sm:h-64" onError={(e) => { e.target.style.display = 'none' }} />
          </div>
        )}

        {crop.summary && <p className="py-4 text-sm leading-relaxed text-ink">{crop.summary}</p>}

        {(crop.origin || crop.market_scope) && (
          <div className="mb-4 grid gap-3 sm:grid-cols-2">
            {crop.origin && (
              <div className="rounded-xl border border-emerald/20 bg-emerald/5 p-4 text-sm">
                <strong className="block text-agri mb-1">Origin & Region</strong>
                {crop.origin}
              </div>
            )}
            {crop.market_scope && (
              <div className="rounded-xl border border-emerald/20 bg-emerald/5 p-4 text-sm">
                <strong className="block text-agri mb-1">Market Scope</strong>
                {crop.market_scope}
              </div>
            )}
          </div>
        )}

        <div className="grid gap-3 sm:grid-cols-3">
          {[
            ['Growing season', crop.season],
            ['Crop duration', crop.duration],
            ['Water need', crop.water_need || water.requirement],
          ].filter(([, value]) => value).map(([label, value]) => (
            <div key={label} className="rounded-xl bg-[var(--app-bg)] p-3">
              <p className="text-[10px] font-bold uppercase tracking-wide text-ink-soft">{label}</p>
              <p className="mt-1 text-sm font-semibold text-ink">{value}</p>
            </div>
          ))}
        </div>

        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <GuideBlock title="Soil and pH">
            <p>{soil.type || 'No soil description listed.'}</p>
            {soil.ph && <p className="mt-1"><strong>Suitable pH:</strong> {soil.ph}</p>}
            {soil.drainage && <p className="mt-1"><strong>Drainage:</strong> {soil.drainage}</p>}
            {soil.preparation && <p className="mt-1"><strong>Preparation:</strong> {soil.preparation}</p>}
          </GuideBlock>

          <GuideBlock title="Climate">
            {climate.temperature && <p><strong>Temperature:</strong> {climate.temperature}</p>}
            {climate.rainfall && <p className="mt-1"><strong>Rainfall:</strong> {climate.rainfall}</p>}
            {climate.notes && <p className="mt-1">{climate.notes}</p>}
          </GuideBlock>

          <GuideBlock title="Sowing">
            {sowing.time && <p><strong>Timing:</strong> {sowing.time}</p>}
            {sowing.seed_rate && <p className="mt-1"><strong>Seed rate:</strong> {sowing.seed_rate}</p>}
            {sowing.spacing && <p className="mt-1"><strong>Spacing:</strong> {sowing.spacing}</p>}
            {sowing.depth && <p className="mt-1"><strong>Depth:</strong> {sowing.depth}</p>}
            {sowing.method && <p className="mt-1"><strong>Method:</strong> {sowing.method}</p>}
          </GuideBlock>

          <GuideBlock title="Water and irrigation">
            {water.requirement && <p>{water.requirement}</p>}
            {water.method && <p className="mt-1"><strong>Method:</strong> {water.method}</p>}
            {water.critical_stages?.length > 0 && <><p className="mb-1 mt-2 font-semibold">Critical stages</p><ValueList items={water.critical_stages} /></>}
          </GuideBlock>

          <GuideBlock title="Fertilizer">
            {fertilizer.npk && <p><strong>N-P-K:</strong> {fertilizer.npk}</p>}
            {fertilizer.basal && <p className="mt-1"><strong>At planting:</strong> {fertilizer.basal}</p>}
            {fertilizer.top_dressing && <p className="mt-1"><strong>Top dressing:</strong> {fertilizer.top_dressing}</p>}
            {fertilizer.organic && <p className="mt-1"><strong>Organic inputs:</strong> {fertilizer.organic}</p>}
            {fertilizer.micronutrients && <p className="mt-1"><strong>Micronutrients:</strong> {fertilizer.micronutrients}</p>}
            <p className="mt-3 flex gap-2 rounded-lg bg-amber-50 p-3 text-xs leading-relaxed text-amber-900"><AlertTriangle className="h-4 w-4 shrink-0" />Use a recent soil test and local crop guidance to set nutrient quantities and products.</p>
          </GuideBlock>

          <GuideBlock title="Harvest and storage">
            {harvesting.indicators && <p><strong>Harvest signs:</strong> {harvesting.indicators}</p>}
            {harvesting.method && <p className="mt-1"><strong>Method:</strong> {harvesting.method}</p>}
            {harvesting.expected_yield && <p className="mt-1"><strong>Reference yield:</strong> {harvesting.expected_yield}</p>}
            {crop.storage?.curing_drying && <p className="mt-1"><strong>Drying:</strong> {crop.storage.curing_drying}</p>}
            {crop.storage?.conditions && <p className="mt-1"><strong>Storage:</strong> {crop.storage.conditions}</p>}
            {crop.storage?.shelf_life && <p className="mt-1"><strong>Shelf life:</strong> {crop.storage.shelf_life}</p>}
          </GuideBlock>

          {(pestItems.length > 0 || diseaseItems.length > 0 || pestDisease.general_care) && (
            <GuideBlock title="Pest and disease care">
              {pestItems.length > 0 && <><p className="mb-1 font-semibold">Common pests</p><ValueList items={pestItems} detailKey="symptoms" /></>}
              {diseaseItems.length > 0 && <><p className="mb-1 mt-3 font-semibold">Common diseases</p><ValueList items={diseaseItems} detailKey="symptoms" /></>}
              {pestDisease.general_care && <p className="mt-3">{pestDisease.general_care}</p>}
            </GuideBlock>
          )}

          <GuideBlock title="Safe crop protection">
            <p className="flex gap-2"><ShieldAlert className="h-4 w-4 shrink-0 text-agri" />Confirm the pest or disease before treatment. Use only products registered for this crop and problem, and follow the current label, protective equipment instructions, dose, and pre-harvest interval. Ask your local KVK or agriculture officer if unsure.</p>
          </GuideBlock>

          {crop.varieties?.length > 0 && <GuideBlock title="Listed varieties"><ValueList items={crop.varieties} /></GuideBlock>}
        </div>

        {Array.isArray(crop.growth_stages || crop.stages) && (crop.growth_stages || crop.stages).length > 0 && (
          <GuideBlock title="Growth stages">
            <ValueList items={crop.growth_stages || crop.stages} detailKey="activity" />
          </GuideBlock>
        )}

        {crop.market_tips && <p className="mt-4 rounded-xl border border-[var(--app-accent)]/35 bg-[var(--app-accent)]/10 p-4 text-sm leading-relaxed text-ink"><strong>Market note:</strong> {crop.market_tips}</p>}
        <p className="mt-4 text-[11px] text-ink-soft">Use this as general crop guidance. Confirm local sowing dates, product labels, and fertilizer doses with your agriculture extension officer.</p>
      </GlassCard>
    </article>
  )
}

export default function CropKnowledgeBrowser() {
  const { user, updateUserProfile } = useAuth()
  const { showToast } = useToast()
  const reduceMotion = useReducedMotion()
  const [crops, setCrops] = useState([])
  const [activeProduce, setActiveProduce] = useState('vegetable')
  const [query, setQuery] = useState('')
  const [selectedCrop, setSelectedCrop] = useState(null)
  const [loadingList, setLoadingList] = useState(true)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [savingCrop, setSavingCrop] = useState(false)
  const [error, setError] = useState('')
  const [detailError, setDetailError] = useState('')
  const [savedCropId, setSavedCropId] = useState(user?.currentCropId || user?.cropId || '')
  const guideRef = useRef(null)
  const namesRequestId = useRef(0)
  const detailRequestId = useRef(0)
  const autoOpenedSavedCrop = useRef(false)
  const requestedCrop = useRef(null)
  const farmerCropName = user?.currentCrop || user?.cropName || user?.crop || ''

  const loadNames = async () => {
    const requestId = ++namesRequestId.current
    setLoadingList(true)
    setError('')
    try {
      const items = await getCropNames()
      if (requestId !== namesRequestId.current) return
      setCrops(items)
    } catch {
      if (requestId !== namesRequestId.current) return
      setError('Could not load crop names. Check that the AgroTech API is running, then try again.')
    } finally {
      if (requestId === namesRequestId.current) setLoadingList(false)
    }
  }

  const normalize = (value) => (value || '').normalize('NFKD').toLocaleLowerCase()
  const matchesQuery = (crop) => !query.trim() || normalize(`${crop.name} ${crop.local_names} ${crop.sub_category}`).includes(normalize(query.trim()))
  const fieldCrops = useMemo(() => crops.filter((crop) => crop.category === 'field_crop' && matchesQuery(crop)), [crops, query])
  const produceCrops = useMemo(() => crops.filter((crop) => crop.category === activeProduce && matchesQuery(crop)), [crops, activeProduce, query])
  const searchResults = useMemo(() => crops.filter(matchesQuery), [crops, query])
  const exactMatch = crops.find((crop) => [crop.name, crop.local_names].some((name) => normalize(name) === normalize(query.trim())))

  const selectCrop = async (crop, { scroll = true } = {}) => {
    if (!crop?.id) return
    const requestId = ++detailRequestId.current
    requestedCrop.current = crop
    setSelectedCrop(null)
    setDetailError('')
    setLoadingDetail(true)
    try {
      const detail = await getCropDetail(crop.id)
      if (requestId !== detailRequestId.current) return
      setSelectedCrop(detail)
      if (scroll) requestAnimationFrame(() => guideRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
    } catch {
      if (requestId !== detailRequestId.current) return
      setDetailError(`Crop information for ${crop.name} could not be loaded. Please try again.`)
    } finally {
      if (requestId === detailRequestId.current) setLoadingDetail(false)
    }
  }

  useEffect(() => { loadNames() }, [])

  useEffect(() => {
    if (autoOpenedSavedCrop.current || !crops.length) return
    autoOpenedSavedCrop.current = true
    const savedCropName = farmerCropName.normalize('NFKD').toLocaleLowerCase().trim()
    const savedCrop = crops.find((crop) => crop.id === savedCropId)
      || crops.find((crop) => normalize(crop.name) === savedCropName || normalize(crop.local_names).replaceAll('/', '|').split(/[|,;]/).some((name) => name.trim() === savedCropName))
    if (savedCrop) selectCrop(savedCrop, { scroll: false })
  }, [crops])

  const saveAsFarmCrop = async (crop) => {
    if (!user) {
      showToast('Sign in to save a crop to your farm profile.', 'info')
      return
    }
    setSavingCrop(true)
    try {
      const updatedProfile = await updateProfile({ currentCrop: crop.name, currentCropId: crop.id })
      updateUserProfile(updatedProfile)
      setSavedCropId(crop.id)
      showToast(`${crop.name} saved as your farm crop.`, 'success')
    } catch {
      showToast('Could not save this crop. Please try again.', 'error')
    } finally {
      setSavingCrop(false)
    }
  }

  const renderNames = (items) => (
    <div className="flex flex-wrap gap-2">
      {items.map((crop, index) => (
        <motion.button key={crop.id} type="button" layout onClick={() => selectCrop(crop)} initial={reduceMotion ? false : { opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.17, delay: reduceMotion ? 0 : Math.min(index * 0.004, 0.08) }} whileHover={reduceMotion ? undefined : { y: -2, scale: 1.015 }} whileTap={reduceMotion ? undefined : { scale: 0.97 }} className={`inline-flex min-h-10 items-center gap-2 rounded-full border px-3.5 py-2 text-left text-xs font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald/40 ${selectedCrop?.id === crop.id ? 'border-emerald bg-[var(--app-tint)] text-agri shadow-sm' : 'border-[var(--app-border)] bg-white text-ink hover:border-emerald hover:bg-[var(--app-tint)]'}`} aria-pressed={selectedCrop?.id === crop.id}>
          <span aria-hidden="true">{crop.icon || '🌱'}</span>
          <span>{crop.name}</span>
          {crop.id === savedCropId && <Check className="h-3.5 w-3.5 text-agri" />}
        </motion.button>
      ))}
    </div>
  )

  return (
    <motion.section initial={reduceMotion ? false : { opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3 }} className="space-y-5" aria-labelledby="crop-knowledge-heading">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[var(--app-tint)] text-agri"><Wheat className="h-5 w-5" /></span>
          <div>
            <h2 id="crop-knowledge-heading" className="font-display text-xl font-bold text-ink sm:text-2xl">Crop information</h2>
            <p className="mt-1 max-w-2xl text-sm text-ink-soft">Search crops, vegetables, and fruits, or select a name to open its growing guide.</p>
            {farmerCropName && <p className="mt-2 text-xs text-ink-soft">Your saved farm crop: <strong className="text-agri">{farmerCropName}</strong>{savedCropId && ' · its guide opens automatically'}</p>}
          </div>
        </div>
        {crops.length > 0 && <span className="rounded-full bg-[var(--app-tint)] px-3 py-1.5 text-xs font-semibold text-agri">{crops.length} guides</span>}
      </header>

      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-[var(--app-border)] bg-white px-3.5 py-2.5 shadow-sm focus-within:border-emerald">
        <Search className="h-4 w-4 shrink-0 text-ink-soft" aria-hidden="true" />
        <input value={query} onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && exactMatch) { event.preventDefault(); selectCrop(exactMatch) } }} placeholder="Type a crop, vegetable, or fruit name…" aria-label="Search crop, vegetable, or fruit names" className="min-w-0 flex-1 border-0 bg-transparent py-1 text-sm text-ink outline-none placeholder:text-ink-soft/70" />
        {exactMatch && <button type="button" onClick={() => selectCrop(exactMatch)} className="rounded-lg bg-[var(--app-primary)] px-3 py-2 text-xs font-semibold text-white hover:bg-forest">Open guide</button>}
        {query && <button type="button" onClick={() => setQuery('')} className="text-xs font-semibold text-agri hover:underline">Clear</button>}
      </div>

      {loadingList ? (
        <div className="flex items-center gap-2 py-5 text-sm text-ink-soft"><LoaderCircle className="h-4 w-4 animate-spin" />Loading crop guide names…</div>
      ) : error ? (
        <div className="rounded-xl border border-danger/25 bg-danger/5 p-4 text-sm text-ink" role="alert">
          <p>{error}</p><button type="button" onClick={loadNames} className="mt-2 font-semibold text-agri underline">Retry</button>
        </div>
      ) : query.trim() ? (
        <div className="space-y-4">
          {['field_crop', 'vegetable', 'fruit'].map((category) => {
            const matches = searchResults.filter((crop) => crop.category === category)
            if (!matches.length) return null
            const label = category === 'field_crop' ? 'Field crops' : category === 'vegetable' ? 'Vegetables' : 'Fruits'
            return <div key={category} className="space-y-2"><h3 className="text-sm font-bold text-ink">{label} <span className="font-normal text-ink-soft">({matches.length})</span></h3>{renderNames(matches)}</div>
          })}
          {!searchResults.length && <p className="rounded-xl bg-[var(--app-bg)] p-4 text-sm text-ink-soft">No matching name in the crop guide yet. Check the spelling or try a local name.</p>}
        </div>
      ) : (
        <div className="space-y-5">
          <section className="space-y-3" aria-labelledby="field-crops-heading">
            <div className="flex items-center gap-2"><Sprout className="h-4 w-4 text-agri" /><h3 id="field-crops-heading" className="text-sm font-bold text-ink">Field crops and grains <span className="font-normal text-ink-soft">({fieldCrops.length})</span></h3></div>
            {renderNames(fieldCrops)}
          </section>

          <section className="space-y-3 rounded-2xl border border-[var(--app-border)] bg-[var(--app-bg)] p-4 sm:p-5" aria-labelledby="produce-heading">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div><h3 id="produce-heading" className="font-display text-lg font-bold text-ink">Vegetable and fruit information</h3><p className="mt-1 text-xs text-ink-soft">Select a group to see all names in the guide.</p></div>
              <div className="flex rounded-xl border border-[var(--app-border)] bg-white p-1" role="tablist" aria-label="Vegetable or fruit guides">
                {PRODUCE_GROUPS.map(({ id, label, icon: Icon }) => (
                  <button key={id} type="button" role="tab" aria-selected={activeProduce === id} onClick={() => setActiveProduce(id)} className={`flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold transition ${activeProduce === id ? 'bg-[var(--app-primary)] text-white' : 'text-ink-soft hover:bg-[var(--app-tint)] hover:text-agri'}`}>
                    <Icon className="h-3.5 w-3.5" />{label}
                  </button>
                ))}
              </div>
            </div>
            <p className="text-xs font-semibold text-ink-soft">{PRODUCE_GROUPS.find((group) => group.id === activeProduce)?.label} ({produceCrops.length})</p>
            {renderNames(produceCrops)}
          </section>
        </div>
      )}

      {loadingDetail && <div className="flex items-center gap-2 rounded-xl bg-[var(--app-tint)] p-4 text-sm font-medium text-agri" role="status"><LoaderCircle className="h-4 w-4 animate-spin" />Loading full crop guide…</div>}
      {detailError && <p className="rounded-xl border border-danger/25 bg-danger/5 p-4 text-sm text-ink" role="alert">{detailError} <button type="button" onClick={() => requestedCrop.current && selectCrop(requestedCrop.current)} className="ml-1 font-semibold text-agri underline">Retry</button></p>}
      <div ref={guideRef}>
        <AnimatePresence mode="wait" initial={false}>
          {selectedCrop && <motion.div key={selectedCrop.id} initial={reduceMotion ? false : { opacity: 0, y: 18, scale: 0.99 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={reduceMotion ? undefined : { opacity: 0, y: -8 }} transition={{ duration: 0.32, ease: 'easeOut' }}><CropGuide crop={selectedCrop} isSaved={selectedCrop.id === savedCropId} onSave={saveAsFarmCrop} saving={savingCrop} /></motion.div>}
        </AnimatePresence>
      </div>
    </motion.section>
  )
}

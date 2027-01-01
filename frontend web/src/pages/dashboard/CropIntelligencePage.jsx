import { lazy, Suspense, useEffect, useState } from 'react'
import { motion } from 'framer-motion'
import { useSearchParams } from 'react-router-dom'
import { Gauge, Scale, ShieldAlert, Sparkles } from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useAppMode } from '../../context/AppModeContext.jsx'
import { getFarmDashboardSummary } from '../../services/farmerService.js'

const CropSuccessPage = lazy(() => import('./CropSuccessPage.jsx'))
const RiskIndexPage = lazy(() => import('./RiskIndexPage.jsx'))
const CropComparisonPanel = lazy(() => import('../../components/dashboard/CropComparisonPanel.jsx'))

const TABS = [
  { id: 'success', label: 'Crop Success Score', caption: 'Farm compatibility', icon: Gauge },
  { id: 'risk', label: 'Risk Index', caption: 'Conditions to watch', icon: ShieldAlert },
  { id: 'compare', label: 'Crop Intelligence & Compare', caption: '55-crop profiles & tradeoffs', icon: Scale },
]

export default function CropIntelligencePage() {
  const { user } = useAuth()
  const { isDailyUse } = useAppMode()
  const [searchParams, setSearchParams] = useSearchParams()
  const rawTab = searchParams.get('tab')
  const activeTab = rawTab === 'risk' ? 'risk' : rawTab === 'compare' ? 'compare' : 'success'
  const [visited, setVisited] = useState(() => new Set([activeTab]))
  const [farmSummary, setFarmSummary] = useState(null)

  useEffect(() => {
    setVisited((current) => current.has(activeTab) ? current : new Set([...current, activeTab]))
  }, [activeTab])

  useEffect(() => {
    let active = true
    const hasToken = Boolean(typeof window !== 'undefined' && localStorage.getItem('agrotech_token'))
    if (isDailyUse || (!user && !hasToken)) {
      setFarmSummary(null)
      return undefined
    }
    getFarmDashboardSummary()
      .then((data) => { if (active) setFarmSummary(data) })
      .catch(() => {})
    return () => { active = false }
  }, [isDailyUse, user])

  const selectTab = (tab) => {
    setVisited((current) => current.has(tab) ? current : new Set([...current, tab]))
    setSearchParams(tab === 'success' ? {} : { tab }, { replace: false })
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.28, ease: 'easeOut' }}
      className="space-y-5"
    >
      <SectionHeader
        eyebrow={isDailyUse ? 'Daily Use · General Crop Intelligence' : 'My Farm Intelligence'}
        title="Crop Intelligence"
        description={
          isDailyUse
            ? 'Explore general crop durations, growth stages, water/soil needs, weather factors, and trade-offs across 55 Indian crops without accessing private farm records.'
            : 'Review how well your selected crop fits your farm, then explore the weather, soil, water, and budget risks behind the assessment.'
        }
      />

      <div className="rounded-2xl border border-[var(--app-border)] bg-[var(--app-surface)] p-2 shadow-sm">
        <div role="tablist" aria-label="Crop intelligence views" className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          {TABS.map(({ id, label, caption, icon: Icon }) => {
            const selected = activeTab === id
            return (
              <button
                key={id}
                type="button"
                role="tab"
                id={`crop-intelligence-tab-${id}`}
                aria-selected={selected}
                aria-controls={`crop-intelligence-panel-${id}`}
                onClick={() => selectTab(id)}
                className={`relative flex min-h-16 items-center gap-3 overflow-hidden rounded-xl px-4 py-3 text-left transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald ${selected ? 'text-white' : 'text-ink hover:bg-[var(--app-bg)]'}`}
              >
                {selected && (
                  <motion.span
                    layoutId="crop-intelligence-tab-highlight"
                    className="absolute inset-0 rounded-xl bg-gradient-to-r from-agri to-emerald"
                    transition={{ type: 'spring', stiffness: 360, damping: 32 }}
                  />
                )}
                <span className={`relative z-10 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${selected ? 'bg-white/15' : 'bg-emerald/10 text-agri'}`}>
                  <Icon className="h-5 w-5" />
                </span>
                <span className="relative z-10 min-w-0">
                  <span className="block text-sm font-bold">{label}</span>
                  <span className={`mt-0.5 block text-xs ${selected ? 'text-white/75' : 'text-ink-soft'}`}>{caption}</span>
                </span>
                {selected && <Sparkles className="relative z-10 ml-auto h-4 w-4 shrink-0 text-white/75" />}
              </button>
            )
          })}
        </div>
      </div>

      <div className="grid [&>*]:col-start-1 [&>*]:row-start-1">
        {visited.has('success') && (
          <section
            id="crop-intelligence-panel-success"
            role="tabpanel"
            aria-labelledby="crop-intelligence-tab-success"
            aria-hidden={activeTab !== 'success'}
            inert={activeTab !== 'success'}
            className={`transition-[opacity,transform,visibility] duration-250 motion-reduce:transition-none ${activeTab === 'success' ? 'visible translate-y-0 opacity-100' : 'invisible pointer-events-none translate-y-1 opacity-0'}`}
          >
            <Suspense fallback={<PageLoader label="Loading Crop Success Score…" />}>
              <CropSuccessPage />
            </Suspense>
          </section>
        )}
        {visited.has('risk') && (
          <section
            id="crop-intelligence-panel-risk"
            role="tabpanel"
            aria-labelledby="crop-intelligence-tab-risk"
            aria-hidden={activeTab !== 'risk'}
            inert={activeTab !== 'risk'}
            className={`transition-[opacity,transform,visibility] duration-250 motion-reduce:transition-none ${activeTab === 'risk' ? 'visible translate-y-0 opacity-100' : 'invisible pointer-events-none translate-y-1 opacity-0'}`}
          >
            <Suspense fallback={<PageLoader label="Loading Risk Index…" />}>
              <RiskIndexPage />
            </Suspense>
          </section>
        )}
        {visited.has('compare') && (
          <section
            id="crop-intelligence-panel-compare"
            role="tabpanel"
            aria-labelledby="crop-intelligence-tab-compare"
            aria-hidden={activeTab !== 'compare'}
            inert={activeTab !== 'compare'}
            className={`transition-[opacity,transform,visibility] duration-250 motion-reduce:transition-none ${activeTab === 'compare' ? 'visible translate-y-0 opacity-100' : 'invisible pointer-events-none translate-y-1 opacity-0'}`}
          >
            <Suspense fallback={<PageLoader label="Loading Crop Comparison…" />}>
              <CropComparisonPanel
                initialSelected={
                  farmSummary?.allocations?.length >= 2
                    ? farmSummary.allocations.map((a) => a.cropName).slice(0, 4)
                    : user?.currentCrop
                    ? [user.currentCrop, 'Chickpea', 'Soybean']
                    : ['Soybean', 'Cotton', 'Pigeon Pea (Tur / Arhar)']
                }
                farmAcres={farmSummary?.remainingAcres ?? farmSummary?.totalAcres ?? null}
                farmContext={{
                  state: farmSummary?.location?.state || user?.state,
                  district: farmSummary?.location?.district || user?.district,
                  season: farmSummary?.season || user?.season,
                  soilType: farmSummary?.soilAndWater?.soilType || user?.soilType,
                  waterAvailability: farmSummary?.soilAndWater?.waterAvailability || user?.waterAvailability,
                  irrigationFacilities: farmSummary?.soilAndWater?.irrigationFacilities || user?.irrigationFacilities,
                }}
              />
            </Suspense>
          </section>
        )}
      </div>
    </motion.div>
  )
}

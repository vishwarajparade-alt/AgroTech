import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, Info, Scale, Sprout } from 'lucide-react'
import GlassCard from '../shared/GlassCard.jsx'
import { useAppMode } from '../../context/AppModeContext.jsx'
import { compareCrops, getCropIntelligence } from '../../services/cropService.js'
import { getCropNames } from '../../services/knowledgeService.js'

const PROVENANCE_BADGE = {
  verified_reference: 'bg-emerald/10 text-agri border-emerald/25',
  verified_historical_reference: 'bg-sky-500/10 text-sky-700 border-sky-500/25 dark:text-sky-300',
  verified_live_mandi: 'bg-emerald/15 text-agri border-emerald/35',
  estimate: 'bg-amber-500/10 text-amber-700 border-amber-500/25 dark:text-amber-300',
  unavailable: 'bg-black/5 text-ink-soft border-[var(--app-border)]',
}

const PROVENANCE_LABEL = {
  verified_reference: 'Verified Reference',
  verified_historical_reference: 'Historical Ref (2018-19)',
  verified_live_mandi: 'Live Mandi Ref',
  estimate: 'Calculated Estimate',
  unavailable: 'Unavailable',
}

export function ProvenanceBadge({ provenance }) {
  if (!provenance) return null
  const cls = PROVENANCE_BADGE[provenance] || PROVENANCE_BADGE.unavailable
  const text = PROVENANCE_LABEL[provenance] || provenance
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold ${cls}`}>
      {text}
    </span>
  )
}

export default function CropComparisonPanel({
  initialSelected = [],
  farmAcres = null,
  farmContext = null,
  marketPricesByCrop = {},
  title = 'Side-by-Side Crop Comparison',
}) {
  const { appMode, isDailyUse } = useAppMode()
  const [catalogNames, setCatalogNames] = useState([])
  const [selectedNames, setSelectedNames] = useState(() => initialSelected.slice(0, 4))
  const [customDraft, setCustomDraft] = useState('')
  const [comparison, setComparison] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [inspectedCrop, setInspectedCrop] = useState(null)

  useEffect(() => {
    let active = true
    getCropNames()
      .then((items) => {
        if (active && Array.isArray(items)) setCatalogNames(items)
      })
      .catch(() => {})
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (initialSelected.length >= 2 && selectedNames.length === 0) {
      setSelectedNames(initialSelected.slice(0, 4))
    }
  }, [initialSelected, selectedNames.length])

  const toggleCropName = (name) => {
    const trimmed = String(name || '').trim()
    if (!trimmed) return
    setSelectedNames((prev) => {
      const exists = prev.some((c) => c.toLowerCase() === trimmed.toLowerCase())
      if (exists) return prev.filter((c) => c.toLowerCase() !== trimmed.toLowerCase())
      if (prev.length >= 6) return prev
      return [...prev, trimmed]
    })
  }

  const runComparison = async () => {
    if (selectedNames.length < 2) {
      setError('Select at least 2 crops to compare.')
      return
    }
    setLoading(true)
    setError('')
    try {
      const res = await compareCrops({
        crop_names: selectedNames,
        mode: appMode,
        farm_acres: isDailyUse ? undefined : (farmAcres && farmAcres > 0 ? Number(farmAcres) : undefined),
        state: farmContext?.state || undefined,
        district: farmContext?.district || undefined,
        season: farmContext?.season || undefined,
        soil_type: farmContext?.soil_type || farmContext?.soilType || undefined,
        water_availability: farmContext?.water_availability || farmContext?.waterAvailability || undefined,
        irrigation_facilities: farmContext?.irrigation_facilities || farmContext?.irrigationFacilities || undefined,
        market_prices_by_crop: Object.keys(marketPricesByCrop || {}).length ? marketPricesByCrop : undefined,
      })
      setComparison(res)
    } catch (err) {
      setError(err?.response?.data?.detail || 'Could not load crop comparison.')
    } finally {
      setLoading(false)
    }
  }

  const inspectSingle = async (cropName) => {
    try {
      const data = await getCropIntelligence(cropName, farmContext?.state)
      setInspectedCrop(data)
    } catch {
      setInspectedCrop(null)
    }
  }

  return (
    <GlassCard className="p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--app-border)] pb-4">
        <div className="flex items-start gap-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald/10 text-agri">
            <Scale className="h-5 w-5" />
          </span>
          <div>
            <p className="text-xs font-bold uppercase tracking-wide text-agri">Decision Support</p>
            <h2 className="font-display text-lg font-bold text-ink">{title}</h2>
            <p className="mt-0.5 text-xs text-ink-soft">
              Compare 2 to 6 crops using verified catalog references, water &amp; irrigation needs, historical costs, and common risks. Missing prices or yields are never guessed.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={runComparison}
          disabled={loading || selectedNames.length < 2}
          className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white shadow-glow disabled:opacity-50"
        >
          <Scale className="h-3.5 w-3.5" />
          {loading ? 'Comparing…' : `Compare (${selectedNames.length})`}
        </button>
      </div>

      <div className="mt-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <input
            list="agrotech-compare-crop-catalog"
            value={customDraft}
            onChange={(e) => setCustomDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault()
                toggleCropName(customDraft)
                setCustomDraft('')
              }
            }}
            placeholder="Pick or type a crop (e.g. Soybean, Chickpea, Onion)…"
            className="min-w-[240px] flex-1 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2 text-sm text-ink focus:border-emerald focus:outline-none"
          />
          <datalist id="agrotech-compare-crop-catalog">
            {catalogNames.map((c) => (
              <option key={c.id} value={c.name} />
            ))}
          </datalist>
          <button
            type="button"
            onClick={() => {
              toggleCropName(customDraft)
              setCustomDraft('')
            }}
            className="rounded-xl border border-emerald/30 bg-emerald/10 px-4 py-2 text-xs font-semibold text-agri hover:bg-emerald/15"
          >
            Add Crop
          </button>
        </div>

        <div className="flex flex-wrap gap-2">
          {selectedNames.map((name) => (
            <span
              key={name}
              className="inline-flex items-center gap-1.5 rounded-full border border-emerald/30 bg-emerald/10 px-3 py-1 text-xs font-semibold text-agri"
            >
              <button type="button" onClick={() => inspectSingle(name)} className="hover:underline" title="Inspect crop intelligence">
                {name}
              </button>
              <button
                type="button"
                aria-label={`Remove ${name} from comparison`}
                onClick={() => toggleCropName(name)}
                className="ml-0.5 text-ink-soft hover:text-danger"
              >
                ×
              </button>
            </span>
          ))}
        </div>
      </div>

      {error && (
        <div className="mt-4 flex items-center gap-2 rounded-xl bg-danger/10 px-3.5 py-2.5 text-xs text-danger">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {comparison && Array.isArray(comparison.crops) && comparison.crops.length >= 2 && (
        <div className="mt-5 space-y-4">
          <div className="overflow-x-auto rounded-xl border border-[var(--app-border)]">
            <table className="w-full min-w-[680px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[var(--app-border)] bg-[var(--app-bg)]">
                  <th className="p-3 font-bold uppercase tracking-wider text-ink-soft">Parameter</th>
                  {comparison.crops.map((c) => (
                    <th key={c.crop_name} className="p-3 font-display text-sm font-bold text-ink">
                      <div className="flex items-center gap-1.5">
                        <Sprout className="h-4 w-4 text-agri" />
                        <span>{c.crop_name}</span>
                      </div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--app-border)] bg-[var(--app-surface)]">
                <tr>
                  <td className="p-3 font-semibold text-ink-soft">Suitable Season</td>
                  {comparison.crops.map((c) => (
                    <td key={c.crop_name} className="p-3 text-ink">
                      <p>{c.suitable_season?.value}</p>
                      <div className="mt-1"><ProvenanceBadge provenance={c.suitable_season?.provenance} /></div>
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-3 font-semibold text-ink-soft">Growing Duration</td>
                  {comparison.crops.map((c) => (
                    <td key={c.crop_name} className="p-3 text-ink">{c.growing_duration?.value}</td>
                  ))}
                </tr>
                <tr>
                  <td className="p-3 font-semibold text-ink-soft">Expected Yield / Acre</td>
                  {comparison.crops.map((c) => (
                    <td key={c.crop_name} className="p-3 text-ink">
                      <p>{c.expected_yield?.value}</p>
                      <div className="mt-1"><ProvenanceBadge provenance={c.expected_yield?.provenance} /></div>
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-3 font-semibold text-ink-soft">Water &amp; Irrigation</td>
                  {comparison.crops.map((c) => (
                    <td key={c.crop_name} className="p-3 text-ink">
                      <p className="font-semibold">{c.water_consumption?.level || '—'}</p>
                      <p className="mt-0.5 text-[11px] text-ink-soft">{c.water_consumption?.value}</p>
                      <p className="mt-1 text-[11px] text-agri">{c.irrigation_requirements?.value}</p>
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-3 font-semibold text-ink-soft">Labour &amp; Difficulty</td>
                  {comparison.crops.map((c) => (
                    <td key={c.crop_name} className="p-3 text-ink">
                      <p>{c.labour_requirements?.value}</p>
                      <p className="mt-1 text-[11px] text-ink-soft">Difficulty: {c.cultivation_difficulty?.value}</p>
                      <div className="mt-1"><ProvenanceBadge provenance={c.labour_requirements?.provenance} /></div>
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-3 font-semibold text-ink-soft">Investment Estimate</td>
                  {comparison.crops.map((c) => (
                    <td key={c.crop_name} className="p-3 text-ink">
                      {c.investment_estimate?.per_acre != null ? (
                        <>
                          <p className="font-bold text-ink">₹{c.investment_estimate.per_acre.toLocaleString('en-IN')} / acre</p>
                          {c.investment_estimate.total_for_acres != null && (
                            <p className="mt-0.5 text-[11px] text-agri">
                              Total ({c.investment_estimate.farm_acres} ac): ₹{c.investment_estimate.total_for_acres.toLocaleString('en-IN')}
                            </p>
                          )}
                        </>
                      ) : (
                        <p className="text-ink-soft">{c.investment_estimate?.note || 'Unavailable'}</p>
                      )}
                      <div className="mt-1"><ProvenanceBadge provenance={c.investment_estimate?.provenance} /></div>
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-3 font-semibold text-ink-soft">Market Price &amp; Revenue</td>
                  {comparison.crops.map((c) => (
                    <td key={c.crop_name} className="p-3 text-ink">
                      {c.expected_revenue_estimate?.status === 'available' ? (
                        <>
                          <p className="font-semibold text-agri">
                            ₹{c.expected_revenue_estimate.per_acre_min.toLocaleString('en-IN')}–₹{c.expected_revenue_estimate.per_acre_max.toLocaleString('en-IN')} / ac gross
                          </p>
                          <p className="mt-0.5 text-[11px] text-ink-soft">{c.expected_market_price?.label}</p>
                        </>
                      ) : (
                        <p className="text-ink-soft">{c.expected_revenue_estimate?.reason || 'Unavailable'}</p>
                      )}
                      <div className="mt-1"><ProvenanceBadge provenance={c.expected_revenue_estimate?.provenance} /></div>
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-3 font-semibold text-ink-soft">Potential Profit Estimate</td>
                  {comparison.crops.map((c) => (
                    <td key={c.crop_name} className="p-3 text-ink">
                      {c.potential_profit_estimate?.status === 'available' ? (
                        <p className="font-bold text-agri">
                          ₹{c.potential_profit_estimate.per_acre_min.toLocaleString('en-IN')}–₹{c.potential_profit_estimate.per_acre_max.toLocaleString('en-IN')} / ac (est.)
                        </p>
                      ) : (
                        <p className="text-ink-soft">{c.potential_profit_estimate?.reason || 'Unavailable'}</p>
                      )}
                      <div className="mt-1"><ProvenanceBadge provenance={c.potential_profit_estimate?.provenance} /></div>
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-3 font-semibold text-ink-soft">Market Demand &amp; Scope</td>
                  {comparison.crops.map((c) => (
                    <td key={c.crop_name} className="p-3 text-ink">{c.market_demand?.value}</td>
                  ))}
                </tr>
                <tr>
                  <td className="p-3 font-semibold text-ink-soft">Agricultural Risks</td>
                  {comparison.crops.map((c) => (
                    <td key={c.crop_name} className="p-3 text-ink">
                      <ul className="list-disc space-y-1 pl-4 text-[11px]">
                        {(c.agricultural_risks?.items || []).slice(0, 4).map((riskItem) => (
                          <li key={riskItem}>{riskItem}</li>
                        ))}
                      </ul>
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="p-3 font-semibold text-ink-soft">Your Farm Fit Notes</td>
                  {comparison.crops.map((c) => (
                    <td key={c.crop_name} className="p-3 text-ink">
                      {c.farm_fit_notes?.length ? (
                        <ul className="space-y-1 text-[11px]">
                          {c.farm_fit_notes.map((n) => (
                            <li key={n} className="flex items-start gap-1">
                              <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0 text-agri" />
                              <span>{n}</span>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <span className="text-ink-soft">Add farm context above for fit scoring</span>
                      )}
                    </td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>

          <div className="flex items-start gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3 text-[11px] text-ink-soft">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-agri" />
            <p>{comparison.disclaimer}</p>
          </div>
        </div>
      )}

      {inspectedCrop && (
        <div className="mt-4 rounded-xl border border-emerald/25 bg-emerald/5 p-4 text-xs">
          <div className="flex items-center justify-between gap-2">
            <p className="font-display text-sm font-bold text-ink">
              {inspectedCrop.crop_name} {inspectedCrop.local_names ? `(${inspectedCrop.local_names})` : ''} — Quick Intelligence
            </p>
            <button type="button" onClick={() => setInspectedCrop(null)} className="font-semibold text-ink-soft hover:text-ink">
              Close
            </button>
          </div>
          <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            <p><strong>Season:</strong> {inspectedCrop.suitable_season?.value}</p>
            <p><strong>Growing duration:</strong> {inspectedCrop.expected_growing_duration?.value}</p>
            <p><strong>Sowing period:</strong> {inspectedCrop.sowing_period?.value}</p>
            <p><strong>Harvest period:</strong> {inspectedCrop.expected_harvest_period?.value}</p>
            <p><strong>Soil:</strong> {inspectedCrop.soil_requirements?.value}</p>
            <p><strong>Irrigation:</strong> {inspectedCrop.irrigation_requirements?.value}</p>
            <p><strong>Yield / acre:</strong> {inspectedCrop.expected_yield_per_acre?.value}</p>
            <p><strong>Weather temperature:</strong> {inspectedCrop.weather_considerations?.temperature || 'Unavailable'}</p>
            <p><strong>Common risks:</strong> {(inspectedCrop.common_risks?.items || []).slice(0, 2).join(' · ') || 'Unavailable'}</p>
          </div>
          {inspectedCrop.growth_stages?.items?.length > 0 && (
            <p className="mt-2.5 text-[11px] text-ink-soft">
              <strong className="text-ink">Key growth stages:</strong> {inspectedCrop.growth_stages.items.join(' → ')}
            </p>
          )}
        </div>
      )}
    </GlassCard>
  )
}

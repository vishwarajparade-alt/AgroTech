import { useMemo, useState } from 'react'
import {
  AlertTriangle,
  Compass,
  ExternalLink,
  List,
  Map as MapIcon,
  MapPin,
  Navigation,
  RefreshCw,
  Route,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import { convertPriceClient } from '../../services/marketService.js'

function formatINR(value) {
  if (value == null || !Number.isFinite(Number(value))) return '—'
  return `₹${Number(value).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`
}

function getMandiKey(m) {
  return `${m?.market || ''}::${m?.district || ''}::${m?.variety || ''}::${m?.arrival_date || ''}`
}

export default function MandiMapPanel({
  mandis = [],
  allRecords = [],
  displayUnit = 'quintal',
  selectedCommodity = '',
  selectedMandiKey = '',
  onSelectMandi,
  routeResult = null,
  routeLoading = false,
  onCalculateRoute,
  isDailyUse = false,
  farmerLoggedIn = false,
  farmCrops = [],
}) {
  const [viewMode, setViewMode] = useState('map')
  const [zoom, setZoom] = useState(1)

  const unitSuffix = displayUnit === 'kg' ? '/kg' : displayUnit === 'tonne' ? '/tonne' : '/qtl'

  const verifiedMandis = useMemo(
    () =>
      mandis.filter(
        (m) =>
          m?.coordinates_verified &&
          m?.mandi_location &&
          Number.isFinite(Number(m.mandi_location.latitude)) &&
          Number.isFinite(Number(m.mandi_location.longitude))
      ),
    [mandis]
  )

  const unverifiedMandis = useMemo(
    () =>
      mandis.filter(
        (m) =>
          !m?.coordinates_verified ||
          !m?.mandi_location ||
          !Number.isFinite(Number(m.mandi_location.latitude)) ||
          !Number.isFinite(Number(m.mandi_location.longitude))
      ),
    [mandis]
  )

  const selectedMandi = useMemo(() => {
    if (!mandis.length) return null
    return mandis.find((m) => getMandiKey(m) === selectedMandiKey) || verifiedMandis[0] || mandis[0]
  }, [mandis, verifiedMandis, selectedMandiKey])

  const selectedMarketRecords = useMemo(() => {
    if (!selectedMandi) return []
    const targetName = String(selectedMandi.market || '').trim().toLowerCase()
    const matches = allRecords.filter((r) => String(r.market || '').trim().toLowerCase() === targetName)
    return matches.length ? matches : [selectedMandi]
  }, [selectedMandi, allRecords])

  const matchingFarmCrops = useMemo(() => {
    if (isDailyUse || !selectedMandi || !Array.isArray(farmCrops)) return []
    const marketName = String(selectedMandi.market || '').trim().toLowerCase()
    return farmCrops.filter((fc) => {
      if (String(fc.commodity || '').trim().toLowerCase() === String(selectedCommodity || '').trim().toLowerCase()) {
        return true
      }
      return (fc.market_summary?.top_markets || []).some(
        (tm) => String(tm.market || '').trim().toLowerCase() === marketName
      )
    })
  }, [farmCrops, isDailyUse, selectedCommodity, selectedMandi])

  // Projection bounds covering verified mandi markers + active route polyline (if matching)
  const activeRouteMatchesSelected =
    Boolean(routeResult?.route_available) &&
    Boolean(selectedMandi) &&
    String(routeResult.market || '').trim().toLowerCase() === String(selectedMandi.market || '').trim().toLowerCase()

  const bounds = useMemo(() => {
    const pts = verifiedMandis.map((m) => [
      Number(m.mandi_location.latitude),
      Number(m.mandi_location.longitude),
    ])
    if (activeRouteMatchesSelected && Array.isArray(routeResult?.route_geometry?.coordinates)) {
      for (const pair of routeResult.route_geometry.coordinates) {
        if (Array.isArray(pair) && pair.length >= 2 && Number.isFinite(pair[1]) && Number.isFinite(pair[0])) {
          pts.push([Number(pair[1]), Number(pair[0])])
        }
      }
    }
    if (!pts.length) {
      return { minLat: 16.0, maxLat: 22.5, minLon: 72.5, maxLon: 80.5 }
    }
    let minLat = Math.min(...pts.map((p) => p[0]))
    let maxLat = Math.max(...pts.map((p) => p[0]))
    let minLon = Math.min(...pts.map((p) => p[1]))
    let maxLon = Math.max(...pts.map((p) => p[1]))
    const latSpan = Math.max(0.4, maxLat - minLat)
    const lonSpan = Math.max(0.4, maxLon - minLon)
    const padLat = (latSpan * 0.28) / zoom
    const padLon = (lonSpan * 0.28) / zoom
    const midLat = (minLat + maxLat) / 2
    const midLon = (minLon + maxLon) / 2
    return {
      minLat: midLat - (latSpan / 2 + padLat),
      maxLat: midLat + (latSpan / 2 + padLat),
      minLon: midLon - (lonSpan / 2 + padLon),
      maxLon: midLon + (lonSpan / 2 + padLon),
    }
  }, [verifiedMandis, activeRouteMatchesSelected, routeResult, zoom])

  const projectPoint = (lat, lon) => {
    const width = 760
    const height = 380
    const padX = 48
    const padY = 36
    const lonRange = Math.max(0.01, bounds.maxLon - bounds.minLon)
    const latRange = Math.max(0.01, bounds.maxLat - bounds.minLat)
    const x = padX + ((lon - bounds.minLon) / lonRange) * (width - padX * 2)
    const y = height - padY - ((lat - bounds.minLat) / latRange) * (height - padY * 2)
    return { x, y }
  }

  const routeSvgPoints = useMemo(() => {
    if (!activeRouteMatchesSelected || !Array.isArray(routeResult?.route_geometry?.coordinates)) return ''
    return routeResult.route_geometry.coordinates
      .filter((p) => Array.isArray(p) && p.length >= 2 && Number.isFinite(p[0]) && Number.isFinite(p[1]))
      .map((p) => {
        const { x, y } = projectPoint(Number(p[1]), Number(p[0]))
        return `${x.toFixed(1)},${y.toFixed(1)}`
      })
      .join(' ')
  })

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="font-display text-base font-bold text-ink">
            Interactive Mandi Map &amp; Route Intelligence
          </h3>
          <p className="text-xs text-ink-soft">
            {verifiedMandis.length} verified mandi marker(s) plotted ·{' '}
            {unverifiedMandis.length > 0
              ? `${unverifiedMandis.length} mandi(s) excluded from map pins because verified coordinates are unavailable.`
              : 'All loaded mandis have verified coordinates.'}
          </p>
        </div>
        <div className="inline-flex rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-1 text-xs">
          <button
            type="button"
            onClick={() => setViewMode('map')}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
              viewMode === 'map' ? 'bg-emerald text-white shadow-sm' : 'text-ink-soft hover:text-ink'
            }`}
          >
            <MapIcon className="h-3.5 w-3.5" /> Map View
          </button>
          <button
            type="button"
            onClick={() => setViewMode('list')}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
              viewMode === 'list' ? 'bg-emerald text-white shadow-sm' : 'text-ink-soft hover:text-ink'
            }`}
          >
            <List className="h-3.5 w-3.5" /> List View
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left: Interactive Geographic SVG Map OR Structured List View */}
        <div className="lg:col-span-7">
          {viewMode === 'map' ? (
            <div className="relative overflow-hidden rounded-2xl border border-[var(--app-border)] bg-gradient-to-br from-emerald/5 via-sky-50/40 to-amber-50/30 p-3">
              {verifiedMandis.length === 0 ? (
                <div className="flex h-72 flex-col items-center justify-center px-4 text-center text-xs text-ink-soft">
                  <MapPin className="h-8 w-8 text-amber-600" />
                  <p className="mt-2 font-bold text-ink">No Verified Mandi Coordinates to Plot</p>
                  <p className="mt-1 max-w-sm">
                    AgroTech AI never invents map markers when verified APMC coordinates are unavailable for the current filter. Switch to List View or broaden your state/district filter.
                  </p>
                </div>
              ) : (
                <>
                  <div className="mb-2 flex items-center justify-between text-[11px] text-ink-soft">
                    <span className="inline-flex items-center gap-1 font-semibold text-ink">
                      <Compass className="h-3.5 w-3.5 text-agri" /> Geographic Coordinate Projection (Verified APMCs Only)
                    </span>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => setZoom((z) => Math.min(2.6, Number((z + 0.4).toFixed(1))))}
                        aria-label="Zoom in map"
                        className="rounded-lg border border-[var(--app-border)] bg-white p-1 text-ink hover:border-emerald"
                      >
                        <ZoomIn className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setZoom((z) => Math.max(0.8, Number((z - 0.4).toFixed(1))))}
                        aria-label="Zoom out map"
                        className="rounded-lg border border-[var(--app-border)] bg-white p-1 text-ink hover:border-emerald"
                      >
                        <ZoomOut className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setZoom(1)}
                        className="rounded-lg border border-[var(--app-border)] bg-white px-2 py-0.5 text-[10px] font-semibold text-ink"
                      >
                        Reset
                      </button>
                    </div>
                  </div>

                  <svg
                    viewBox="0 0 760 380"
                    role="img"
                    aria-label="Interactive verified mandi coordinate map"
                    className="h-72 w-full rounded-xl border border-emerald/15 bg-white/80 sm:h-80"
                  >
                    {/* Lat/Lon Graticule Grid */}
                    {[0.2, 0.5, 0.8].map((frac) => {
                      const gx = 48 + frac * (760 - 96)
                      const gy = 36 + frac * (380 - 72)
                      const lonLbl = (bounds.minLon + frac * (bounds.maxLon - bounds.minLon)).toFixed(1)
                      const latLbl = (bounds.maxLat - frac * (bounds.maxLat - bounds.minLat)).toFixed(1)
                      return (
                        <g key={frac}>
                          <line x1={gx} y1={24} x2={gx} y2={356} stroke="#e2e8f0" strokeDasharray="4 4" />
                          <line x1={32} y1={gy} x2={728} y2={gy} stroke="#e2e8f0" strokeDasharray="4 4" />
                          <text x={gx} y={370} textAnchor="middle" fontSize="9" fill="#64748b">
                            {lonLbl}°E
                          </text>
                          <text x={28} y={gy + 3} textAnchor="end" fontSize="9" fill="#64748b">
                            {latLbl}°N
                          </text>
                        </g>
                      )
                    })}

                    {/* OSRM Route Polyline if genuinely returned */}
                    {routeSvgPoints && (
                      <polyline
                        points={routeSvgPoints}
                        fill="none"
                        stroke="#0284c7"
                        strokeWidth="3.5"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      />
                    )}

                    {/* Verified Mandi Pin Markers */}
                    {verifiedMandis.map((m) => {
                      const key = getMandiKey(m)
                      const selected = selectedMandi && getMandiKey(selectedMandi) === key
                      const isHist = m.record_type === 'historical'
                      const { x, y } = projectPoint(
                        Number(m.mandi_location.latitude),
                        Number(m.mandi_location.longitude)
                      )
                      return (
                        <g
                          key={key}
                          transform={`translate(${x.toFixed(1)}, ${y.toFixed(1)})`}
                          onClick={() => onSelectMandi?.(key, m)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter' || e.key === ' ') {
                              e.preventDefault()
                              onSelectMandi?.(key, m)
                            }
                          }}
                          role="button"
                          tabIndex={0}
                          aria-label={`Select mandi ${m.market}`}
                          className="cursor-pointer"
                        >
                          {selected && <circle r="18" fill="#10b981" fillOpacity="0.18" />}
                          <circle
                            r={selected ? 9 : 7}
                            fill={selected ? '#047857' : isHist ? '#d97706' : '#10b981'}
                            stroke="#ffffff"
                            strokeWidth="2.2"
                          />
                          <rect
                            x="-56"
                            y="-32"
                            width="112"
                            height="19"
                            rx="5"
                            fill={selected ? '#064e3b' : '#ffffff'}
                            stroke={selected ? '#047857' : '#cbd5e1'}
                            strokeWidth="1"
                          />
                          <text
                            x="0"
                            y="-19.5"
                            textAnchor="middle"
                            fontSize="9.5"
                            fontWeight="700"
                            fill={selected ? '#ffffff' : '#0f172a'}
                          >
                            {`${String(m.market || '').slice(0, 12)} · ${formatINR(m.display_modal_price)}`}
                          </text>
                        </g>
                      )
                    })}
                  </svg>
                </>
              )}
            </div>
          ) : (
            <div className="space-y-2.5">
              {mandis.length === 0 ? (
                <div className="rounded-xl border border-dashed border-[var(--app-border)] p-6 text-center text-xs text-ink-soft">
                  No matching mandis available for the selected commodity and location filter.
                </div>
              ) : (
                mandis.map((m) => {
                  const key = getMandiKey(m)
                  const selected = selectedMandi && getMandiKey(selectedMandi) === key
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => onSelectMandi?.(key, m)}
                      className={`flex w-full items-center justify-between gap-3 rounded-xl border p-3 text-left text-xs transition ${
                        selected
                          ? 'border-emerald bg-emerald/10 ring-1 ring-emerald/30'
                          : 'border-[var(--app-border)] bg-[var(--app-surface)] hover:border-emerald/40'
                      }`}
                    >
                      <div>
                        <p className="font-bold text-ink">{m.market}</p>
                        <p className="text-[11px] text-ink-soft">
                          {[m.district, m.state].filter(Boolean).join(', ')} · {m.arrival_date || 'Date N/A'} ({m.record_type})
                        </p>
                        <p className="mt-0.5 text-[11px] text-ink-soft">
                          {m.distance_available
                            ? `Straight-line: ~${m.distance_km} km (not road)`
                            : m.coordinates_verified
                              ? 'Verified map coordinates'
                              : 'Coordinates unavailable'}
                        </p>
                      </div>
                      <div className="text-right">
                        <p className="font-bold text-agri">{formatINR(m.display_modal_price)}{unitSuffix}</p>
                        <p className="text-[10px] text-ink-soft">{formatINR(m.price_per_kg)}/kg</p>
                      </div>
                    </button>
                  )
                })
              )}
            </div>
          )}

          {unverifiedMandis.length > 0 && viewMode === 'map' && (
            <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50/70 px-3 py-2 text-[11px] text-amber-900">
              <strong>{unverifiedMandis.length} mandi(s) omitted from map pins (unverified coordinates):</strong>{' '}
              {unverifiedMandis.map((m) => m.market).join(', ')}. Switch to List View to inspect their price quotes.
            </div>
          )}
        </div>

        {/* Right: Selected Mandi Details + Route Intelligence */}
        <div className="lg:col-span-5">
          {!selectedMandi ? (
            <div className="rounded-2xl border border-dashed border-[var(--app-border)] p-6 text-center text-xs text-ink-soft">
              Select any verified mandi marker or list entry to inspect prices, freshness, and driving route options.
            </div>
          ) : (
            <div className="space-y-3 rounded-2xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4 text-xs">
              <div className="flex items-start justify-between gap-2 border-b border-[var(--app-border)] pb-3">
                <div>
                  <span className="rounded-full bg-emerald/10 px-2 py-0.5 text-[10px] font-bold uppercase text-agri">
                    Selected Mandi
                  </span>
                  <h4 className="mt-1 font-display text-base font-bold text-ink">{selectedMandi.market}</h4>
                  <p className="text-[11px] text-ink-soft">
                    {[selectedMandi.district, selectedMandi.state].filter(Boolean).join(', ')}
                  </p>
                </div>
                {selectedMandi.coordinates_verified && selectedMandi.mandi_location && (
                  <a
                    href={`https://www.openstreetmap.org/?mlat=${selectedMandi.mandi_location.latitude}&mlon=${selectedMandi.mandi_location.longitude}#map=12/${selectedMandi.mandi_location.latitude}/${selectedMandi.mandi_location.longitude}`}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--app-border)] px-2 py-1 text-[11px] font-semibold text-agri hover:border-emerald"
                  >
                    OSM <ExternalLink className="h-3 w-3" />
                  </a>
                )}
              </div>

              {selectedMandi.record_type === 'historical' && (
                <div className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-[11px] text-amber-950">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" />
                  <span>
                    <strong>Historical Quote Warning:</strong> Arrival date ({selectedMandi.arrival_date || 'Unknown'}) is older than 14 days and is NOT a current live price.
                  </span>
                </div>
              )}

              <div className="grid grid-cols-2 gap-2">
                <div className="rounded-xl bg-[var(--app-bg)] p-2.5">
                  <p className="text-[10px] font-bold uppercase text-ink-soft">Modal Price</p>
                  <p className="mt-0.5 font-display text-base font-bold text-agri">
                    {formatINR(selectedMandi.display_modal_price)}{unitSuffix}
                  </p>
                  <p className="text-[10px] text-ink-soft">
                    {formatINR(selectedMandi.price_per_quintal)}/qtl · {formatINR(selectedMandi.price_per_kg)}/kg
                  </p>
                </div>
                <div className="rounded-xl bg-[var(--app-bg)] p-2.5">
                  <p className="text-[10px] font-bold uppercase text-ink-soft">Min – Max Range</p>
                  <p className="mt-0.5 font-semibold text-ink">
                    {formatINR(convertPriceClient(selectedMandi.min_price, selectedMandi.source_unit, displayUnit))} –{' '}
                    {formatINR(convertPriceClient(selectedMandi.max_price, selectedMandi.source_unit, displayUnit))}
                  </p>
                  <p className="text-[10px] text-ink-soft">Source unit: {selectedMandi.source_unit}</p>
                </div>
              </div>

              <div className="space-y-1 rounded-xl border border-[var(--app-border)] p-2.5 text-[11px] text-ink-soft">
                <p>
                  <strong className="text-ink">Source:</strong> {selectedMandi.source} ·{' '}
                  <strong className="text-ink">Arrival:</strong> {selectedMandi.arrival_date || 'Unavailable'} ({selectedMandi.freshness?.label})
                </p>
                <p>
                  <strong className="text-ink">Coordinates:</strong>{' '}
                  {selectedMandi.coordinates_verified && selectedMandi.mandi_location
                    ? `${selectedMandi.mandi_location.latitude.toFixed(4)}°N, ${selectedMandi.mandi_location.longitude.toFixed(4)}°E (${selectedMandi.mandi_location.source})`
                    : 'Verified mandi coordinates unavailable'}
                </p>
                <p>
                  <strong className="text-ink">Straight-line Distance:</strong>{' '}
                  {selectedMandi.distance_available
                    ? `~${selectedMandi.distance_km} km geodesic (not road distance)`
                    : 'Unavailable (requires consented My Farm location + verified coords)'}
                </p>
              </div>

              {/* Commodities & Varieties at this Mandi */}
              <div>
                <p className="text-[10px] font-bold uppercase text-ink-soft">Available Quotes at {selectedMandi.market}</p>
                <ul className="mt-1 space-y-1">
                  {selectedMarketRecords.slice(0, 4).map((rec, i) => (
                    <li key={i} className="flex items-center justify-between rounded-lg bg-[var(--app-bg)] px-2.5 py-1.5 text-[11px]">
                      <span className="font-medium text-ink">
                        {rec.commodity}{rec.variety ? ` (${rec.variety})` : ''} · {rec.record_type}
                      </span>
                      <span className="font-bold text-agri">{formatINR(rec.display_modal_price)}{unitSuffix}</span>
                    </li>
                  ))}
                </ul>
              </div>

              {matchingFarmCrops.length > 0 && !isDailyUse && (
                <div className="rounded-xl border border-emerald/25 bg-emerald/5 px-3 py-2 text-[11px] text-ink">
                  <strong className="text-agri">My Farm Crop Link:</strong>{' '}
                  {matchingFarmCrops.map((fc) => `${fc.commodity} (${fc.harvest_summary?.unsold_harvested_quintals ?? 0} q unsold)`).join(' · ')}
                </div>
              )}

              {/* Route Intelligence Controls */}
              <div className="border-t border-[var(--app-border)] pt-3">
                <button
                  type="button"
                  disabled={routeLoading || !selectedMandi.coordinates_verified || isDailyUse || !farmerLoggedIn}
                  onClick={() => onCalculateRoute?.(selectedMandi)}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-600 to-emerald px-4 py-2 text-xs font-semibold text-white shadow-sm disabled:opacity-50"
                >
                  {routeLoading ? (
                    <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Route className="h-3.5 w-3.5" />
                  )}
                  {routeLoading ? 'Calculating Driving Route…' : 'Calculate Road Route & Travel Time'}
                </button>

                {isDailyUse && (
                  <p className="mt-1.5 text-[11px] text-amber-800">
                    Personalized farm-to-mandi driving routes are locked in Daily Use mode to protect your saved coordinates.
                  </p>
                )}

                {routeResult && String(routeResult.market || '').toLowerCase() === String(selectedMandi.market || '').toLowerCase() && (
                  <div className="mt-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-2.5 text-[11px]">
                    {routeResult.route_available ? (
                      <div className="space-y-1">
                        <p className="flex items-center gap-1 font-bold text-sky-800">
                          <Navigation className="h-3.5 w-3.5" /> Road Distance: {routeResult.road_distance_km} km
                          {routeResult.estimated_travel_minutes != null ? ` · ~${Math.round(routeResult.estimated_travel_minutes)} min drive` : ''}
                        </p>
                        <p className="text-ink-soft">
                          Straight-line distance: {routeResult.straight_line_distance_km} km · Provider: {routeResult.provider}
                        </p>
                      </div>
                    ) : (
                      <p className="text-amber-800">{routeResult.message}</p>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

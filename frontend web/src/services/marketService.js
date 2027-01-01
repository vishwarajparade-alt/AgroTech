import apiClient from './api.js'

/* ═══════════════════════════════════════════════════════════════
   GENUINE BACKEND-BACKED MARKET & TIMING SERVICE
   Zero Math.random(), zero synthetic forecasts, zero fake confidence %.
   ═══════════════════════════════════════════════════════════════ */

const WEIGHT_QUINTAL_FACTORS = {
  quintal: 1,
  kg: 0.01,
  tonne: 10,
}

export function normalizeClientUnit(rawUnit) {
  const cleaned = String(rawUnit || '').trim().toLowerCase()
  if (['quintal', 'quintals', 'qtl', 'q'].includes(cleaned)) return 'quintal'
  if (['kg', 'kgs', 'kilogram', 'kilograms'].includes(cleaned)) return 'kg'
  if (['tonne', 'tonnes', 't', 'mt', 'metric tonne', 'metric tonnes'].includes(cleaned)) return 'tonne'
  return null
}

export function convertPriceClient(price, sourceUnit, targetUnit) {
  if (price == null || !Number.isFinite(Number(price))) return null
  const src = normalizeClientUnit(sourceUnit)
  const tgt = normalizeClientUnit(targetUnit)
  if (!src || !tgt) return null
  if (src === tgt) return Math.round(Number(price) * 100) / 100
  const perQuintal = Number(price) / WEIGHT_QUINTAL_FACTORS[src]
  return Math.round(perQuintal * WEIGHT_QUINTAL_FACTORS[tgt] * 100) / 100
}

export async function fetchSellingDecisionApi({
  commodity,
  state = null,
  district = null,
  market = null,
  allocationId = null,
  harvestRecordId = null,
  referenceDate = null,
  transportCost = null,
  mode = null,
}) {
  const res = await apiClient.get('/api/market/timing-decision', {
    params: {
      commodity,
      ...(state ? { state } : {}),
      ...(district ? { district } : {}),
      ...(market ? { market } : {}),
      ...(allocationId ? { allocation_id: allocationId } : {}),
      ...(harvestRecordId ? { harvest_record_id: harvestRecordId } : {}),
      ...(referenceDate ? { reference_date: referenceDate } : {}),
      ...(transportCost != null && transportCost !== '' ? { transport_cost: Number(transportCost) } : {}),
      ...(mode ? { mode } : {}),
    },
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 25000,
  })
  return res.data
}

export async function fetchMarketCrops(mode = null) {
  const res = await apiClient.get('/api/market/crops', {
    params: mode ? { mode } : undefined,
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 12000,
  })
  return res.data
}

export async function fetchFarmerMarketOverview({
  state = null,
  district = null,
  unit = 'quintal',
  referenceDate = null,
  mode = null,
} = {}) {
  const res = await apiClient.get('/api/market/farm-overview', {
    params: {
      ...(state ? { state } : {}),
      ...(district ? { district } : {}),
      unit,
      ...(referenceDate ? { reference_date: referenceDate } : {}),
      ...(mode ? { mode } : {}),
    },
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 25000,
  })
  return res.data
}

export async function fetchMarketPrices({
  commodity,
  variety = null,
  state = null,
  district = null,
  market = null,
  unit = 'quintal',
  limit = 100,
}) {
  const res = await apiClient.get('/api/market/prices', {
    params: {
      commodity,
      ...(variety ? { variety } : {}),
      ...(state ? { state } : {}),
      ...(district ? { district } : {}),
      ...(market ? { market } : {}),
      unit,
      limit,
    },
    timeout: 20000,
  })
  return res.data
}

export async function fetchNearbyMandis({
  commodity,
  state = null,
  district = null,
  locationConfirmed = null,
  unit = 'quintal',
  includeDistance = false,
  sortBy = 'price',
  mode = null,
}) {
  const res = await apiClient.get('/api/market/mandis', {
    params: {
      commodity,
      ...(state ? { state } : {}),
      ...(district ? { district } : {}),
      ...(locationConfirmed !== null ? { location_confirmed: locationConfirmed } : {}),
      unit,
      ...(includeDistance ? { include_distance: true } : {}),
      ...(sortBy ? { sort_by: sortBy } : {}),
      ...(mode ? { mode } : {}),
    },
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 20000,
  })
  return res.data
}

export async function compareMandisApi(payload, mode = null) {
  const res = await apiClient.post(
    '/api/market/compare',
    { ...payload, ...(mode ? { mode } : {}) },
    {
      headers: mode ? { 'X-App-Mode': mode } : undefined,
      timeout: 25000,
    }
  )
  return res.data
}

export async function fetchMarketTrends({ commodity, state = null, district = null, market = null }) {
  const res = await apiClient.get('/api/market/trends', {
    params: {
      commodity,
      ...(state ? { state } : {}),
      ...(district ? { district } : {}),
      ...(market ? { market } : {}),
    },
    timeout: 20000,
  })
  return res.data
}

export async function getMarketWatchlist(refresh = false, mode = null) {
  const res = await apiClient.get('/api/market/watchlist', {
    params: {
      ...(refresh ? { refresh: true } : {}),
      ...(mode ? { mode } : {}),
    },
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 25000,
  })
  return res.data
}

export async function saveMarketWatchlistItem(payload, mode = null) {
  const res = await apiClient.post(
    '/api/market/watchlist',
    { ...payload, ...(mode ? { mode } : {}) },
    {
      headers: mode ? { 'X-App-Mode': mode } : undefined,
      timeout: 15000,
    }
  )
  return res.data
}

export async function deleteMarketWatchlistItem(itemId, mode = null) {
  const res = await apiClient.delete(`/api/market/watchlist/${encodeURIComponent(itemId)}`, {
    params: mode ? { mode } : undefined,
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 15000,
  })
  return res.data
}

export async function fetchMandiRouteApi(payload, mode = null) {
  const res = await apiClient.post(
    '/api/market/route',
    { ...payload, ...(mode ? { mode } : {}) },
    {
      headers: mode ? { 'X-App-Mode': mode } : undefined,
      timeout: 15000,
    }
  )
  return res.data
}

// ── Backward-compatible wrappers routed exclusively through verified backend endpoints ──

export async function getFullMarketAnalysis(cropOrCommodity = 'Soybean', options = {}) {
  const commodity = String(cropOrCommodity || 'Soybean').replace(/_/g, ' ').trim()
  return fetchSellingDecisionApi({ commodity, ...options })
}

export async function getCropPriceComparison(cropIds = []) {
  const results = await Promise.allSettled(
    cropIds.map((id) => fetchMarketPrices({ commodity: String(id).replace(/_/g, ' '), limit: 20 }))
  )
  return cropIds.map((id, idx) => {
    const data = results[idx]?.status === 'fulfilled' ? results[idx].value : null
    const top = data?.records?.[0]
    return {
      cropId: id,
      name: String(id).replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
      price: top?.price_per_quintal ?? null,
      unit: 'quintal',
      status: data?.status || 'unavailable',
    }
  })
}

export async function getPriceTrend(commodity = 'Soybean', options = {}) {
  const res = await fetchMarketTrends({ commodity: String(commodity).replace(/_/g, ' '), ...options })
  return res?.series || []
}

export async function getNearbyMarkets(commodity = 'Soybean', options = {}) {
  const res = await fetchNearbyMandis({ commodity: String(commodity).replace(/_/g, ' '), ...options })
  return (res?.mandis || []).map((m) => ({
    name: m.market,
    price: m.display_modal_price ?? m.modal_price,
    arrival_date: m.arrival_date,
    distance_km: m.distance_km,
  }))
}

export async function getMarketTiming(commodity = 'Soybean', options = {}) {
  return getFullMarketAnalysis(commodity, options)
}

export async function getDetailedMarketTiming(cropOrCommodity = 'Soybean', options = {}) {
  const cleanName = String(cropOrCommodity || 'Soybean').replace(/_/g, ' ').trim()
  return fetchSellingDecisionApi({
    commodity: cleanName,
    state: options?.state || null,
    district: options?.district || null,
    mode: options?.mode || null,
    transportCost: options?.transportCost ?? null,
    harvestRecordId: options?.harvestRecordId || null,
  })
}

export async function getBestBuyers() {
  const res = await apiClient.get('/api/market/buyers', { timeout: 12000 })
  return res.data
}

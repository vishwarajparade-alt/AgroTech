import apiClient from './api.js'

/** Fetch the crop reference library; pass category and search filters when needed. */
export async function getCropGuides(query = '', category = 'all') {
  const res = await apiClient.get('/api/knowledge/crops', {
    params: { ...(query.trim() ? { q: query.trim() } : {}), ...(category ? { category } : {}) },
  })
  return res.data
}

/** Lightweight catalog used to render all crop, vegetable, and fruit names. */
export async function getCropNames() {
  const res = await apiClient.get('/api/knowledge/names')
  return res.data?.items || []
}

/** Fetch the full agronomic guide for one crop by catalog ID. */
export async function getCropDetail(cropId) {
  const res = await apiClient.get(`/api/knowledge/crops/${encodeURIComponent(cropId)}`)
  return res.data
}

const normalizeCropName = (value = '') => value.toLocaleLowerCase().replace(/[^\p{L}\p{N}]/gu, '')

/** Resolve the saved farmer crop to its full guide, including older name-only profiles. */
export async function getFarmerCropGuide(cropId, cropName) {
  if (cropId) {
    try {
      return await getCropDetail(cropId)
    } catch {
      // A profile saved before crop IDs were added can still resolve by its name.
    }
  }
  if (!cropName?.trim()) return null

  const items = await getCropNames()
  const target = normalizeCropName(cropName)
  const match = items.find((crop) => {
    const candidates = [crop.name, crop.id, crop.local_names]
      .flatMap((value) => String(value || '').split(/[\/|,;]/))
      .map(normalizeCropName)
      .filter(Boolean)
    return candidates.some((candidate) => candidate === target || (candidate.length >= 4 && target.length >= 4 && (candidate.includes(target) || target.includes(candidate))))
  })
  return match ? getCropDetail(match.id) : null
}

import apiClient from './api.js'

function amount(value) {
  const number = Number(value)
  return Number.isFinite(number) && number > 0 ? number : 0
}

function supplied(value) {
  return value !== undefined && value !== null && value !== '' && Number.isFinite(Number(value)) && Number(value) >= 0
}

export function areaAcres(value) {
  const text = String(value || '').trim()
  const match = text.match(/[\d,]+(?:\.\d+)?/)
  if (!match) return null
  const area = Number(match[0].replace(/,/g, ''))
  if (!Number.isFinite(area) || area <= 0) return null
  const unit = text.slice(match.index + match[0].length).toLowerCase()
  if (/\b(ha|hectare|hectares)\b/.test(unit)) return area * 2.47105
  if (!unit || /\b(ac|acre|acres)\b/.test(unit)) return area
  return null
}

export async function getBudgetPriceReference({ crop, district, state }) {
  const response = await apiClient.get('/api/market/budget-reference', {
    params: { commodity: crop, district, state },
    timeout: 20000,
  })
  return response.data
}

export async function getCropBudgetReference({ crop, farmArea, state }) {
  const response = await apiClient.get('/api/crop/budget-reference', {
    params: { crop, farm_area: farmArea, ...(state ? { state } : {}) },
    timeout: 15000,
  })
  return response.data
}

export async function getBudgetCategories() {
  const response = await apiClient.get('/api/budget/categories', { timeout: 10000 })
  return response.data
}

export async function calculateBudgetPlan(payload, mode) {
  const response = await apiClient.post('/api/budget/calculate', { ...payload, ...(mode ? { mode } : {}) }, {
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 15000,
  })
  return response.data
}

export async function getBudgetHistory(mode) {
  const response = await apiClient.get('/api/budget/history', {
    params: mode ? { mode } : undefined,
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 15000,
  })
  return response.data
}

export async function getBudgetDashboard(mode) {
  const response = await apiClient.get('/api/budget/dashboard', {
    params: mode ? { mode } : undefined,
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 15000,
  })
  return response.data
}

export async function saveConfirmedBudgetPlan(payload, mode) {
  const response = await apiClient.post('/api/budget/save', { ...payload, ...(mode ? { mode } : {}) }, {
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 15000,
  })
  return response.data
}

export async function addActualExpenseRecord(payload, mode) {
  const response = await apiClient.put('/api/budget/actual-expenses', { ...payload, ...(mode ? { mode } : {}) }, {
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 15000,
  })
  return response.data
}

export async function compareBudgetRevisions(revisionA, revisionB, mode) {
  const response = await apiClient.get('/api/budget/compare-revisions', {
    params: { revision_a: revisionA, revision_b: revisionB, ...(mode ? { mode } : {}) },
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 15000,
  })
  return response.data
}

export function estimateBudget(inputs = {}) {
  const categories = [
    ['Seeds', inputs.seedCost],
    ['Fertilizer', inputs.fertilizerCost],
    ['Tractor / land preparation', inputs.tractorCost],
    ['Sowing / planting work', inputs.sowingCost],
    ['Labor', inputs.laborCost],
    ['Irrigation', inputs.irrigationCost],
    ['Pesticide', inputs.pesticideCost],
    ['Harvest / threshing', inputs.harvestingCost],
    ['Transport / farm work', inputs.transportCost],
    ['Other costs', inputs.otherCost],
  ]
  const breakdown = categories.map(([name, value]) => ({
    name,
    value: Math.round(amount(value)),
    complete: supplied(value),
  }))
  const enteredItems = breakdown.filter((item) => item.complete)
  const quotedSubtotal = enteredItems.reduce((sum, item) => sum + item.value, 0)
  const totalBudget = amount(inputs.totalBudget)
  const remainingBudget = totalBudget > 0 && enteredItems.length === breakdown.length
    ? totalBudget - quotedSubtotal
    : null
  const acres = areaAcres(inputs.farmArea)
  const incompleteCategories = breakdown.filter((item) => !item.complete).map((item) => item.name)
  const savingsTips = []

  if (incompleteCategories.length) {
    savingsTips.push(`Your quote subtotal is partial. Add any known whole-farm totals for ${incompleteCategories.join(', ')} to complete it; blank values are not counted as free.`)
  } else if (remainingBudget < 0) {
    savingsTips.push(`Entered local quotes are ₹${Math.abs(remainingBudget).toLocaleString('en-IN')} above the selected budget. Compare supplier and labor quotes before committing.`)
  } else {
    savingsTips.push(`Entered local quotes fit within the selected budget. Keep the remaining amount available for unexpected field work.`)
  }
  savingsTips.push('Use current quotes from nearby suppliers for seed, fertilizer, irrigation, and pesticides; the online references are planning guides, not local retail prices.')

  return {
    breakdown,
    quotedSubtotal,
    totalInvestment: quotedSubtotal,
    totalBudget,
    remainingBudget,
    costPerAcre: acres && enteredItems.length === breakdown.length ? Math.round(quotedSubtotal / acres) : null,
    budgetPerAcre: acres && totalBudget ? Math.round(totalBudget / acres) : null,
    incompleteCategories,
    savingsTips,
  }
}

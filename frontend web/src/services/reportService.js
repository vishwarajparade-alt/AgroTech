import apiClient from './api.js'

// Preserved Farmer Report Snapshot APIs
export async function getReports() {
  const response = await apiClient.get('/api/farmer/reports')
  return Array.isArray(response.data) ? response.data : []
}

export async function generateFarmReport(title) {
  const response = await apiClient.post('/api/farmer/reports', { title })
  if (!response.data?.id) throw new Error('The server did not confirm the farm report.')
  return response.data
}

// ── Session 10: Farm Financial Dashboard, Actual Crop Sales, P/L, Budget vs Actual & Exports ──

function buildFilterParams({ startDate, endDate, allocationId, crop } = {}) {
  return {
    ...(startDate ? { start_date: startDate } : {}),
    ...(endDate ? { end_date: endDate } : {}),
    ...(allocationId ? { allocation_id: allocationId } : {}),
    ...(crop ? { crop } : {}),
  }
}

export async function getFinancialDashboard(filters = {}) {
  const res = await apiClient.get('/api/financial/dashboard', {
    params: buildFilterParams(filters),
    timeout: 15000,
  })
  return res.data
}

export async function getCropSales(filters = {}) {
  const res = await apiClient.get('/api/financial/sales', {
    params: buildFilterParams(filters),
    timeout: 12000,
  })
  return res.data
}

export async function recordCropSale(payload) {
  const res = await apiClient.post('/api/financial/sales', payload, { timeout: 15000 })
  return res.data
}

export async function updateCropSale(saleId, payload) {
  const res = await apiClient.put(`/api/financial/sales/${encodeURIComponent(saleId)}`, payload, {
    timeout: 15000,
  })
  return res.data
}

export async function deleteCropSale(saleId, confirmed = true) {
  const res = await apiClient.delete(`/api/financial/sales/${encodeURIComponent(saleId)}`, {
    params: { confirmed },
    timeout: 15000,
  })
  return res.data
}

export async function getBudgetVsActual(filters = {}) {
  const res = await apiClient.get('/api/financial/budget-vs-actual', {
    params: buildFilterParams(filters),
    timeout: 12000,
  })
  return res.data
}

export async function getStructuredFinancialReport({ reportType = 'farm_financial', ...filters } = {}) {
  const res = await apiClient.get('/api/financial/reports', {
    params: {
      report_type: reportType,
      ...buildFilterParams(filters),
    },
    timeout: 15000,
  })
  return res.data
}

export async function downloadFinancialExport({ reportType = 'farm_financial', format = 'csv', ...filters } = {}) {
  const res = await apiClient.get('/api/financial/reports/export', {
    params: {
      report_type: reportType,
      format,
      ...buildFilterParams(filters),
    },
    responseType: 'blob',
    timeout: 25000,
  })
  const mime = format === 'pdf' ? 'application/pdf' : 'text/csv;charset=utf-8'
  const blob = new Blob([res.data], { type: mime })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `agrotech-${reportType}.${format}`
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

export async function getCompleteLifecycleReport({ mode = 'my_farm', ...filters } = {}) {
  const res = await apiClient.get('/api/financial/lifecycle-report', {
    params: {
      ...buildFilterParams(filters),
      ...(mode ? { mode } : {}),
    },
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 20000,
  })
  return res.data
}

export async function downloadLifecycleExport({ format = 'pdf', mode = 'my_farm', ...filters } = {}) {
  const res = await apiClient.get('/api/financial/lifecycle-report/export', {
    params: {
      format,
      ...buildFilterParams(filters),
      ...(mode ? { mode } : {}),
    },
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    responseType: 'blob',
    timeout: 30000,
  })
  const mime = format === 'pdf' ? 'application/pdf' : 'text/csv;charset=utf-8'
  const blob = new Blob([res.data], { type: mime })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `agrotech-farm-lifecycle-report.${format}`
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

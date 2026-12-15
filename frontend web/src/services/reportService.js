import apiClient from './api.js'

export async function getReports() {
  const response = await apiClient.get('/api/farmer/reports')
  return Array.isArray(response.data) ? response.data : []
}

export async function generateFarmReport(title) {
  const response = await apiClient.post('/api/farmer/reports', { title })
  if (!response.data?.id) throw new Error('The server did not confirm the farm report.')
  return response.data
}

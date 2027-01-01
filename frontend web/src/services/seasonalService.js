import apiClient from './api.js'

export async function getSeasonalPlanners(referenceDate, allocationId, mode) {
  const res = await apiClient.get('/api/seasonal/planners', {
    params: {
      ...(referenceDate ? { reference_date: referenceDate } : {}),
      ...(allocationId ? { allocation_id: allocationId } : {}),
      ...(mode ? { mode } : {}),
    },
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 15000,
  })
  return res.data
}

export async function generateCropPlanner(payload, mode) {
  const res = await apiClient.post(
    '/api/seasonal/planners/generate',
    { ...payload, ...(mode ? { mode } : {}) },
    { headers: mode ? { 'X-App-Mode': mode } : undefined, timeout: 15000 }
  )
  return res.data
}

export async function adjustCropSchedule(allocationId, payload, mode) {
  const res = await apiClient.put(
    `/api/seasonal/planners/${encodeURIComponent(allocationId)}/schedule`,
    { ...payload, ...(mode ? { mode } : {}) },
    { headers: mode ? { 'X-App-Mode': mode } : undefined, timeout: 15000 }
  )
  return res.data
}

export async function createCustomTask(payload, mode) {
  const res = await apiClient.post(
    '/api/seasonal/tasks',
    { ...payload, ...(mode ? { mode } : {}) },
    { headers: mode ? { 'X-App-Mode': mode } : undefined, timeout: 15000 }
  )
  return res.data
}

export async function updateFarmingTask(taskId, payload, mode) {
  const res = await apiClient.put(
    `/api/seasonal/tasks/${encodeURIComponent(taskId)}`,
    { ...payload, ...(mode ? { mode } : {}) },
    { headers: mode ? { 'X-App-Mode': mode } : undefined, timeout: 15000 }
  )
  return res.data
}

export async function deleteFarmingTask(taskId, mode) {
  const res = await apiClient.delete(`/api/seasonal/tasks/${encodeURIComponent(taskId)}`, {
    params: mode ? { mode } : undefined,
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 15000,
  })
  return res.data
}

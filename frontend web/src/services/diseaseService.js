import apiClient from './api.js'

export async function analyzeLeafImage(
  file,
  crop = '',
  language = 'English',
  farmerAnswers = {},
  { allocationId = null, plotId = null, model = null, mode = null, weatherCondition = null } = {}
) {
  try {
    const formData = new FormData()
    formData.append('file', file)
    if (crop) formData.append('crop', crop)
    formData.append('language', language)
    formData.append('farmer_answers', JSON.stringify(farmerAnswers || {}))
    if (allocationId && mode !== 'daily_use') formData.append('allocation_id', allocationId)
    if (plotId && mode !== 'daily_use') formData.append('plot_id', plotId)
    if (model) formData.append('model', model)
    if (weatherCondition) formData.append('weather_condition', weatherCondition)
    if (mode) formData.append('mode', mode)
    const res = await apiClient.post('/api/disease/analyze', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
        ...(mode ? { 'X-App-Mode': mode } : {}),
      },
      timeout: 150000,
    })
    return res.data
  } catch (error) {
    const serverDetail = error?.response?.data?.detail
    if (typeof serverDetail === 'string' && serverDetail.trim()) {
      return {
        found: false,
        status: error?.response?.status === 413 ? 'image_too_large' : 'invalid_image',
        message: serverDetail.trim(),
        explanation: 'Please check the uploaded photo requirements (JPEG, PNG, or WebP under 10 MB) and try again.',
        guidance: [
          'Use a clear JPEG, PNG, or WebP photo smaller than 10 MB.',
          'Capture one affected leaf or plant part in natural daylight.',
        ],
      }
    }
    console.error('API call to /api/disease/analyze failed:', error)
    return {
      found: false,
      status: 'error',
      message: 'Could not connect to the AgroTech AI diagnosis server.',
      explanation: 'Please check your internet connection or confirm the AgroTech AI backend service is online, then try again.',
      guidance: [
        'Verify your network connection.',
        'Ensure the AgroTech AI API backend is running.',
        'Try submitting the leaf image again or use the symptom search tab.',
      ],
    }
  }
}

export async function diagnoseBySymptoms({
  crop = '',
  description = '',
  language = 'English',
  allocationId = null,
  plotId = null,
  symptomCategories = [],
  variety = null,
  growthStage = null,
  weatherCondition = null,
  mode = null,
}) {
  try {
    const res = await apiClient.post('/api/disease/diagnose-text', {
      crop,
      description,
      language,
      allocation_id: mode === 'daily_use' ? undefined : (allocationId || undefined),
      plot_id: mode === 'daily_use' ? undefined : (plotId || undefined),
      symptom_categories: symptomCategories?.length ? symptomCategories : undefined,
      variety: variety || undefined,
      growth_stage: growthStage || undefined,
      weather_condition: weatherCondition || undefined,
      ...(mode ? { mode } : {}),
    }, {
      headers: mode ? { 'X-App-Mode': mode } : undefined,
      timeout: 105000,
    })
    return res.data
  } catch (error) {
    console.error('API call to /api/disease/diagnose-text failed:', error)
    return {
      found: false,
      status: 'error',
      message: 'Could not process symptom analysis.',
      explanation: 'Server connection error. Please verify the backend is running.',
      guidance: [
        'Confirm the AgroTech AI API backend is reachable over HTTPS.',
        'Try rephrasing your symptom description.',
      ],
    }
  }
}

export async function searchDiseaseDirectly(query) {
  try {
    const res = await apiClient.get('/api/disease/search', {
      params: { query },
      timeout: 15000,
    })
    return res.data
  } catch (error) {
    console.error('API call to /api/disease/search failed:', error)
    return {
      found: false,
      status: 'error',
      message: `Could not search for disease '${query}'.`,
      suggestions: ['Check server connection and try again.'],
    }
  }
}

export async function getCommonDiseasesList() {
  try {
    const res = await apiClient.get('/api/disease/list', { timeout: 10000 })
    return res.data
  } catch (error) {
    console.warn('Could not load disease list:', error)
    return { crops: [] }
  }
}

export async function getDiseaseHistory({
  allocationId = null,
  plotId = null,
  crop = null,
  limit = 30,
  mode = null,
} = {}) {
  const res = await apiClient.get('/api/disease/history', {
    params: {
      ...(allocationId ? { allocation_id: allocationId } : {}),
      ...(plotId ? { plot_id: plotId } : {}),
      ...(crop ? { crop } : {}),
      ...(mode ? { mode } : {}),
      limit,
    },
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 12000,
  })
  return res.data
}

export async function getDiseaseRecord(recordId, mode = null) {
  const res = await apiClient.get(`/api/disease/history/${encodeURIComponent(recordId)}`, {
    params: mode ? { mode } : undefined,
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 12000,
  })
  return res.data
}

export async function updateDiseaseNotes(recordId, followUpNotes, followUpStatus = null, mode = null) {
  const res = await apiClient.patch(
    `/api/disease/history/${encodeURIComponent(recordId)}/notes`,
    {
      follow_up_notes: followUpNotes,
      ...(followUpStatus ? { follow_up_status: followUpStatus } : {}),
      ...(mode ? { mode } : {}),
    },
    { headers: mode ? { 'X-App-Mode': mode } : undefined, timeout: 12000 }
  )
  return res.data
}

export async function createDiseaseFollowupTask(recordId, payload = {}, mode = null) {
  const res = await apiClient.post(
    `/api/disease/history/${encodeURIComponent(recordId)}/followup-task`,
    { ...payload, ...(mode ? { mode } : {}) },
    { headers: mode ? { 'X-App-Mode': mode } : undefined, timeout: 12000 }
  )
  return res.data
}

export async function fetchPrivateDiseaseImageUrl(imageId) {
  if (!imageId) return null
  const res = await apiClient.get(`/api/disease/images/${encodeURIComponent(imageId)}`, {
    responseType: 'blob',
    timeout: 15000,
  })
  return URL.createObjectURL(res.data)
}

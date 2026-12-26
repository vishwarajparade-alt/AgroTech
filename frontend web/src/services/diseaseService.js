import apiClient from './api.js'

export async function analyzeLeafImage(file, crop = '', language = 'English', farmerAnswers = {}) {
  try {
    const formData = new FormData()
    formData.append('file', file)
    if (crop) formData.append('crop', crop)
    formData.append('language', language)
    formData.append('farmer_answers', JSON.stringify(farmerAnswers || {}))
    const res = await apiClient.post('/api/disease/analyze', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 150000,
    })
    return res.data
  } catch (error) {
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

export async function diagnoseBySymptoms({ crop = '', description = '', language = 'English' }) {
  try {
    const res = await apiClient.post('/api/disease/diagnose-text', {
      crop,
      description,
      language,
    }, { timeout: 105000 })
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

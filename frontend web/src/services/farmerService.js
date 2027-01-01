import apiClient from './api.js'

const defaultProfile = {
  name: 'Ramesh Patil',
  phone: '+91 98765 43210',
  mobile: '9876543210',
  email: 'ramesh.patil@example.com',
  state: 'Maharashtra',
  district: 'Nashik',
  village: 'Sinnar',
  farmArea: '6.4 acres',
  soilType: 'Black Cotton Soil',
  waterAvailability: 'Moderate (borewell + canal)',
  currentCrop: 'Soybean',
  season: 'Kharif 2026',
  language: 'English',
  farmerId: 'MH-NSK-2026-8842',
}

function mergeSavedWeatherLocation(profile) {
  const saved = localStorage.getItem('agrotech_user')
  if (!saved) return profile
  try {
    const previous = JSON.parse(saved)
    if (previous.email && profile.email && previous.email.toLowerCase() !== profile.email.toLowerCase()) {
      return profile
    }
    const sameCrop = previous.currentCrop && profile.currentCrop && previous.currentCrop.toLocaleLowerCase() === profile.currentCrop.toLocaleLowerCase()
    const keepSavedCrop = previous.currentCrop && (!profile.currentCrop || sameCrop)
    return {
      ...profile,
      ...(previous.weatherLocation ? { weatherLocation: previous.weatherLocation } : {}),
      ...(keepSavedCrop ? {
        currentCrop: profile.currentCrop || previous.currentCrop,
        currentCropId: profile.currentCropId || previous.currentCropId,
        selectedCropRequirements: profile.selectedCropRequirements || previous.selectedCropRequirements,
      } : {}),
    }
  } catch {
    return profile
  }
}

export async function getOtpProviderStatus() {
  try {
    const res = await apiClient.get('/api/auth/otp/providers')
    return res.data?.channels || { email: false, sms: false }
  } catch {
    return { email: false, sms: false }
  }
}

export async function requestRegistrationOtp(data) {
  const normalizedData = { ...data, email: data.email.trim().toLowerCase() }
  const res = await apiClient.post('/api/auth/register/request-otp', normalizedData, { timeout: 25000 })
  return res.data
}

export async function verifyRegistrationOtp({ email, mobile, channel, otp }) {
  const res = await apiClient.post('/api/auth/register/verify-otp', {
    email: email ? email.trim().toLowerCase() : undefined,
    mobile: mobile ? mobile.trim() : undefined,
    channel: channel || 'email',
    otp: String(otp || '').trim(),
  })
  if (!res.data?.token || !res.data?.farmer) {
    throw new Error('The server did not confirm your OTP verification.')
  }
  localStorage.setItem('agrotech_token', res.data.token)
  if (res.data.refresh_token) {
    localStorage.setItem('agrotech_refresh_token', res.data.refresh_token)
  }
  localStorage.setItem('agrotech_user', JSON.stringify(res.data.farmer))
  localStorage.setItem('agrotech_registered_email', res.data.farmer.email)
  return res.data.farmer
}

export async function requestForgotPasswordOtp(identifier, channel = 'auto') {
  const res = await apiClient.post('/api/auth/forgot-password/request-otp', {
    identifier: String(identifier || '').trim(),
    channel,
  }, { timeout: 25000 })
  return res.data
}

export async function verifyForgotPasswordOtp(identifier, channel, otp) {
  const res = await apiClient.post('/api/auth/forgot-password/verify-otp', {
    identifier: String(identifier || '').trim(),
    channel,
    otp: String(otp || '').trim(),
  })
  return res.data
}

export async function resetPasswordConfirm({ reset_token, new_password, confirm_password }) {
  const res = await apiClient.post('/api/auth/forgot-password/reset', {
    reset_token,
    new_password,
    confirm_password,
  })
  return res.data
}

export async function changeFarmerPassword({ current_password, new_password, confirm_password }) {
  const res = await apiClient.post('/api/farmer/change-password', {
    current_password,
    new_password,
    confirm_password,
  })
  return res.data
}

export async function registerFarmer(data) {
  return verifyRegistrationOtp(data)
}

export async function loginFarmer(credentials) {
  const normalizedCredentials = { ...credentials, email: credentials.email.trim().toLowerCase() }
  const res = await apiClient.post('/api/auth/login', normalizedCredentials)
  if (!res.data?.token || !res.data?.farmer) {
    throw new Error('The server could not sign you in. Please try again.')
  }
  localStorage.setItem('agrotech_token', res.data.token)
  if (res.data.refresh_token) {
    localStorage.setItem('agrotech_refresh_token', res.data.refresh_token)
  }
  localStorage.setItem('agrotech_user', JSON.stringify(res.data.farmer))
  localStorage.setItem('agrotech_registered_email', res.data.farmer.email)
  return res.data.farmer
}

export async function getProfile() {
  const token = localStorage.getItem('agrotech_token')
  if (!token) {
    throw new Error('Please log in to view your farmer profile.')
  }
  try {
    const res = await apiClient.get('/api/farmer/profile')
    if (res.data) {
      const profile = mergeSavedWeatherLocation(res.data)
      localStorage.setItem('agrotech_user', JSON.stringify(profile))
      return profile
    }
  } catch (error) {
    const status = error?.response?.status
    if (status === 401 || status === 403) {
      throw error
    }
    console.warn('Backend profile fetch failed, using cached authenticated profile:', error)
    const saved = localStorage.getItem('agrotech_user')
    if (saved) {
      try {
        return JSON.parse(saved)
      } catch {
        // ignore malformed cache
      }
    }
    throw error
  }
  throw new Error('Could not load farmer profile.')
}

export async function reverseGeocodeLocation(lat, lon) {
  const res = await apiClient.get('/api/location/reverse-geocode', {
    params: { lat, lon },
    timeout: 10000,
  })
  return res.data
}

export async function getFarmAllocations() {
  const res = await apiClient.get('/api/farmer/allocations')
  return res.data
}

export async function createFarmAllocation(payload) {
  const res = await apiClient.post('/api/farmer/allocations', payload)
  return res.data
}

export async function updateFarmAllocation(allocationId, payload) {
  const res = await apiClient.put(`/api/farmer/allocations/${encodeURIComponent(allocationId)}`, payload)
  return res.data
}

export async function deleteFarmAllocation(allocationId, confirm = false) {
  const res = await apiClient.delete(`/api/farmer/allocations/${encodeURIComponent(allocationId)}`, {
    params: { confirm },
  })
  return res.data
}

export async function getFarmDashboardSummary() {
  const res = await apiClient.get('/api/farmer/dashboard-summary')
  return res.data
}

export async function getFarmPlots() {
  const res = await apiClient.get('/api/farmer/plots')
  return res.data
}

export async function createFarmPlot(payload) {
  const res = await apiClient.post('/api/farmer/plots', payload)
  return res.data
}

export async function updateFarmPlot(plotId, payload) {
  const res = await apiClient.put(`/api/farmer/plots/${encodeURIComponent(plotId)}`, payload)
  return res.data
}

export async function deleteFarmPlot(plotId, confirm = false) {
  const res = await apiClient.delete(`/api/farmer/plots/${encodeURIComponent(plotId)}`, {
    params: { confirm },
  })
  return res.data
}

export async function saveWeatherLocation(location) {
  const saved = localStorage.getItem('agrotech_user')
  let current = defaultProfile
  try {
    if (saved) current = JSON.parse(saved)
  } catch {
    // Replace malformed local profile data with a valid profile below.
  }
  const merged = { ...current, weatherLocation: location }
  // Save locally first so the preference survives refresh even when the API is offline.
  localStorage.setItem('agrotech_user', JSON.stringify(merged))
  try {
    const res = await apiClient.put('/api/farmer/profile', { weatherLocation: location })
    if (res.data) {
      // The server response may belong to its demo profile after a session restart.
      // Never let a weather preference update replace registration fields.
      localStorage.setItem('agrotech_user', JSON.stringify(merged))
      return merged
    }
  } catch (error) {
    console.warn('Weather location sync failed; keeping the saved local preference:', error)
  }
  return merged
}

export async function updateProfile(data) {
  const res = await apiClient.put('/api/farmer/profile', data)
  if (res.data) {
    const profile = mergeSavedWeatherLocation(res.data)
    localStorage.setItem('agrotech_user', JSON.stringify(profile))
    return profile
  }
  throw new Error('Profile update did not return farmer data.')
}

export async function getCropRecommendationHistory() {
  const response = await apiClient.get('/api/farmer/crop-recommendations')
  return Array.isArray(response.data) ? response.data : []
}

export async function getCropRecommendation(recommendationId) {
  if (!recommendationId) throw new Error('A saved crop recommendation ID is required.')
  const response = await apiClient.get(`/api/farmer/crop-recommendations/${encodeURIComponent(recommendationId)}`)
  return response.data
}

export async function saveCropRecommendation(record) {
  const response = await apiClient.post('/api/farmer/crop-recommendations', record)
  return response.data
}

export async function getFarmHistory() {
  const res = await apiClient.get('/api/farmer/history')
  if (!Array.isArray(res.data)) {
    throw new Error('The server returned an invalid farm history response.')
  }
  return res.data
}

export async function addFarmHistory(record) {
  const res = await apiClient.post('/api/farmer/history', record)
  if (!res.data?.id) {
    throw new Error('The server did not confirm the season record.')
  }
  return res.data
}

export async function getCropChangeProposals(mode) {
  const res = await apiClient.get('/api/farmer/crop-changes', {
    params: mode ? { mode } : undefined,
    headers: mode ? { 'X-App-Mode': mode } : undefined,
  })
  return Array.isArray(res.data?.proposals) ? res.data.proposals : []
}

export async function previewCropChange(payload, mode) {
  const res = await apiClient.post('/api/farmer/crop-changes/preview', payload, {
    headers: mode ? { 'X-App-Mode': mode } : undefined,
  })
  return res.data
}

export async function updateCropChangeProposal(proposalId, payload, mode) {
  const res = await apiClient.put(`/api/farmer/crop-changes/${encodeURIComponent(proposalId)}`, payload, {
    headers: mode ? { 'X-App-Mode': mode } : undefined,
  })
  return res.data
}

export async function approveCropChangeProposal(proposalId, { confirmed = false, mode } = {}) {
  const res = await apiClient.post(
    `/api/farmer/crop-changes/${encodeURIComponent(proposalId)}/approve`,
    { confirmed, ...(mode ? { mode } : {}) },
    { headers: mode ? { 'X-App-Mode': mode } : undefined }
  )
  return res.data
}

export async function rejectCropChangeProposal(proposalId, { reason, mode } = {}) {
  const res = await apiClient.post(
    `/api/farmer/crop-changes/${encodeURIComponent(proposalId)}/reject`,
    { ...(reason ? { reason } : {}), ...(mode ? { mode } : {}) },
    { headers: mode ? { 'X-App-Mode': mode } : undefined }
  )
  return res.data
}


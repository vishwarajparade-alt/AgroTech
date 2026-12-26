import apiClient, { mockResponse } from './api.js'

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
      return previous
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
  try {
    const res = await apiClient.get('/api/farmer/profile')
    if (res.data) {
      const profile = mergeSavedWeatherLocation(res.data)
      localStorage.setItem('agrotech_user', JSON.stringify(profile))
      return profile
    }
  } catch (error) {
    console.warn('Backend profile fetch failed, using local profile:', error)
  }

  const saved = localStorage.getItem('agrotech_user')
  if (saved) {
    try {
      return JSON.parse(saved)
    } catch {
      // fallback
    }
  }
  const res = await mockResponse(defaultProfile)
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
  try {
    const res = await apiClient.put('/api/farmer/profile', data)
    if (res.data) {
      const profile = { ...mergeSavedWeatherLocation(res.data), ...data }
      localStorage.setItem('agrotech_user', JSON.stringify(profile))
      return profile
    }
  } catch (error) {
    console.warn('Backend profile update failed, updating local state:', error)
  }

  const saved = localStorage.getItem('agrotech_user')
  const current = saved ? JSON.parse(saved) : defaultProfile
  const merged = { ...current, ...data }
  localStorage.setItem('agrotech_user', JSON.stringify(merged))
  return merged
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


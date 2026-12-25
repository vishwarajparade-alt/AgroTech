import axios from 'axios'

const RAW_API_URL = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

// Trim whitespace/trailing slashes so relative endpoints always join cleanly.
export const API_BASE_URL = String(RAW_API_URL).trim().replace(/\/+$/, '')

export const isProductionMissingBackendUrl = () => {
  if (typeof window === 'undefined') return false
  const isPublicHttps = window.location.protocol === 'https:' && !/^(localhost|127\.0\.0\.1)$/i.test(window.location.hostname)
  const pointsToLocal = /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(API_BASE_URL)
  return isPublicHttps && pointsToLocal
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
  headers: { 'Content-Type': 'application/json' },
})

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('agrotech_token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  if (config.data instanceof FormData) {
    // Allow Axios/browser to send multipart/form-data with boundary instead of the JSON default.
    config.headers['Content-Type'] = 'multipart/form-data'
  }
  return config
})

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    // Turn raw Axios "Network Error" / timeout failures into clear, actionable messages
    if (!error?.response) {
      if (isProductionMissingBackendUrl()) {
        error.message =
          'Backend API URL (VITE_API_BASE_URL) is not configured for this production site. Connect the deployed HTTPS FastAPI URL in Vercel.'
      } else if (error?.code === 'ECONNABORTED') {
        error.message =
          'The server took too long to respond (waking up or slow network). Please try again in a few seconds.'
      } else {
        error.message =
          'Unable to connect to the AgroTech AI server. Check your internet connection or try again shortly.'
      }
    }
    return Promise.reject(error)
  }
)

/**
 * Wraps a mock-data resolver so every service function returns a Promise,
 * matching the shape callers will use once real Axios calls replace them.
 */
export function mockResponse(data, delayMs = 350) {
  return new Promise((resolve) => setTimeout(() => resolve({ data }), delayMs))
}

export default apiClient

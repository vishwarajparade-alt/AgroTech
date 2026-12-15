import axios from 'axios'

// Base URL for the future FastAPI backend. Swap via VITE_API_BASE_URL at build time.
export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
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
    // Centralized place to handle 401s, network errors, etc. once the
    // real backend is connected.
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

import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { registerFarmer, loginFarmer } from '../services/farmerService.js'
import apiClient, { clearAuthSession } from '../services/api.js'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => {
    try {
      const raw = localStorage.getItem('agrotech_user')
      return raw ? JSON.parse(raw) : null
    } catch {
      return null
    }
  })

  const navigate = useNavigate()
  const location = useLocation()

  useEffect(() => {
    try {
      if (user) {
        localStorage.setItem('agrotech_user', JSON.stringify(user))
      } else {
        localStorage.removeItem('agrotech_user')
      }
    } catch { /* ignore */ }
  }, [user])

  const handleSessionExpired = useCallback(() => {
    setUser(null)
    const p = location.pathname || '/'
    if (!['/login', '/register', '/forgot-password'].includes(p)) {
      navigate('/login', {
        replace: true,
        state: { from: location, sessionExpired: true },
      })
    }
  }, [location, navigate])

  useEffect(() => {
    window.addEventListener('agrotech:session-expired', handleSessionExpired)
    return () => window.removeEventListener('agrotech:session-expired', handleSessionExpired)
  }, [handleSessionExpired])

  // Proactively verify or refresh any persisted bearer token on mount (never uses fake login).
  useEffect(() => {
    let active = true
    const token = localStorage.getItem('agrotech_token')
    if (!token) return undefined

    apiClient
      .get('/api/auth/session', { timeout: 10000 })
      .then((res) => {
        if (active && res.data?.farmer) {
          setUser(res.data.farmer)
        }
      })
      .catch((err) => {
        // 401 is handled by apiClient interceptor (refresh first, otherwise clear & redirect).
        // Ignore transient network errors so offline browsing doesn't clear local profile state.
        if (err?.response?.status === 401 && active) {
          setUser(null)
        }
      })

    return () => {
      active = false
    }
  }, [])

  const login = async (credentials) => {
    const farmer = await loginFarmer(credentials)
    setUser(farmer)
    return farmer
  }

  const register = async (data) => {
    const farmer = await registerFarmer(data)
    setUser(farmer)
    return farmer
  }

  const completeOtpRegistration = (farmer) => {
    setUser(farmer)
    return farmer
  }

  const updateUserProfile = (updatedProfile) => {
    setUser((prev) => ({ ...prev, ...updatedProfile }))
  }

  const logout = () => {
    clearAuthSession(false)
    setUser(null)
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: !!user,
        login,
        register,
        completeOtpRegistration,
        logout,
        updateUserProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within an AuthProvider')
  return ctx
}

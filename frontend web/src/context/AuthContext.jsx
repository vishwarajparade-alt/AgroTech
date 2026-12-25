import { createContext, useContext, useEffect, useState } from 'react'
import { registerFarmer, loginFarmer } from '../services/farmerService.js'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => {
    const raw = localStorage.getItem('agrotech_user')
    return raw ? JSON.parse(raw) : null
  })

  useEffect(() => {
    if (user) {
      localStorage.setItem('agrotech_user', JSON.stringify(user))
    } else {
      localStorage.removeItem('agrotech_user')
    }
  }, [user])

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
    localStorage.removeItem('agrotech_token')
    localStorage.removeItem('agrotech_user')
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

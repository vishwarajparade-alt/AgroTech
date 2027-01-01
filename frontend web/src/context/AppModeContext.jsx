import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { useAuth } from './AuthContext.jsx'
import { updateProfile } from '../services/farmerService.js'

export const APP_MODES = {
  DAILY_USE: 'daily_use',
  MY_FARM: 'my_farm',
}

const STORAGE_KEY = 'agrotech_app_mode'
const AppModeContext = createContext(null)

function normalizeMode(raw) {
  return raw === APP_MODES.MY_FARM ? APP_MODES.MY_FARM : raw === APP_MODES.DAILY_USE ? APP_MODES.DAILY_USE : null
}

function getInitialMode(user) {
  const prefMode = normalizeMode(user?.preferences?.appMode || user?.appMode)
  if (prefMode) return prefMode
  try {
    const saved = normalizeMode(localStorage.getItem(STORAGE_KEY))
    if (saved) return saved
  } catch {
    // ignore storage failures
  }
  const hasSavedFarm =
    Number(user?.totalFarmAcres || 0) > 0 ||
    (Array.isArray(user?.allocations) && user.allocations.length > 0)
  return hasSavedFarm ? APP_MODES.MY_FARM : APP_MODES.DAILY_USE
}

export function AppModeProvider({ children }) {
  const { user, updateUserProfile } = useAuth()
  const [appMode, setAppModeState] = useState(() => getInitialMode(user))
  const [syncingMode, setSyncingMode] = useState(false)

  // Hydrate preference from backend farmer profile when user logs in or reset to Daily Use on logout
  useEffect(() => {
    if (!user) {
      setAppModeState(APP_MODES.DAILY_USE)
      return
    }
    const prefMode = normalizeMode(user?.preferences?.appMode || user?.appMode)
    if (prefMode) {
      setAppModeState(prefMode)
      try {
        localStorage.setItem(STORAGE_KEY, prefMode)
      } catch {
        // ignore storage errors
      }
      return
    }
    const hasSavedFarm =
      Number(user?.totalFarmAcres || 0) > 0 ||
      (Array.isArray(user?.allocations) && user.allocations.length > 0)
    setAppModeState(hasSavedFarm ? APP_MODES.MY_FARM : APP_MODES.DAILY_USE)
  }, [user, user?.id, user?.email, user?.preferences?.appMode, user?.appMode])

  const setAppMode = useCallback(
    async (nextMode) => {
      const normalized = normalizeMode(nextMode) || APP_MODES.DAILY_USE
      setAppModeState(normalized)
      try {
        localStorage.setItem(STORAGE_KEY, normalized)
      } catch {
        // ignore storage errors
      }

      const hasToken = Boolean(typeof window !== 'undefined' && localStorage.getItem('agrotech_token'))
      if (user && hasToken) {
        updateUserProfile({
          appMode: normalized,
          preferences: {
            ...user.preferences,
            appMode: normalized,
          },
        })
        setSyncingMode(true)
        try {
          await updateProfile({ appMode: normalized })
        } catch {
          // Preserve local preference even when offline; never interrupt mode switching or auth.
        } finally {
          setSyncingMode(false)
        }
      }
    },
    [updateUserProfile, user]
  )

  return (
    <AppModeContext.Provider
      value={{
        appMode,
        isDailyUse: appMode === APP_MODES.DAILY_USE,
        isMyFarm: appMode === APP_MODES.MY_FARM,
        setAppMode,
        syncingMode,
      }}
    >
      {children}
    </AppModeContext.Provider>
  )
}

export function useAppMode() {
  const ctx = useContext(AppModeContext)
  if (!ctx) throw new Error('useAppMode must be used within an AppModeProvider')
  return ctx
}

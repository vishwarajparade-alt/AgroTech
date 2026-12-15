import { createContext, useContext, useEffect, useState } from 'react'

const LanguageContext = createContext(null)

export const SUPPORTED_LANGUAGES = [
  { code: 'en', label: 'English', nativeName: 'English' },
  { code: 'mr', label: 'मराठी', nativeName: 'मराठी' },
  { code: 'hi', label: 'हिंदी', nativeName: 'हिंदी' },
]

export function normalizeLang(val) {
  if (!val) return 'en'
  const s = String(val).trim().toLowerCase()
  if (s.startsWith('mar') || s === 'mr' || s.startsWith('मराठी')) return 'mr'
  if (s.startsWith('hin') || s === 'hi' || s.startsWith('हिंदी') || s.startsWith('हिन्दी')) return 'hi'
  return 'en'
}

export function LanguageProvider({ children }) {
  const [lang, setLangState] = useState(() => {
    try {
      const saved = localStorage.getItem('agrotech_language')
      if (saved) return normalizeLang(saved)
      const user = localStorage.getItem('agrotech_user')
      if (user) {
        const parsed = JSON.parse(user)
        if (parsed?.language) return normalizeLang(parsed.language)
      }
    } catch {
      // fallback
    }
    return 'en'
  })

  const setLanguage = (newLang) => {
    const normalized = normalizeLang(newLang)
    setLangState(normalized)
    try {
      localStorage.setItem('agrotech_language', normalized)
      // Also sync chat language preference
      localStorage.setItem('agrotech_chat_language', normalized === 'mr' ? 'Marathi' : normalized === 'hi' ? 'Hindi' : 'English')
    } catch {
      // ignore storage errors
    }
  }

  return (
    <LanguageContext.Provider value={{ lang, setLanguage, languages: SUPPORTED_LANGUAGES }}>
      {children}
    </LanguageContext.Provider>
  )
}

export function useLanguage() {
  const ctx = useContext(LanguageContext)
  if (!ctx) {
    throw new Error('useLanguage must be used within LanguageProvider')
  }
  return ctx
}

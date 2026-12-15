import { useState } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import { Bot, X } from 'lucide-react'

export default function FloatingAssistant() {
  const [hint, setHint] = useState(false)
  const navigate = useNavigate()
  const { pathname } = useLocation()

  if (pathname === '/ai-chat') return null

  return (
    <div className="fixed bottom-20 right-5 z-40 flex flex-col items-end gap-3 sm:bottom-6 sm:right-6">
      <AnimatePresence>
        {hint && (
          <motion.div
            initial={{ opacity: 0, y: 8, scale: 0.95 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 8, scale: 0.95 }}
            className="glass-strong flex items-center gap-2 rounded-2xl px-4 py-2.5 text-xs font-semibold text-ink shadow-card"
          >
            Ask AgroTech AI anything
            <button onClick={() => setHint(false)} className="text-ink-soft hover:text-ink">
              <X className="h-3 w-3" />
            </button>
          </motion.div>
        )}
      </AnimatePresence>
      <motion.button
        whileHover={{ scale: 1.08 }}
        whileTap={{ scale: 0.94 }}
        onMouseEnter={() => setHint(true)}
        onClick={() => navigate('/ai-chat')}
        className="animate-pulse-ring flex h-14 w-14 items-center justify-center rounded-full bg-agri text-[var(--app-bg)]"
        aria-label="Open AI Chat"
      >
        <Bot className="h-6 w-6" />
      </motion.button>
    </div>
  )
}

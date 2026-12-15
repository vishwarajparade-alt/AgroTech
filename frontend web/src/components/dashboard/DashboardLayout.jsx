import { useState } from 'react'
import { motion } from 'framer-motion'
import { Outlet, useLocation } from 'react-router-dom'
import Sidebar from './Sidebar.jsx'
import TopBar from './TopBar.jsx'
import RightPanel from './RightPanel.jsx'
import FloatingAssistant from './FloatingAssistant.jsx'
import MobileBottomNav from './MobileBottomNav.jsx'
import AutoLocalizer from './AutoLocalizer.jsx'

// Pages where the right context panel doesn't add value (full-width workspaces).
const NO_RIGHT_PANEL = ['/ai-chat', '/decision-engine']

export default function DashboardLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const { pathname } = useLocation()
  const showRightPanel = !NO_RIGHT_PANEL.includes(pathname)

  return (
    <AutoLocalizer>
    <div className="bg-app flex min-h-screen">
      <Sidebar open={sidebarOpen} onClose={() => setSidebarOpen(false)} />

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar onMenuClick={() => setSidebarOpen(true)} />

        <div className="flex min-w-0 flex-1">
          <motion.main key={pathname} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.28 }} className="min-w-0 flex-1 px-4 pb-24 pt-5 sm:px-6 lg:px-8 lg:pb-8">
            <Outlet />
          </motion.main>
          {showRightPanel && <RightPanel />}
        </div>
      </div>

      <FloatingAssistant />
      <MobileBottomNav />
    </div>
    </AutoLocalizer>
  )
}

import { Routes, Route, Navigate } from 'react-router-dom'
import { MotionConfig } from 'framer-motion'
import { AuthProvider } from './context/AuthContext.jsx'
import { AppModeProvider } from './context/AppModeContext.jsx'
import { ToastProvider } from './components/shared/Toast.jsx'
import { LanguageProvider } from './context/LanguageContext.jsx'
import { ThemeProvider } from './context/ThemeContext.jsx'

import LandingPage from './pages/LandingPage.jsx'
import LoginPage from './pages/auth/LoginPage.jsx'
import RegisterPage from './pages/auth/RegisterPage.jsx'
import ForgotPasswordPage from './pages/auth/ForgotPasswordPage.jsx'
import NotFoundPage from './pages/NotFoundPage.jsx'

import DashboardLayout from './components/dashboard/DashboardLayout.jsx'
import Overview from './components/dashboard/Overview.jsx'
import ChatPanel from './components/dashboard/ChatPanel.jsx'
import DecisionEngine from './components/dashboard/DecisionEngine.jsx'
import CropRecommendationPage from './pages/dashboard/CropRecommendationPage.jsx'

import ProfilePage from './pages/dashboard/ProfilePage.jsx'
import DiseaseDetectionPage from './pages/dashboard/DiseaseDetectionPage.jsx'
import WeatherPage from './pages/dashboard/WeatherPage.jsx'
import CropIntelligencePage from './pages/dashboard/CropIntelligencePage.jsx'
import BudgetOptimizerPage from './pages/dashboard/BudgetOptimizerPage.jsx'
import SeasonalPlannerPage from './pages/dashboard/SeasonalPlannerPage.jsx'
import CultivationGuidePage from './pages/dashboard/CultivationGuidePage.jsx'
import HarvestPlannerPage from './pages/dashboard/HarvestPlannerPage.jsx'
import MarketAnalysisPage from './pages/dashboard/MarketAnalysisPage.jsx'
import MarketTimingPage from './pages/dashboard/MarketTimingPage.jsx'
import BestBuyerPage from './pages/dashboard/BestBuyerPage.jsx'
import BuyerDetailPage from './pages/dashboard/BuyerDetailPage.jsx'
import GovernmentSchemesPage from './pages/dashboard/GovernmentSchemesPage.jsx'
import FarmHistoryPage from './pages/dashboard/FarmHistoryPage.jsx'
import ProposalsPage from './pages/dashboard/ProposalsPage.jsx'
import ReportsPage from './pages/dashboard/ReportsPage.jsx'
import SettingsPage from './pages/dashboard/SettingsPage.jsx'

import AdminLayout from './components/admin/AdminLayout.jsx'
import AdminOverviewPage from './pages/admin/AdminOverviewPage.jsx'
import AdminFarmersPage from './pages/admin/AdminFarmersPage.jsx'
import AdminCropsPage from './pages/admin/AdminCropsPage.jsx'
import AdminDiseasesPage from './pages/admin/AdminDiseasesPage.jsx'
import AdminMarketPage from './pages/admin/AdminMarketPage.jsx'
import AdminSchemesPage from './pages/admin/AdminSchemesPage.jsx'

export default function App() {
  return (
    <ThemeProvider>
      <MotionConfig reducedMotion="user">
        <AuthProvider>
          <AppModeProvider>
          <LanguageProvider>
            <ToastProvider>
              <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/forgot-password" element={<ForgotPasswordPage />} />

            {/* Farmer AI workspace — one shared layout, many top-level routes */}
            <Route element={<DashboardLayout />}>
              <Route path="/dashboard" element={<Overview />} />
              <Route path="/ai-chat" element={<ChatPanel />} />
              <Route path="/decision-engine" element={<DecisionEngine />} />
              <Route path="/crop-recommendation" element={<CropRecommendationPage />} />
              <Route path="/dashboard/crop-recommendation" element={<Navigate to="/crop-recommendation" replace />} />
              <Route path="/disease-detection" element={<DiseaseDetectionPage />} />
              <Route path="/weather" element={<WeatherPage />} />
              {/* Soil Health was removed; keep old bookmarks from reaching a 404 page. */}
              <Route path="/soil-analysis" element={<Navigate to="/dashboard" replace />} />
              <Route path="/budget" element={<BudgetOptimizerPage />} />
              <Route path="/crop-intelligence" element={<CropIntelligencePage />} />
              <Route path="/crop-success" element={<Navigate to="/crop-intelligence?tab=success" replace />} />
              <Route path="/risk-index" element={<Navigate to="/crop-intelligence?tab=risk" replace />} />
              <Route path="/seasonal-planner" element={<SeasonalPlannerPage />} />
              <Route path="/cultivation-guide" element={<CultivationGuidePage />} />
              <Route path="/harvest-planner" element={<HarvestPlannerPage />} />
              <Route path="/market-analysis" element={<MarketAnalysisPage />} />
              <Route path="/market-timing" element={<MarketTimingPage />} />
              <Route path="/best-buyer" element={<BestBuyerPage />} />
              <Route path="/best-buyer/:id" element={<BuyerDetailPage />} />
              <Route path="/government-schemes" element={<GovernmentSchemesPage />} />
              <Route path="/history" element={<FarmHistoryPage />} />
              <Route path="/proposals" element={<ProposalsPage />} />
              <Route path="/reports" element={<ReportsPage />} />
              <Route path="/profile" element={<ProfilePage />} />
              <Route path="/settings" element={<SettingsPage />} />
            </Route>

            {/* Admin panel */}
            <Route path="/admin" element={<AdminLayout />}>
              <Route index element={<AdminOverviewPage />} />
              <Route path="farmers" element={<AdminFarmersPage />} />
              <Route path="crops" element={<AdminCropsPage />} />
              <Route path="diseases" element={<AdminDiseasesPage />} />
              <Route path="market" element={<AdminMarketPage />} />
              <Route path="schemes" element={<AdminSchemesPage />} />
            </Route>

            <Route path="*" element={<NotFoundPage />} />
              </Routes>
            </ToastProvider>
          </LanguageProvider>
          </AppModeProvider>
        </AuthProvider>
      </MotionConfig>
    </ThemeProvider>
  )
}


import { useEffect, useState } from 'react'
import { Users, Activity, MessageSquare, Bug, Sprout, FileBarChart } from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import StatsCard from '../../components/shared/StatsCard.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { getAdminOverview } from '../../services/adminService.js'

export default function AdminOverviewPage() {
  const [data, setData] = useState(null)

  useEffect(() => {
    getAdminOverview().then(setData)
  }, [])

  if (!data) return <PageLoader label="Loading fleet overview…" />

  const stats = [
    { icon: Users, label: 'Total Farmers', value: data.totalFarmers, tone: 'from-earth to-olive' },
    { icon: Activity, label: 'Active Users', value: data.activeUsers, tone: 'from-emerald to-forest' },
    { icon: MessageSquare, label: 'AI Requests', value: data.aiRequests.toLocaleString('en-IN'), tone: 'from-sky to-emerald' },
    { icon: Bug, label: 'Disease Scans', value: data.diseaseScans, tone: 'from-wheat to-earth' },
    { icon: Sprout, label: 'Crop Recommendations', value: data.cropRecommendations, tone: 'from-olive to-forest' },
    { icon: FileBarChart, label: 'Reports Generated', value: data.reportsGenerated, tone: 'from-sky to-forest' },
  ]

  return (
    <div>
      <SectionHeader
        eyebrow="Admin"
        title="Cooperative-wide overview"
        description="Fleet-level view of every farmer using AgroTech AI."
      />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-3">
        {stats.map((s) => (
          <StatsCard key={s.label} {...s} />
        ))}
      </div>
    </div>
  )
}

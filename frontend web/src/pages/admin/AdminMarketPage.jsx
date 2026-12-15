import { useEffect, useState } from 'react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import AdminTable from '../../components/admin/AdminTable.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { getAdminMarket } from '../../services/adminService.js'

const columns = [
  { key: 'crop', label: 'Crop' },
  { key: 'mandi', label: 'Mandi' },
  { key: 'price', label: 'Price' },
  { key: 'updated', label: 'Last Updated' },
]

export default function AdminMarketPage() {
  const [rows, setRows] = useState([])
  useEffect(() => { getAdminMarket().then(setRows) }, [])
  if (!rows.length) return <PageLoader label="Loading market data…" />
  return (
    <div>
      <SectionHeader eyebrow="Manage" title="Market Data" description="Live price feeds powering the Market Analysis module." />
      <AdminTable columns={columns} rows={rows} />
    </div>
  )
}

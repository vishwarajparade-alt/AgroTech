import { useEffect, useState } from 'react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import AdminTable from '../../components/admin/AdminTable.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { getAdminCrops } from '../../services/adminService.js'

const columns = [
  { key: 'name', label: 'Crop' },
  { key: 'season', label: 'Season' },
  { key: 'avgYield', label: 'Avg. Yield' },
  { key: 'farmersGrowing', label: 'Farmers Growing' },
]

export default function AdminCropsPage() {
  const [rows, setRows] = useState([])
  useEffect(() => { getAdminCrops().then(setRows) }, [])
  if (!rows.length) return <PageLoader label="Loading crop data…" />
  return (
    <div>
      <SectionHeader eyebrow="Manage" title="Crops" description="Crop models available across the platform." />
      <AdminTable columns={columns} rows={rows} />
    </div>
  )
}

import { useEffect, useState } from 'react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import AdminTable from '../../components/admin/AdminTable.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { getAdminFarmers } from '../../services/adminService.js'

const columns = [
  { key: 'name', label: 'Farmer' },
  { key: 'village', label: 'Village' },
  { key: 'farmArea', label: 'Farm Area' },
  { key: 'successScore', label: 'Success Score' },
  {
    key: 'status',
    label: 'Status',
    render: (r) => (
      <span className={`rounded-full px-2.5 py-1 text-[10px] font-bold ${r.status === 'Active' ? 'bg-emerald/15 text-agri' : 'bg-wheat/12 text-lime'}`}>
        {r.status}
      </span>
    ),
  },
]

export default function AdminFarmersPage() {
  const [rows, setRows] = useState([])
  useEffect(() => { getAdminFarmers().then(setRows) }, [])
  if (!rows.length) return <PageLoader label="Loading farmers…" />
  return (
    <div>
      <SectionHeader eyebrow="Manage" title="Farmers" description="Every registered farmer in your cooperative." />
      <AdminTable columns={columns} rows={rows} />
    </div>
  )
}

import { useEffect, useState } from 'react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import AdminTable from '../../components/admin/AdminTable.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { getAdminSchemes } from '../../services/adminService.js'

const columns = [
  { key: 'name', label: 'Scheme' },
  { key: 'applications', label: 'Applications' },
  { key: 'approved', label: 'Approved' },
  {
    key: 'rate',
    label: 'Approval Rate',
    render: (r) => `${Math.round((r.approved / r.applications) * 100)}%`,
  },
]

export default function AdminSchemesPage() {
  const [rows, setRows] = useState([])
  useEffect(() => { getAdminSchemes().then(setRows) }, [])
  if (!rows.length) return <PageLoader label="Loading scheme data…" />
  return (
    <div>
      <SectionHeader eyebrow="Manage" title="Government Schemes" description="Scheme applications tracked across your cooperative." />
      <AdminTable columns={columns} rows={rows} />
    </div>
  )
}

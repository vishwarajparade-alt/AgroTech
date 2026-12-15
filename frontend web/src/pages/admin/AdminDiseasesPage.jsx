import { useEffect, useState } from 'react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import AdminTable from '../../components/admin/AdminTable.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { getAdminDiseases } from '../../services/adminService.js'

const SEVERITY_TONE = { Low: 'bg-emerald/15 text-agri', Medium: 'bg-wheat/12 text-lime', High: 'bg-danger/12 text-danger' }

const columns = [
  { key: 'name', label: 'Disease' },
  { key: 'crop', label: 'Crop' },
  { key: 'casesThisMonth', label: 'Cases This Month' },
  {
    key: 'severity',
    label: 'Severity',
    render: (r) => <span className={`rounded-full px-2.5 py-1 text-[10px] font-bold ${SEVERITY_TONE[r.severity]}`}>{r.severity}</span>,
  },
]

export default function AdminDiseasesPage() {
  const [rows, setRows] = useState([])
  useEffect(() => { getAdminDiseases().then(setRows) }, [])
  if (!rows.length) return <PageLoader label="Loading disease data…" />
  return (
    <div>
      <SectionHeader eyebrow="Manage" title="Diseases" description="Detected disease trends across your cooperative." />
      <AdminTable columns={columns} rows={rows} />
    </div>
  )
}

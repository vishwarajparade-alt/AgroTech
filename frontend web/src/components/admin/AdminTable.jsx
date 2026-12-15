import GlassCard from '../shared/GlassCard.jsx'

/**
 * columns: [{ key, label, render?(row) }]
 */
export default function AdminTable({ columns, rows }) {
  return (
    <GlassCard className="overflow-x-auto p-0">
      <table className="w-full min-w-[560px] text-sm">
        <thead>
          <tr className="border-b border-[var(--app-border)] bg-[var(--app-bg)] text-left text-xs text-ink-soft">
            {columns.map((c) => (
              <th key={c.key} className="px-5 py-3 font-medium">{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className="border-b border-[var(--app-border)] last:border-0 hover:bg-[var(--app-bg)]">
              {columns.map((c) => (
                <td key={c.key} className="px-5 py-3 text-ink">
                  {c.render ? c.render(row) : row[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </GlassCard>
  )
}

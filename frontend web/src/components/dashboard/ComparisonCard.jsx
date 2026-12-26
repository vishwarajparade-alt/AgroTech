import { useState } from 'react'
import { Award, Check, CheckCircle2, ChevronDown, ChevronUp, AlertTriangle, Copy, HelpCircle, Scale, Coins, Sprout } from 'lucide-react'

function renderInlineFormatting(text) {
  const parts = String(text || '').split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^)\s]+\))/g)
  return parts.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={i} className="font-semibold text-ink">{part.slice(2, -2)}</strong>
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return <code key={i} className="rounded bg-[var(--app-bg)] px-1.5 py-0.5 text-[12px] font-mono text-agri border border-[var(--app-border)]/70">{part.slice(1, -1)}</code>
    }
    const linkMatch = part.match(/^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/)
    if (linkMatch) {
      return (
        <a
          key={i}
          href={linkMatch[2]}
          target="_blank"
          rel="noopener noreferrer"
          className="font-medium text-agri underline underline-offset-2 hover:opacity-80"
        >
          {linkMatch[1]}
        </a>
      )
    }
    return <span key={i}>{part}</span>
  })
}

const renderInlineBold = renderInlineFormatting

function CodeBlock({ language, code }) {
  const [copied, setCopied] = useState(false)
  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch { /* ignore */ }
  }
  return (
    <div className="my-2.5 overflow-hidden rounded-xl border border-[var(--app-border)] bg-[#0f172a] text-slate-100 shadow-xs">
      <div className="flex items-center justify-between border-b border-white/10 bg-white/5 px-3 py-1.5 text-[11px] font-mono text-slate-300">
        <span>{language || 'code'}</span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-sans font-medium text-slate-200 hover:bg-white/10 transition-colors"
        >
          {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 text-xs leading-relaxed font-mono">
        <code>{code}</code>
      </pre>
    </div>
  )
}

export function FormattedMessageContent({ text, isUser = false }) {
  if (isUser || !text) {
    return <div className="whitespace-pre-line">{text}</div>
  }

  const lines = String(text).split('\n')
  const blocks = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]
    const trimmed = line.trim()

    // Fenced code block ```lang
    if (trimmed.startsWith('```')) {
      const lang = trimmed.slice(3).trim()
      const codeLines = []
      i += 1
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        codeLines.push(lines[i])
        i += 1
      }
      if (i < lines.length && lines[i].trim().startsWith('```')) i += 1
      blocks.push({ type: 'code', language: lang, code: codeLines.join('\n'), key: `code-${i}` })
      continue
    }

    // Markdown table block
    if (trimmed.startsWith('|') && i + 1 < lines.length && /^\s*\|?[\s:-]+\|/.test(lines[i + 1])) {
      const tableLines = []
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        tableLines.push(lines[i].trim())
        i += 1
      }
      const parseCells = (row) => row.replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim())
      const headers = parseCells(tableLines[0])
      const bodyRows = tableLines.slice(2).map(parseCells)
      blocks.push({ type: 'table', headers, bodyRows, key: `tbl-${i}` })
      continue
    }

    if (trimmed.startsWith('#### ')) {
      blocks.push({ type: 'h4', text: trimmed.slice(5), key: `h4-${i}` })
      i += 1
      continue
    }
    if (trimmed.startsWith('### ')) {
      blocks.push({ type: 'h3', text: trimmed.slice(4), key: `h3-${i}` })
      i += 1
      continue
    }
    if (trimmed.startsWith('## ')) {
      blocks.push({ type: 'h2', text: trimmed.slice(3), key: `h2-${i}` })
      i += 1
      continue
    }
    if (trimmed.startsWith('# ')) {
      blocks.push({ type: 'h2', text: trimmed.slice(2), key: `h1-${i}` })
      i += 1
      continue
    }
    if (trimmed.startsWith('> ')) {
      const quoteLines = []
      while (i < lines.length && lines[i].trim().startsWith('> ')) {
        quoteLines.push(lines[i].trim().slice(2))
        i += 1
      }
      blocks.push({ type: 'quote', text: quoteLines.join(' '), key: `qt-${i}` })
      continue
    }
    if (/^\s*[-•*]\s+/.test(line)) {
      const items = []
      while (i < lines.length && /^\s*[-•*]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-•*]\s+/, '').trim())
        i += 1
      }
      blocks.push({ type: 'ul', items, key: `ul-${i}` })
      continue
    }
    if (/^\s*\d+\.\s+/.test(line)) {
      const items = []
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+\.\s+/, '').trim())
        i += 1
      }
      blocks.push({ type: 'ol', items, key: `ol-${i}` })
      continue
    }
    if (trimmed === '---') {
      blocks.push({ type: 'hr', key: `hr-${i}` })
      i += 1
      continue
    }

    blocks.push({ type: 'p', text: line, key: `p-${i}` })
    i += 1
  }

  return (
    <div className="space-y-2.5 text-sm leading-7 text-ink">
      {blocks.map((block) => {
        if (block.type === 'code') {
          return <CodeBlock key={block.key} language={block.language} code={block.code} />
        }
        if (block.type === 'h2') {
          return (
            <h3 key={block.key} className="pt-2 font-display text-base font-bold text-ink">
              {renderInlineFormatting(block.text)}
            </h3>
          )
        }
        if (block.type === 'h3' || block.type === 'h4') {
          return (
            <h4 key={block.key} className="pt-1 font-display text-sm font-bold text-ink">
              {renderInlineFormatting(block.text)}
            </h4>
          )
        }
        if (block.type === 'quote') {
          return (
            <blockquote key={block.key} className="border-l-3 border-agri/60 bg-[var(--app-bg)]/70 px-3 py-2 text-xs leading-relaxed text-ink-soft rounded-r-lg">
              {renderInlineFormatting(block.text)}
            </blockquote>
          )
        }
        if (block.type === 'hr') {
          return <hr key={block.key} className="my-2 border-[var(--app-border)]" />
        }
        if (block.type === 'ul') {
          return (
            <ul key={block.key} className="space-y-1.5 pl-5 list-disc marker:text-agri">
              {block.items.map((item, idx) => (
                <li key={idx} className="text-ink">
                  {renderInlineFormatting(item)}
                </li>
              ))}
            </ul>
          )
        }
        if (block.type === 'ol') {
          return (
            <ol key={block.key} className="space-y-1.5 pl-5 list-decimal marker:font-semibold marker:text-agri">
              {block.items.map((item, idx) => (
                <li key={idx} className="text-ink">
                  {renderInlineFormatting(item)}
                </li>
              ))}
            </ol>
          )
        }
        if (block.type === 'table') {
          return (
            <div key={block.key} className="my-2 overflow-x-auto rounded-xl border border-[var(--app-border)]">
              <table className="min-w-full border-collapse text-left text-xs">
                <thead className="bg-[var(--app-bg)] font-bold text-ink">
                  <tr>
                    {block.headers.map((h, idx) => (
                      <th key={idx} className="border-b border-[var(--app-border)] px-3 py-2 whitespace-nowrap">
                        {renderInlineFormatting(h)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--app-border)]">
                  {block.bodyRows.map((row, rIdx) => (
                    <tr key={rIdx} className="hover:bg-[var(--app-bg)]/50">
                      {row.map((cell, cIdx) => (
                        <td key={cIdx} className="px-3 py-2 align-top text-ink-soft">
                          {renderInlineFormatting(cell)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
        if (!block.text.trim()) {
          return <div key={block.key} className="h-1" />
        }
        return <p key={block.key}>{renderInlineFormatting(block.text)}</p>
      })}
    </div>
  )
}

export default function ComparisonCard({ comparison, onFollowUp }) {
  const [expandedDetails, setExpandedDetails] = useState(true)

  if (!comparison || !Array.isArray(comparison.options) || !Array.isArray(comparison.rows)) {
    return null
  }

  const { title, category, options, rows, pros_cons: prosCons = [], winner = {}, missing_questions: missingQuestions = [] } = comparison

  return (
    <div className="w-full space-y-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--app-border)] pb-2.5">
        <div className="flex items-center gap-2">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald/15 text-agri">
            <Scale className="h-4 w-4" />
          </span>
          <h3 className="font-display text-sm font-bold text-ink sm:text-base">{title}</h3>
        </div>
        {category && (
          <span className="rounded-full bg-emerald/10 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-agri">
            {category.replace('_', ' ')} • {options.length} Options
          </span>
        )}
      </div>

      {/* Responsive Side-by-Side Comparison Table */}
      <div className="overflow-x-auto rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]/40">
        <table className="min-w-full border-collapse text-left text-xs sm:text-[13px]">
          <thead>
            <tr className="bg-[var(--app-bg)]">
              <th className="border-b border-[var(--app-border)] px-3 py-2.5 font-bold text-ink whitespace-nowrap">
                Parameter
              </th>
              {options.map((opt) => (
                <th key={opt} className="border-b border-[var(--app-border)] px-3 py-2.5 font-bold text-agri min-w-[140px]">
                  {opt}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--app-border)]">
            {rows.map((row) => (
              <tr key={row.criteria} className="hover:bg-[var(--app-bg)]/60 transition-colors">
                <td className="px-3 py-2.5 font-semibold text-ink align-top whitespace-nowrap">
                  {row.criteria}
                </td>
                {options.map((opt) => (
                  <td key={opt} className="px-3 py-2.5 text-ink-soft align-top">
                    {row.values?.[opt] || '—'}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Smart Winner Selection Cards */}
      <div className="grid gap-2.5 sm:grid-cols-3">
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3">
          <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-emerald-700 dark:text-emerald-400">
            <Award className="h-3.5 w-3.5" /> Best Overall
          </div>
          <p className="mt-1 text-xs font-semibold text-ink">{winner.overall}</p>
        </div>
        <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3">
          <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-amber-700 dark:text-amber-400">
            <Coins className="h-3.5 w-3.5" /> Best Budget Fit
          </div>
          <p className="mt-1 text-xs font-semibold text-ink">{winner.budget}</p>
        </div>
        <div className="rounded-xl border border-sky-500/30 bg-sky-500/10 p-3">
          <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-sky-700 dark:text-sky-400">
            <Sprout className="h-3.5 w-3.5" /> Condition / Crop Fit
          </div>
          <p className="mt-1 text-xs font-semibold text-ink">{winner.condition_fit}</p>
        </div>
      </div>

      {/* Expandable Pros, Cons, Reasoning & Alternatives */}
      <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]/30">
        <button
          type="button"
          onClick={() => setExpandedDetails((v) => !v)}
          className="flex w-full items-center justify-between px-3.5 py-2.5 text-left text-xs font-bold text-ink hover:text-agri"
        >
          <span>Pros, Cons, Risks & Why Recommended</span>
          {expandedDetails ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </button>

        {expandedDetails && (
          <div className="space-y-3 border-t border-[var(--app-border)] px-3.5 py-3 text-xs">
            {/* Why & Risks & Alternative */}
            <div className="space-y-2 rounded-lg bg-[var(--app-surface)] p-3 border border-[var(--app-border)]">
              <p className="text-ink">
                <span className="font-bold text-agri">Why Recommended: </span>
                {renderInlineBold(winner.reason)}
              </p>
              <p className="flex items-start gap-1.5 text-ink-soft">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-500" />
                <span><strong className="text-ink">Key Risks:</strong> {renderInlineBold(winner.risks)}</span>
              </p>
              <p className="text-ink-soft">
                <strong className="text-ink">When Alternative Fits Better: </strong>
                {renderInlineBold(winner.when_alternative)}
              </p>
            </div>

            {/* Advantages & Disadvantages Grid */}
            {prosCons.length > 0 && (
              <div className="grid gap-2.5 sm:grid-cols-2">
                {prosCons.map((pc) => (
                  <div key={pc.option} className="rounded-lg border border-[var(--app-border)] bg-[var(--app-surface)] p-3">
                    <div className="font-bold text-ink mb-1.5">{pc.option}</div>
                    <div className="space-y-1 text-emerald-700 dark:text-emerald-400">
                      {(pc.pros || []).map((pro, idx) => (
                        <div key={idx} className="flex items-start gap-1.5">
                          <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0" />
                          <span className="text-ink-soft">{pro}</span>
                        </div>
                      ))}
                    </div>
                    <div className="mt-2 space-y-1 text-rose-600 dark:text-rose-400">
                      {(pc.cons || []).map((con, idx) => (
                        <div key={idx} className="flex items-start gap-1.5">
                          <span className="mt-0.5 font-bold">−</span>
                          <span className="text-ink-soft">{con}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Personalized Context Follow-up Questions */}
            {missingQuestions.length > 0 && (
              <div className="rounded-lg border border-dashed border-agri/40 bg-emerald/5 p-3">
                <div className="flex items-center gap-1.5 font-bold text-agri mb-1.5">
                  <HelpCircle className="h-3.5 w-3.5" /> Share your farm details to narrow down the single best choice:
                </div>
                <ul className="space-y-1 pl-4 list-disc text-ink-soft">
                  {missingQuestions.map((q, idx) => (
                    <li key={idx}>
                      {onFollowUp ? (
                        <button
                          type="button"
                          onClick={() => onFollowUp(q)}
                          className="text-left underline decoration-dotted hover:text-agri"
                        >
                          {q}
                        </button>
                      ) : (
                        q
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

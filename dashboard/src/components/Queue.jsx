import { useState } from 'react'
import { byNewest } from '../lib/time'

// Trust badge tier from a case's trust object. trust.score is a 0–1 float
// (per the data contract): >= 0.6 trusted, 0.3–0.6 verify by call, < 0.3 held.
// A missing trust field, a null score, or no signals all count as "not scored"
// (grey), even if a numeric score is present without any signals.
function trustBadge(trust) {
  const score = trust?.score
  const signals = trust?.signals
  const notScored =
    !trust ||
    typeof score !== 'number' ||
    !Array.isArray(signals) ||
    signals.length === 0

  if (notScored) {
    return { label: 'Not scored', className: 'bg-gray-100 text-gray-500' }
  }
  if (score >= 0.6) {
    return { label: 'Trusted', className: 'bg-green-100 text-green-800' }
  }
  if (score >= 0.3) {
    return { label: 'Verify by call', className: 'bg-amber-100 text-amber-800' }
  }
  return { label: 'Held', className: 'bg-red-100 text-red-800' }
}

function CaseCard({ case: c, selected, onSelect }) {
  const [showSignals, setShowSignals] = useState(false)

  const score = c.trust?.score
  const badge = trustBadge(c.trust)
  const signals = c.trust?.signals ?? []
  const reportCount = c.report_ids?.length ?? 0

  const select = () => onSelect?.(c.id)
  const onKeyDown = (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      select()
    }
  }

  return (
    <div
      role="button"
      tabIndex={0}
      aria-pressed={selected}
      onClick={select}
      onKeyDown={onKeyDown}
      className={`w-full cursor-pointer rounded border p-3 text-left text-base transition-colors ${
        selected
          ? 'border-blue-500 bg-blue-50 ring-2 ring-blue-400'
          : 'border-gray-200 bg-white hover:border-gray-300 hover:bg-gray-50'
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <p className="font-bold text-gray-900">{c.summary_en}</p>

        {/* Trust badge — click toggles the signals list without selecting. */}
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation()
            setShowSignals((v) => !v)
          }}
          aria-expanded={showSignals}
          title={
            typeof score === 'number'
              ? `Trust score ${Math.round(score * 100)}%`
              : 'No trust score'
          }
          className={`flex-shrink-0 rounded px-2 py-0.5 text-sm font-medium ${badge.className}`}
        >
          {badge.label}
        </button>
      </div>

      {showSignals && signals.length > 0 && (
        <ul className="mt-2 flex flex-col gap-0.5 text-sm">
          {signals.map((s, i) => (
            <li key={i} className="flex items-start gap-1">
              <span
                className={`font-bold ${s.effect === '+' ? 'text-green-700' : 'text-red-700'}`}
              >
                {s.effect}
              </span>
              <span className="text-gray-700">{s.label}</span>
            </li>
          ))}
        </ul>
      )}

      <p className="mt-1 text-sm text-gray-600">
        {c.people != null
          ? `${c.people} ${c.people === 1 ? 'person' : 'people'}`
          : 'People unknown'}
        {reportCount > 1 ? ` · ${reportCount} reports` : ''}
      </p>

      {c.needs?.length > 0 && (
        <ul className="mt-2 flex flex-wrap gap-1">
          {c.needs.map((need) => (
            <li
              key={need}
              className="rounded-full bg-gray-100 px-2 py-0.5 text-sm text-gray-700"
            >
              {need}
            </li>
          ))}
        </ul>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-gray-500">
        {c.location_status === 'uncertain' ? (
          <span className="text-amber-700">
            Location unconfirmed: {c.candidates?.length ?? 0} possible
            spot{(c.candidates?.length ?? 0) === 1 ? '' : 's'}
          </span>
        ) : (
          <span>{c.location_status}</span>
        )}
        <span aria-hidden="true">·</span>
        <span>{c.status}</span>
      </div>
    </div>
  )
}

function Queue({
  cases = [],
  messages = [],
  selectedCaseId = null,
  onSelectCase,
  loading = false,
}) {
  const waiting = messages.filter((m) => m.status === 'waiting').length
  const ordered = [...cases].sort(byNewest)

  return (
    <section className="flex-1 rounded-lg border border-gray-300 bg-white p-4">
      <div className="flex items-baseline justify-between">
        <h2 className="text-base font-semibold text-gray-800">Case queue</h2>
        <span className="text-sm text-gray-500">
          {cases.length} case{cases.length === 1 ? '' : 's'}
          {waiting > 0 ? ` · ${waiting} msg waiting` : ''}
        </span>
      </div>

      {loading && ordered.length === 0 ? (
        <p className="mt-2 text-base text-gray-500">Loading cases…</p>
      ) : ordered.length === 0 ? (
        <p className="mt-2 text-base text-gray-500">No active cases.</p>
      ) : (
        <ul className="mt-3 flex flex-col gap-2">
          {ordered.map((c) => (
            <li key={c.id}>
              <CaseCard
                case={c}
                selected={c.id === selectedCaseId}
                onSelect={onSelectCase}
              />
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export default Queue

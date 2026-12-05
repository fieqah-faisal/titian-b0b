import { useState } from 'react'
import { byNewest } from '../lib/time'
import { isCandidateMode } from '../lib/display'

// Terminal (resolved) statuses per the data contract.
const RESOLVED_STATUSES = new Set(['rescued', 'handed_to_999', 'closed'])
export const isResolved = (c) => RESOLVED_STATUSES.has(c?.status)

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
    return { label: 'Not scored', className: 'bg-slate-100 text-slate-500' }
  }
  if (score >= 0.6) {
    return { label: 'Trusted', className: 'bg-green-100 text-green-800' }
  }
  if (score >= 0.3) {
    return { label: 'Verify by call', className: 'bg-amber-100 text-amber-800' }
  }
  return { label: 'Held', className: 'bg-red-100 text-red-800' }
}

// Per-status visual styling: left accent stripe + status pill colours.
const STATUS_STYLE = {
  new: { stripe: 'bg-blue-500', pill: 'bg-blue-100 text-blue-800' },
  needs_info: { stripe: 'bg-amber-500', pill: 'bg-amber-100 text-amber-800' },
  ready: { stripe: 'bg-indigo-500', pill: 'bg-indigo-100 text-indigo-800' },
  dispatched: { stripe: 'bg-purple-500', pill: 'bg-purple-100 text-purple-800' },
  rescued: { stripe: 'bg-green-500', pill: 'bg-green-100 text-green-800' },
  handed_to_999: { stripe: 'bg-slate-400', pill: 'bg-slate-200 text-slate-700' },
  closed: { stripe: 'bg-slate-300', pill: 'bg-slate-100 text-slate-500' },
}

const NEED_ICON = {
  mobility: '♿',
  medical: '🩺',
  elderly: '👵',
  child: '🧒',
  pregnant: '🤰',
}

function CaseCard({ case: c, selected, onSelect }) {
  const [showSignals, setShowSignals] = useState(false)

  const score = c.trust?.score
  const badge = trustBadge(c.trust)
  const signals = c.trust?.signals ?? []
  const reportCount = c.report_ids?.length ?? 0
  const sStyle = STATUS_STYLE[c.status] ?? {
    stripe: 'bg-slate-300',
    pill: 'bg-slate-100 text-slate-600',
  }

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
      className={`group relative w-full cursor-pointer overflow-hidden rounded-xl border text-left text-base transition-all ${
        selected
          ? 'border-blue-500 bg-blue-50/60 shadow-md ring-1 ring-blue-400'
          : 'border-slate-200 bg-white hover:border-slate-300 hover:shadow-sm'
      }`}
    >
      {/* Status accent stripe */}
      <span className={`absolute inset-y-0 left-0 w-1 ${sStyle.stripe}`} />

      <div className="p-3 pl-4">
        <div className="flex items-start justify-between gap-2">
          <p className="font-semibold leading-snug text-slate-900">{c.summary_en}</p>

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
                ? `Trust score ${Math.round(score * 100)}% — click for signals`
                : 'No trust score'
            }
            className={`tt-chip flex-shrink-0 ${badge.className} hover:brightness-95`}
          >
            {badge.label}
            {signals.length > 0 && (
              <span className="ml-1 opacity-60">{showSignals ? '▾' : '▸'}</span>
            )}
          </button>
        </div>

        {showSignals && signals.length > 0 && (
          <ul className="mt-2 flex flex-col gap-1 rounded-lg bg-slate-50 p-2 text-sm">
            {signals.map((s, i) => (
              <li key={i} className="flex items-start gap-1.5">
                <span
                  className={`flex h-4 w-4 flex-shrink-0 items-center justify-center rounded-full text-xs font-bold text-white ${
                    s.effect === '+' ? 'bg-green-600' : 'bg-red-600'
                  }`}
                >
                  {s.effect}
                </span>
                <span className="text-slate-700">{s.label}</span>
              </li>
            ))}
          </ul>
        )}

        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <span className={`tt-chip ${sStyle.pill}`}>
            {c.status.replace(/_/g, ' ')}
          </span>
          <span className="tt-chip bg-slate-100 text-slate-600">
            {c.people != null
              ? `${c.people} ${c.people === 1 ? 'person' : 'people'}`
              : 'people unknown'}
          </span>
          {reportCount > 1 && (
            <span className="tt-chip bg-slate-100 text-slate-600">
              {reportCount} reports
            </span>
          )}
          {c.needs?.map((need) => (
            <span key={need} className="tt-chip bg-slate-100 text-slate-700">
              <span className="mr-1" aria-hidden="true">
                {NEED_ICON[need] ?? '•'}
              </span>
              {need}
            </span>
          ))}
        </div>

        <p className="mt-2 text-sm">
          {isCandidateMode(c) ? (
            <span className="font-medium text-amber-700">
              📍 Location unconfirmed — {c.candidates?.length ?? 0} possible
            </span>
          ) : (
            <span className="text-slate-500">📍 {c.location_status}</span>
          )}
        </p>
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
  const [showResolved, setShowResolved] = useState(false)

  const waiting = messages.filter((m) => m.status === 'waiting').length
  const ordered = [...cases].sort(byNewest)
  const active = ordered.filter((c) => !isResolved(c))
  const resolved = ordered.filter((c) => isResolved(c))

  const renderCard = (c) => (
    <li key={c.id}>
      <CaseCard
        case={c}
        selected={c.id === selectedCaseId}
        onSelect={onSelectCase}
      />
    </li>
  )

  return (
    <section className="tt-card flex min-h-0 flex-1 flex-col p-4">
      <div className="flex items-center justify-between">
        <h2 className="tt-title flex items-center gap-2">
          <span aria-hidden="true">📋</span> Case queue
        </h2>
        <div className="flex items-center gap-1.5">
          <span className="tt-chip bg-slate-100 text-slate-600">
            {active.length} active
          </span>
          {waiting > 0 && (
            <span className="tt-chip bg-blue-100 text-blue-700">
              {waiting} msg
            </span>
          )}
        </div>
      </div>

      {loading && ordered.length === 0 ? (
        <div className="mt-3 flex flex-col gap-2">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-24 animate-pulse rounded-xl bg-slate-100" />
          ))}
        </div>
      ) : ordered.length === 0 ? (
        <div className="mt-6 flex flex-col items-center gap-1 py-6 text-center">
          <span className="text-3xl" aria-hidden="true">🌊</span>
          <p className="font-medium text-slate-600">No active cases</p>
          <p className="tt-meta">New reports will appear here.</p>
        </div>
      ) : (
        <>
          {active.length > 0 ? (
            <ul className="mt-3 flex flex-col gap-2.5">{active.map(renderCard)}</ul>
          ) : (
            <p className="tt-meta mt-3">No active cases — all resolved. 🎉</p>
          )}

          {resolved.length > 0 && (
            <div className="mt-3 border-t border-slate-200 pt-3">
              <button
                type="button"
                onClick={() => setShowResolved((v) => !v)}
                aria-expanded={showResolved}
                className="flex w-full items-center justify-between rounded-lg px-1 py-1 text-sm font-medium text-slate-500 hover:bg-slate-50 hover:text-slate-700"
              >
                <span className="flex items-center gap-2">
                  <span aria-hidden="true">✅</span>
                  Resolved ({resolved.length})
                </span>
                <span aria-hidden="true">{showResolved ? '▾' : '▸'}</span>
              </button>
              {showResolved && (
                <ul className="mt-2 flex flex-col gap-2.5 opacity-80">
                  {resolved.map(renderCard)}
                </ul>
              )}
            </div>
          )}
        </>
      )}
    </section>
  )
}

export default Queue

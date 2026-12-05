import { useEffect, useRef, useState } from 'react'
import { humanizeRoadIds } from '../lib/display'
import { useRoadNames } from '../hooks/useRoadNames'

const ACTOR_LABELS = {
  agent: 'Titian Agent',
  coordinator: 'Coordinator',
  judge: 'Judge',
}

// Per-actor timeline dot + name colour.
const ACTOR_STYLE = {
  agent: { dot: 'bg-blue-500', text: 'text-blue-700' },
  coordinator: { dot: 'bg-green-500', text: 'text-green-700' },
  judge: { dot: 'bg-purple-500', text: 'text-purple-700' },
  default: { dot: 'bg-slate-400', text: 'text-slate-600' },
}

// How long a newly-arrived entry stays highlighted.
const HIGHLIGHT_MS = 2000

function formatTime(time) {
  if (!time) return ''
  // Supports Date (mock) and Firestore Timestamp (has toDate()).
  const date = typeof time.toDate === 'function' ? time.toDate() : time
  try {
    return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  } catch {
    return ''
  }
}

function actorLabel(actor) {
  return ACTOR_LABELS[actor] ?? actor ?? 'System'
}

function TracePanel({ log = [], loading = false }) {
  const roadNames = useRoadNames()
  // Track which ids we've already shown, and which are currently highlighted.
  const seenRef = useRef(null)
  const [highlighted, setHighlighted] = useState(() => new Set())

  useEffect(() => {
    const ids = log.map((e) => e.id)

    // First render: mark everything as seen without flashing.
    if (seenRef.current === null) {
      seenRef.current = new Set(ids)
      return
    }

    const seen = seenRef.current
    const fresh = ids.filter((id) => !seen.has(id))
    for (const id of ids) seen.add(id)

    if (fresh.length === 0) return

    setHighlighted((prev) => {
      const next = new Set(prev)
      for (const id of fresh) next.add(id)
      return next
    })

    const timer = setTimeout(() => {
      setHighlighted((prev) => {
        const next = new Set(prev)
        for (const id of fresh) next.delete(id)
        return next
      })
    }, HIGHLIGHT_MS)

    return () => clearTimeout(timer)
  }, [log])

  return (
    <section className="tt-card flex-shrink-0 p-4">
      <h2 className="tt-title flex items-center gap-2">
        <span aria-hidden="true">📜</span> Activity trace
      </h2>

      {loading && log.length === 0 ? (
        <div className="mt-3 flex flex-col gap-2">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-10 animate-pulse rounded-lg bg-slate-100" />
          ))}
        </div>
      ) : log.length === 0 ? (
        <div className="mt-6 flex flex-col items-center gap-1 py-4 text-center">
          <span className="text-2xl" aria-hidden="true">🕊️</span>
          <p className="tt-meta">No activity yet.</p>
        </div>
      ) : (
        <ul className="mt-3 flex flex-col">
          {log.map((entry, i) => {
            const style = ACTOR_STYLE[entry.actor] ?? ACTOR_STYLE.default
            const isNew = highlighted.has(entry.id)
            return (
              <li
                key={entry.id}
                className={`relative flex gap-3 rounded-lg px-2 py-2 transition-colors duration-700 ${
                  isNew ? 'bg-amber-50' : ''
                }`}
              >
                {/* Timeline rail + dot */}
                <div className="relative flex flex-shrink-0 flex-col items-center">
                  <span className={`z-10 mt-1 h-2.5 w-2.5 rounded-full ${style.dot}`} />
                  {i < log.length - 1 && (
                    <span className="absolute top-3 h-full w-px bg-slate-200" />
                  )}
                </div>

                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className={`text-sm font-semibold ${style.text}`}>
                      {actorLabel(entry.actor)}
                    </span>
                    <span className="flex-shrink-0 text-xs text-slate-400">
                      {formatTime(entry.time)}
                    </span>
                  </div>
                  <p className="mt-0.5 break-words whitespace-pre-wrap text-sm text-slate-700">
                    {humanizeRoadIds(entry.summary, roadNames)}
                  </p>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

export default TracePanel

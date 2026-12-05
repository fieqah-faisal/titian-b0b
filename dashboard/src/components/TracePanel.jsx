import { useEffect, useRef, useState } from 'react'
import { humanizeRoadIds } from '../lib/display'
import { useRoadNames } from '../hooks/useRoadNames'

const ACTOR_LABELS = {
  agent: 'Titian Agent',
  coordinator: 'Coordinator',
  judge: 'Judge',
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
    <section className="flex-1 rounded-lg border border-gray-300 bg-white p-4">
      <h2 className="text-base font-semibold text-gray-800">Trace</h2>

      {loading && log.length === 0 ? (
        <p className="mt-2 text-base text-gray-500">Loading activity…</p>
      ) : log.length === 0 ? (
        <p className="mt-2 text-base text-gray-500">No activity yet.</p>
      ) : (
        <ul className="mt-3 flex flex-col gap-1 font-mono text-base">
          {log.map((entry) => (
            <li
              key={entry.id}
              className={`flex items-start justify-between gap-2 rounded px-1 py-0.5 transition-colors duration-500 ${
                highlighted.has(entry.id) ? 'bg-yellow-100' : ''
              }`}
            >
              <span className="text-gray-800">
                <span className="font-semibold">{actorLabel(entry.actor)}:</span>{' '}
                {humanizeRoadIds(entry.summary, roadNames)}
              </span>
              <span className="flex-shrink-0 text-sm text-gray-400">
                {formatTime(entry.time)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export default TracePanel

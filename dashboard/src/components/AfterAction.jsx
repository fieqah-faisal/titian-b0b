import { useEffect, useMemo, useState } from 'react'
import { valueMillis, formatClock } from '../lib/time'
import { roadDisplayName } from '../lib/display'

// Wait time (minutes) from created_at to dispatched_at, or "not dispatched".
function waitMinutes(c) {
  const start = valueMillis(c.created_at)
  const end = valueMillis(c.dispatched_at)
  if (start == null || end == null) return null
  return Math.max(0, Math.round((end - start) / 60000))
}

function waitLabel(c) {
  const m = waitMinutes(c)
  return m == null ? 'not dispatched' : `${m} min`
}

// Escape a value for CSV (quote if it contains comma, quote or newline).
function csvCell(value) {
  const s = String(value ?? '')
  if (/[",\n]/.test(s)) return `"${s.replace(/"/g, '""')}"`
  return s
}

function buildCsv(cases) {
  const header = ['id', 'summary_en', 'status', 'wait_minutes']
  const rows = cases.map((c) => {
    const m = waitMinutes(c)
    return [c.id, c.summary_en, c.status, m == null ? 'not dispatched' : m]
  })
  return [header, ...rows].map((r) => r.map(csvCell).join(',')).join('\n')
}

function downloadCsv(cases) {
  const csv = buildCsv(cases)
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = 'titian-cases.csv'
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

function AfterAction({ cases = [], roadDocs = [] }) {
  // Road names come from roads.geojson (properties.name per road_id).
  const [roadNames, setRoadNames] = useState({})

  useEffect(() => {
    let active = true
    fetch('/data/roads.geojson')
      .then((res) => (res.ok ? res.json() : null))
      .then((geo) => {
        if (!active || !geo?.features) return
        const names = {}
        for (const f of geo.features) {
          const rid = f?.properties?.road_id
          if (rid) names[rid] = roadDisplayName(f.properties.name)
        }
        setRoadNames(names)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  const closedRoads = useMemo(
    () => roadDocs.filter((r) => r.status === 'closed'),
    [roadDocs],
  )

  const boatCount = useMemo(
    () => cases.filter((c) => c.current_plan?.responder === 'boat').length,
    [cases],
  )

  return (
    <div className="tt-scroll h-full overflow-y-auto p-5">
      <div className="mx-auto flex max-w-4xl flex-col gap-5">
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">
          After-action review
        </h1>

        {/* Summary stats */}
        <section className="grid grid-cols-3 gap-4">
          {[
            { label: 'Cases', value: cases.length, icon: '📋', accent: 'text-slate-900' },
            { label: 'Boat responses', value: boatCount, icon: '🛟', accent: 'text-cyan-700' },
            { label: 'Closed roads', value: closedRoads.length, icon: '🚧', accent: 'text-red-700' },
          ].map((s) => (
            <div key={s.label} className="tt-card p-4">
              <p className="flex items-center gap-1.5 text-sm text-slate-500">
                <span aria-hidden="true">{s.icon}</span> {s.label}
              </p>
              <p className={`mt-1 text-3xl font-bold ${s.accent}`}>{s.value}</p>
            </div>
          ))}
        </section>

        {/* Closed roads */}
        <section className="tt-card p-4">
          <h2 className="tt-title flex items-center gap-2">
            <span aria-hidden="true">🚧</span> Closed roads
          </h2>
          {closedRoads.length === 0 ? (
            <p className="tt-meta mt-2">No roads closed.</p>
          ) : (
            <ul className="mt-2 flex flex-col divide-y divide-slate-100">
              {closedRoads.map((r) => (
                <li key={r.id} className="flex items-center justify-between gap-4 py-2">
                  <span className="flex items-center gap-2 text-slate-800">
                    <span className="h-2 w-2 flex-shrink-0 rounded-full bg-red-500" />
                    {roadNames[r.id] ?? roadDisplayName(null)}
                  </span>
                  <span className="tt-meta flex-shrink-0">
                    {formatClock(r.updated_at) || '—'}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* Case table */}
        <section className="tt-card p-4">
          <div className="flex items-center justify-between">
            <h2 className="tt-title flex items-center gap-2">
              <span aria-hidden="true">📋</span> Cases
            </h2>
            <button
              type="button"
              onClick={() => downloadCsv(cases)}
              disabled={cases.length === 0}
              className="tt-btn-primary"
            >
              ⬇ Export CSV
            </button>
          </div>

          {cases.length === 0 ? (
            <p className="tt-meta mt-2">No cases.</p>
          ) : (
            <div className="mt-3 overflow-hidden rounded-lg border border-slate-200">
              <table className="w-full border-collapse text-base">
                <thead>
                  <tr className="bg-slate-50 text-left text-sm text-slate-500">
                    <th className="px-3 py-2 font-medium">Summary</th>
                    <th className="px-3 py-2 font-medium">Status</th>
                    <th className="px-3 py-2 font-medium">Wait</th>
                  </tr>
                </thead>
                <tbody>
                  {cases.map((c, i) => (
                    <tr
                      key={c.id}
                      className={`align-top ${i % 2 ? 'bg-slate-50/50' : 'bg-white'}`}
                    >
                      <td className="px-3 py-2 text-slate-800">{c.summary_en}</td>
                      <td className="px-3 py-2">
                        <span className="tt-chip bg-slate-100 text-slate-600">
                          {c.status.replace(/_/g, ' ')}
                        </span>
                      </td>
                      <td className="px-3 py-2 whitespace-nowrap text-slate-700">
                        {waitLabel(c)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  )
}

export default AfterAction

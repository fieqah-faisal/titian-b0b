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
    <div className="h-full overflow-y-auto p-4">
      <div className="mx-auto flex max-w-4xl flex-col gap-6">
        {/* Summary stats */}
        <section className="flex flex-wrap gap-4">
          <div className="rounded-lg border border-gray-300 bg-white px-4 py-3">
            <p className="text-sm text-gray-500">Cases</p>
            <p className="text-2xl font-semibold">{cases.length}</p>
          </div>
          <div className="rounded-lg border border-gray-300 bg-white px-4 py-3">
            <p className="text-sm text-gray-500">Boat responses</p>
            <p className="text-2xl font-semibold">{boatCount}</p>
          </div>
          <div className="rounded-lg border border-gray-300 bg-white px-4 py-3">
            <p className="text-sm text-gray-500">Closed roads</p>
            <p className="text-2xl font-semibold">{closedRoads.length}</p>
          </div>
        </section>

        {/* Closed roads */}
        <section className="rounded-lg border border-gray-300 bg-white p-4">
          <h2 className="text-base font-semibold text-gray-800">Closed roads</h2>
          {closedRoads.length === 0 ? (
            <p className="mt-2 text-base text-gray-500">No roads closed.</p>
          ) : (
            <ul className="mt-2 flex flex-col gap-1 text-base">
              {closedRoads.map((r) => (
                <li key={r.id} className="flex justify-between gap-4">
                  <span className="text-gray-800">
                    {roadNames[r.id] ?? roadDisplayName(null)}
                  </span>
                  <span className="text-sm text-gray-500">
                    {formatClock(r.updated_at) || '—'}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* Case table */}
        <section className="rounded-lg border border-gray-300 bg-white p-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-gray-800">Cases</h2>
            <button
              type="button"
              onClick={() => downloadCsv(cases)}
              disabled={cases.length === 0}
              className="rounded bg-blue-600 px-3 py-1.5 text-base font-medium text-white disabled:cursor-not-allowed disabled:bg-gray-300"
            >
              Export CSV
            </button>
          </div>

          {cases.length === 0 ? (
            <p className="mt-2 text-base text-gray-500">No cases.</p>
          ) : (
            <table className="mt-3 w-full border-collapse text-base">
              <thead>
                <tr className="border-b border-gray-300 text-left text-sm text-gray-500">
                  <th className="py-1 pr-3 font-medium">Summary</th>
                  <th className="py-1 pr-3 font-medium">Status</th>
                  <th className="py-1 font-medium">Wait</th>
                </tr>
              </thead>
              <tbody>
                {cases.map((c) => (
                  <tr key={c.id} className="border-b border-gray-100 align-top">
                    <td className="py-1 pr-3 text-gray-800">{c.summary_en}</td>
                    <td className="py-1 pr-3 text-gray-700">{c.status}</td>
                    <td className="py-1 text-gray-700">{waitLabel(c)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>
    </div>
  )
}

export default AfterAction

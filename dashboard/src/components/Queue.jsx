const STATUS_STYLES = {
  new: 'bg-blue-100 text-blue-800',
  needs_info: 'bg-amber-100 text-amber-800',
  ready: 'bg-indigo-100 text-indigo-800',
  dispatched: 'bg-purple-100 text-purple-800',
  rescued: 'bg-green-100 text-green-800',
  handed_to_999: 'bg-gray-200 text-gray-800',
  closed: 'bg-gray-200 text-gray-600',
}

function trustColor(score) {
  if (score >= 70) return 'text-green-700'
  if (score >= 40) return 'text-amber-700'
  return 'text-red-700'
}

function Queue({ cases = [], messages = [] }) {
  const waiting = messages.filter((m) => m.status === 'waiting').length

  return (
    <section className="flex-1 rounded-lg border border-gray-300 bg-white p-4">
      <div className="flex items-baseline justify-between">
        <h2 className="text-base font-semibold text-gray-800">Case queue</h2>
        <span className="text-sm text-gray-500">
          {cases.length} case{cases.length === 1 ? '' : 's'}
          {waiting > 0 ? ` · ${waiting} msg waiting` : ''}
        </span>
      </div>

      {cases.length === 0 ? (
        <p className="mt-2 text-base text-gray-500">No active cases.</p>
      ) : (
        <ul className="mt-3 flex flex-col gap-2">
          {cases.map((c) => (
            <li
              key={c.id}
              className="rounded border border-gray-200 p-3 text-base"
            >
              <div className="flex items-center justify-between gap-2">
                <span
                  className={`rounded px-2 py-0.5 text-sm font-medium ${
                    STATUS_STYLES[c.status] ?? 'bg-gray-100 text-gray-700'
                  }`}
                >
                  {c.status}
                </span>
                <span className={`text-sm font-semibold ${trustColor(c.trust?.score ?? 0)}`}>
                  trust {c.trust?.score ?? '—'}
                </span>
              </div>
              <p className="mt-1 text-gray-800">{c.summary_en}</p>
              <p className="mt-1 text-sm text-gray-500">
                {c.location_status}
                {c.people != null ? ` · ${c.people} ppl` : ''}
                {c.needs?.length ? ` · ${c.needs.join(', ')}` : ''}
              </p>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export default Queue

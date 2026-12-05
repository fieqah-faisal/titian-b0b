import { byNewest } from '../lib/time'

function Queue({ cases = [], messages = [], selectedCaseId = null, onSelectCase }) {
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

      {ordered.length === 0 ? (
        <p className="mt-2 text-base text-gray-500">No active cases.</p>
      ) : (
        <ul className="mt-3 flex flex-col gap-2">
          {ordered.map((c) => {
            const selected = c.id === selectedCaseId
            return (
              <li key={c.id}>
                <button
                  type="button"
                  aria-pressed={selected}
                  onClick={() => onSelectCase?.(c.id)}
                  className={`w-full rounded border p-3 text-left text-base transition-colors ${
                    selected
                      ? 'border-blue-500 bg-blue-50 ring-2 ring-blue-400'
                      : 'border-gray-200 bg-white hover:border-gray-300 hover:bg-gray-50'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <p className="font-bold text-gray-900">{c.summary_en}</p>
                    {/* Trust badge slot — filled in later. */}
                    <span
                      data-slot="trust-badge"
                      className="flex-shrink-0 text-sm text-gray-300"
                      aria-hidden="true"
                    >
                      trust
                    </span>
                  </div>

                  <p className="mt-1 text-sm text-gray-600">
                    {c.people != null
                      ? `${c.people} ${c.people === 1 ? 'person' : 'people'}`
                      : 'People unknown'}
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
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

export default Queue

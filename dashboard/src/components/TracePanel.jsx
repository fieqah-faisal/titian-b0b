function formatTime(time) {
  if (!time) return ''
  // Supports both Date (mock) and Firestore Timestamp (has toDate()).
  const date = typeof time.toDate === 'function' ? time.toDate() : time
  try {
    return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  } catch {
    return ''
  }
}

function TracePanel({ log = [] }) {
  return (
    <section className="flex-1 rounded-lg border border-gray-300 bg-white p-4">
      <h2 className="text-base font-semibold text-gray-800">Trace</h2>

      {log.length === 0 ? (
        <p className="mt-2 text-base text-gray-500">No activity yet.</p>
      ) : (
        <ul className="mt-3 flex flex-col gap-2 text-base">
          {log.map((entry) => (
            <li key={entry.id} className="border-b border-gray-100 pb-2 last:border-0">
              <div className="flex items-center justify-between gap-2 text-sm text-gray-500">
                <span className="font-medium text-gray-700">{entry.tool}</span>
                <span>
                  {entry.actor} · {formatTime(entry.time)}
                </span>
              </div>
              <p className="text-gray-800">{entry.summary}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export default TracePanel

function PlanPanel({ selectedCase = null }) {
  const current = selectedCase?.current_plan ?? null
  const previous = selectedCase?.previous_plan ?? null

  return (
    <section className="rounded-lg border border-gray-300 bg-white p-4">
      <h2 className="text-base font-semibold text-gray-800">Plan</h2>

      {!current ? (
        <p className="mt-2 text-base text-gray-500">
          {selectedCase ? 'No plan yet for this case.' : 'No case selected.'}
        </p>
      ) : (
        <div className="mt-2 text-base text-gray-800">
          <p>
            <span className="font-semibold">Version {current.version}</span> ·{' '}
            {current.responder} from {current.from_point?.name}
          </p>
          <p className="mt-1">
            ETA: {current.eta_min != null ? `${current.eta_min} min` : 'unknown'}
          </p>
          {current.what_changed && (
            <p className="mt-2 text-sm">
              <span className="font-semibold">What changed:</span>{' '}
              {current.what_changed}
            </p>
          )}
          {current.reason && (
            <p className="mt-1 text-sm">
              <span className="font-semibold">Reason:</span> {current.reason}
            </p>
          )}
          {previous && (
            <p className="mt-2 text-sm text-gray-500">
              Previous: version {previous.version} ({previous.responder} from{' '}
              {previous.from_point?.name})
            </p>
          )}
        </div>
      )}
    </section>
  )
}

export default PlanPanel

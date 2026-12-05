function MapView({ cases = [], roads = {}, selectedCase = null }) {
  const closed = Object.values(roads).filter((s) => s === 'closed').length
  const unverified = Object.values(roads).filter((s) => s === 'unverified').length

  return (
    <section className="flex h-full flex-col items-center justify-center rounded-lg border border-gray-300 bg-gray-100 p-4 text-center">
      <p className="text-base font-medium text-gray-600">
        MapView placeholder — map with tap-to-close roads goes here.
      </p>
      <p className="mt-2 text-base text-gray-500">
        {cases.length} case{cases.length === 1 ? '' : 's'} · {closed} road
        {closed === 1 ? '' : 's'} closed · {unverified} unverified
      </p>
      {selectedCase?.current_plan && (
        <p className="mt-1 text-base text-gray-500">
          Selected plan: {selectedCase.current_plan.path?.length ?? 0} points from{' '}
          {selectedCase.current_plan.from_point?.name}
        </p>
      )}
    </section>
  )
}

export default MapView

function PasteBox({ usingMock = false }) {
  return (
    <section className="rounded-lg border border-gray-300 bg-white p-4">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-semibold text-gray-800">Paste a report</h2>
        {usingMock && (
          <span className="rounded bg-yellow-100 px-2 py-0.5 text-sm font-medium text-yellow-800">
            mock data
          </span>
        )}
      </div>
      <p className="mt-2 text-base text-gray-500">
        PasteBox placeholder — paste WhatsApp text or a screenshot here.
      </p>
    </section>
  )
}

export default PasteBox

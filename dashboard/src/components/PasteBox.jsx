import { useState } from 'react'

function PasteBox({ usingMock = false, onPasteSubmitted }) {
  const [text, setText] = useState('')

  const handleSubmit = (e) => {
    e.preventDefault()
    if (!text.trim()) return
    // The real write to Firestore reports/ comes later. For now this marks the
    // paste moment so App can auto-select a case that appears within 30s.
    onPasteSubmitted?.()
    setText('')
  }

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

      <form onSubmit={handleSubmit} className="mt-2 flex flex-col gap-2">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={3}
          placeholder="Paste WhatsApp text here…"
          className="w-full resize-y rounded border border-gray-300 p-2 text-base"
        />
        <button
          type="submit"
          disabled={!text.trim()}
          className="self-start rounded bg-blue-600 px-3 py-1.5 text-base font-medium text-white disabled:cursor-not-allowed disabled:bg-gray-300"
        >
          Submit report
        </button>
      </form>
    </section>
  )
}

export default PasteBox

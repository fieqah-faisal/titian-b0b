import { useEffect, useRef, useState } from 'react'
import WarningBar from './components/WarningBar'
import PasteBox from './components/PasteBox'
import Queue from './components/Queue'
import MapView from './components/MapView'
import PlanPanel from './components/PlanPanel'
import TracePanel from './components/TracePanel'
import AfterAction from './components/AfterAction'
import { useLiveData } from './hooks/useLiveData'
import { byNewest } from './lib/time'

// How long after a paste a newly-appearing case is auto-selected.
const PASTE_SELECT_WINDOW_MS = 30_000

function App() {
  const { cases, log, messages, roads, roadDocs, usingMock, loading } =
    useLiveData()
  const [selectedCaseId, setSelectedCaseId] = useState(null)
  // "Set location" mode: while on, map clicks set the selected case's location.
  const [settingLocation, setSettingLocation] = useState(false)
  // Top-bar view toggle: live operations vs after-action review.
  const [view, setView] = useState('live') // 'live' | 'after-action'

  // Timestamp (ms) of the most recent paste submission, or 0 if none.
  const lastPasteAtRef = useRef(0)
  // Case ids we have already observed, so we can detect genuinely new ones.
  const seenIdsRef = useRef(null)
  // Guard so the first-load auto-select happens at most once.
  const didFirstSelectRef = useRef(false)

  // Auto-selection. This effect is the ONLY place selection changes
  // automatically; it changes it in exactly two cases:
  //   1. First load: select the newest case, once.
  //   2. A new case appears within 30s of a paste: select that new case.
  // In every other situation the current selection is left untouched.
  useEffect(() => {
    const ordered = [...cases].sort(byNewest) // newest first

    // Initialise the seen-set on the very first run without treating existing
    // cases as "new" (otherwise first load would double as a paste-select).
    if (seenIdsRef.current === null) {
      seenIdsRef.current = new Set(cases.map((c) => c.id))
      if (!didFirstSelectRef.current && ordered.length > 0) {
        didFirstSelectRef.current = true
        setSelectedCaseId(ordered[0].id)
      }
      return
    }

    // Find ids that weren't present before.
    const seen = seenIdsRef.current
    const newOnes = ordered.filter((c) => !seen.has(c.id))

    // Update the seen-set regardless of what we do with the new cases.
    for (const c of cases) seen.add(c.id)

    // Handle the rare first-load-with-empty-list case: once cases arrive after
    // an initially empty list, still honour the one-time newest selection.
    if (!didFirstSelectRef.current && ordered.length > 0) {
      didFirstSelectRef.current = true
      setSelectedCaseId(ordered[0].id)
      return
    }

    // Rule 2: a new case within the paste window gets auto-selected.
    if (newOnes.length > 0) {
      const withinWindow = Date.now() - lastPasteAtRef.current <= PASTE_SELECT_WINDOW_MS
      if (withinWindow) {
        // newOnes is already newest-first; pick the newest new case.
        setSelectedCaseId(newOnes[0].id)
      }
    }
  }, [cases])

  const handlePasteSubmitted = () => {
    lastPasteAtRef.current = Date.now()
  }

  // Resolve the selected case; fall back to null if the id is gone.
  const selectedCase = cases.find((c) => c.id === selectedCaseId) ?? null

  // Leaving/changing the selected case cancels an in-progress "set location".
  useEffect(() => {
    setSettingLocation(false)
  }, [selectedCaseId])

  const header = (
    <header className="flex flex-shrink-0 items-center gap-4 border-b border-slate-200 bg-white px-5 py-2.5 shadow-sm">
      {/* Brand */}
      <div className="flex items-center gap-2.5">
        <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600 text-lg text-white shadow-sm">
          🛟
        </span>
        <div className="leading-tight">
          <div className="text-lg font-semibold tracking-tight text-slate-900">
            Titian
          </div>
          <div className="text-xs text-slate-500">Flood rescue coordinator</div>
        </div>
      </div>

      {/* Segmented view control */}
      <div className="ml-6 inline-flex rounded-lg bg-slate-100 p-0.5">
        {['live', 'after-action'].map((v) => (
          <button
            key={v}
            type="button"
            onClick={() => setView(v)}
            aria-pressed={view === v}
            className={`rounded-md px-3.5 py-1.5 text-sm font-medium transition-colors ${
              view === v
                ? 'bg-white text-slate-900 shadow-sm'
                : 'text-slate-500 hover:text-slate-800'
            }`}
          >
            {v === 'live' ? 'Live' : 'After-action'}
          </button>
        ))}
      </div>

      {/* Status chips, right-aligned */}
      <div className="ml-auto flex items-center gap-2">
        {usingMock ? (
          <span className="tt-chip bg-amber-100 text-amber-800">Mock data</span>
        ) : (
          <span className="tt-chip bg-green-100 text-green-800">
            <span className="mr-1.5 inline-block h-2 w-2 rounded-full bg-green-500" />
            Live · {cases.length} case{cases.length === 1 ? '' : 's'}
          </span>
        )}
      </div>
    </header>
  )

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-slate-100 text-base text-slate-900">
      {header}
      <WarningBar />

      {view === 'after-action' ? (
        <div className="min-h-0 flex-1 overflow-hidden">
          <AfterAction cases={cases} roadDocs={roadDocs} />
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 gap-3 p-3">
          {/* Left column */}
          <aside className="tt-scroll flex w-80 flex-shrink-0 flex-col gap-3 overflow-y-auto">
            <PasteBox usingMock={usingMock} onPasteSubmitted={handlePasteSubmitted} />
            <Queue
              cases={cases}
              messages={messages}
              selectedCaseId={selectedCaseId}
              onSelectCase={setSelectedCaseId}
              loading={loading}
            />
          </aside>

          {/* Centre */}
          <main className="min-w-0 flex-1">
            <MapView
              cases={cases}
              roads={roads}
              selectedCase={selectedCase}
              usingMock={usingMock}
              settingLocation={settingLocation}
              onLocationModeDone={() => setSettingLocation(false)}
            />
          </main>

          {/* Right column */}
          <aside className="tt-scroll flex w-[360px] flex-shrink-0 flex-col gap-3 overflow-y-auto">
            <PlanPanel
              selectedCase={selectedCase}
              messages={messages}
              usingMock={usingMock}
              settingLocation={settingLocation}
              onToggleSetLocation={() => setSettingLocation((v) => !v)}
            />
            <TracePanel log={log} loading={loading} />
          </aside>
        </div>
      )}
    </div>
  )
}

export default App

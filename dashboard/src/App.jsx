import WarningBar from './components/WarningBar'
import PasteBox from './components/PasteBox'
import Queue from './components/Queue'
import MapView from './components/MapView'
import PlanPanel from './components/PlanPanel'
import TracePanel from './components/TracePanel'

function App() {
  return (
    <div className="flex h-screen flex-col overflow-hidden bg-gray-50 text-base text-gray-900">
      <WarningBar />

      <div className="flex min-h-0 flex-1">
        {/* Left column */}
        <aside className="flex w-80 flex-shrink-0 flex-col gap-4 overflow-y-auto border-r border-gray-300 p-4">
          <PasteBox />
          <Queue />
        </aside>

        {/* Centre */}
        <main className="min-w-0 flex-1 p-4">
          <MapView />
        </main>

        {/* Right column */}
        <aside className="flex w-[340px] flex-shrink-0 flex-col gap-4 overflow-y-auto border-l border-gray-300 p-4">
          <PlanPanel />
          <TracePanel />
        </aside>
      </div>
    </div>
  )
}

export default App

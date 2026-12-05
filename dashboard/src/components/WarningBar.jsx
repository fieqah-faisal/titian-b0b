import { useEffect, useState } from 'react'

const REGION = 'Selangor'
const REGION_STATE = 'SELANGOR' // flood file `state` values are uppercase

// Worst-first ranking for river water level indicators.
const INDICATOR_RANK = { DANGER: 3, WARNING: 2, ALERT: 1, NORMAL: 0 }

const SOURCES = {
  real: {
    weather: '/data/weather_warning.json',
    flood: '/data/flood_warning.json',
  },
  demo: {
    weather: '/data/weather_warning_demo.json',
    flood: '/data/flood_warning_demo.json',
  },
}

// Fetch and parse JSON. Missing file, non-200, empty body or invalid JSON
// all resolve to null so callers can treat them as "no data".
async function fetchJson(path) {
  try {
    const res = await fetch(path)
    if (!res.ok) return null
    const body = await res.text()
    if (!body.trim()) return null
    return JSON.parse(body)
  } catch {
    return null
  }
}

// Weather file: an array of warning objects. Keep only entries that are a real
// advisory (not "No Advisory") and whose English text mentions the region.
function selangorWarnings(weather) {
  if (!Array.isArray(weather)) return []
  return weather.filter((entry) => {
    const title = entry?.warning_issue?.title_en
    if (title === 'No Advisory') return false
    const text = entry?.text_en
    return typeof text === 'string' && text.includes(REGION)
  })
}

// Flood file: an array of station objects. Restrict to Selangor stations and
// return the worst by indicator. Returns:
//   null                      -> file missing/invalid (render nothing)
//   { allNormal: true }       -> Selangor readable but none above NORMAL
//   { station, indicator }    -> worst Selangor station above NORMAL
function worstSelangorStation(flood) {
  if (!Array.isArray(flood)) return null
  const stations = flood.filter(
    (s) => String(s?.state ?? '').toUpperCase() === REGION_STATE,
  )
  let worst = null
  let worstRank = 0 // only track stations strictly above NORMAL
  for (const s of stations) {
    const indicator = String(s?.water_level_indicator ?? '').toUpperCase()
    const rank = INDICATOR_RANK[indicator] ?? -1
    if (rank > worstRank) {
      worstRank = rank
      worst = { station: s, indicator }
    }
  }
  if (!worst) return { allNormal: true }
  return worst
}

function WarningBar() {
  const [demo, setDemo] = useState(false)
  const [state, setState] = useState({ loading: true, weather: null, flood: null })

  useEffect(() => {
    let active = true
    setState((prev) => ({ ...prev, loading: true }))
    const src = demo ? SOURCES.demo : SOURCES.real
    Promise.all([fetchJson(src.weather), fetchJson(src.flood)]).then(
      ([weather, flood]) => {
        if (active) setState({ loading: false, weather, flood })
      },
    )
    return () => {
      active = false
    }
  }, [demo])

  const warnings = selangorWarnings(state.weather)
  const river = worstSelangorStation(state.flood)

  // A Selangor river counts as dangerous at WARNING or DANGER.
  const riskyRiver =
    river && !river.allNormal && INDICATOR_RANK[river.indicator] >= INDICATOR_RANK.WARNING

  // Red only when there is a Selangor weather warning or a risky Selangor river.
  const isDanger = warnings.length > 0 || riskyRiver
  const barStyle = !state.loading && isDanger ? 'bg-red-700' : 'bg-gray-600'

  const headline = warnings[0]
    ? (warnings[0].heading_en ?? warnings[0].warning_issue?.title_en)
    : null

  const toggle = (
    <label className="ml-auto flex flex-shrink-0 cursor-pointer items-center gap-2 text-sm font-medium select-none">
      <span>Demo replay</span>
      <span className="relative inline-block h-6 w-11">
        <input
          type="checkbox"
          checked={demo}
          onChange={(e) => setDemo(e.target.checked)}
          className="peer sr-only"
        />
        <span className="absolute inset-0 rounded-full bg-gray-400 transition-colors peer-checked:bg-green-500" />
        <span className="absolute top-0.5 left-0.5 h-5 w-5 rounded-full bg-white transition-transform peer-checked:translate-x-5" />
      </span>
    </label>
  )

  return (
    <header
      className={`flex flex-wrap items-center gap-x-6 gap-y-1 px-4 py-3 text-base text-white ${barStyle}`}
    >
      {demo && (
        <span className="rounded bg-yellow-400 px-2 py-0.5 text-sm font-bold text-gray-900">
          DEMO REPLAY
        </span>
      )}

      {state.loading ? (
        <span>Loading warnings…</span>
      ) : (
        <>
          {headline ? (
            <span>
              <span className="font-semibold">Weather:</span> {headline}
            </span>
          ) : (
            <span>No active warnings for {REGION}</span>
          )}

          {river && (
            <span>
              <span className="font-semibold">River:</span>{' '}
              {river.allNormal ? (
                'Selangor rivers: normal'
              ) : (
                <>
                  {river.station.station_name} —{' '}
                  <span className="font-semibold">{river.indicator}</span>
                  {river.station.water_level_trend
                    ? ` (${String(river.station.water_level_trend).toLowerCase()})`
                    : ''}
                </>
              )}
            </span>
          )}
        </>
      )}

      {toggle}
    </header>
  )
}

export default WarningBar

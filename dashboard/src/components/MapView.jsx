import { useEffect, useMemo, useRef, useState } from 'react'
import {
  MapContainer,
  TileLayer,
  GeoJSON,
  Marker,
  Circle,
  Polyline,
  Tooltip,
  Popup,
  useMap,
  useMapEvents,
} from 'react-leaflet'
import L from 'leaflet'
import {
  addDoc,
  collection,
  doc,
  serverTimestamp,
  setDoc,
  updateDoc,
} from 'firebase/firestore'
import { db } from '../firebase'
import { COLORS, roadDisplayName } from '../lib/display'

// Case summary text for log lines (full text; the trace wraps and scrolls).
const caseSummaryForLog = (s) => (s ?? '').trim()

// Invisible fat stroke drawn on top of the roads so they're easy to click.
const ROAD_HIT_STYLE = { weight: 14, opacity: 0 }

const roadName = (feature) => roadDisplayName(feature?.properties?.name)

// Taman Sri Muda, Shah Alam — fallback centre when roads.geojson is absent.
const FALLBACK_CENTER = [3.0485, 101.5345]
const FALLBACK_ZOOM = 15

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

// Average [lat, lon] of every coordinate in a GeoJSON object. Returns null if
// there are no usable coordinates.
function geoJsonCenter(geo) {
  if (!geo) return null
  let sumLat = 0
  let sumLon = 0
  let n = 0
  const walk = (coords) => {
    if (!Array.isArray(coords)) return
    // A coordinate pair looks like [lon, lat] with two finite numbers.
    if (typeof coords[0] === 'number' && typeof coords[1] === 'number') {
      sumLon += coords[0]
      sumLat += coords[1]
      n += 1
      return
    }
    for (const c of coords) walk(c)
  }
  const features =
    geo.type === 'FeatureCollection'
      ? geo.features
      : geo.type === 'Feature'
        ? [geo]
        : []
  for (const f of features) walk(f?.geometry?.coordinates)
  if (n === 0) return null
  return [sumLat / n, sumLon / n]
}

// All [lat, lon] points of a GeoJSON object (flattened), for fitBounds.
function geoJsonLatLngs(geo) {
  if (!geo) return []
  const pts = []
  const walk = (coords) => {
    if (!Array.isArray(coords)) return
    if (typeof coords[0] === 'number' && typeof coords[1] === 'number') {
      pts.push([coords[1], coords[0]]) // [lat, lon]
      return
    }
    for (const c of coords) walk(c)
  }
  const features =
    geo.type === 'FeatureCollection'
      ? geo.features
      : geo.type === 'Feature'
        ? [geo]
        : []
  for (const f of features) walk(f?.geometry?.coordinates)
  return pts
}

// Route line styling. Blue, weight 6 — together with closed roads these are the
// most visible things on the map. Solid for vehicles, dotted for boats.
export const ROUTE_STYLE = { color: COLORS.route, weight: 6, opacity: 1, interactive: false }
const BOAT_DASH = '2 10' // dotted
// A just-superseded path lingers faded + dashed for this long, then vanishes.
const FADE_MS = 3000

function pathToLatLngs(path) {
  return (path ?? [])
    .filter((p) => typeof p?.lat === 'number' && typeof p?.lon === 'number')
    .map((p) => [p.lat, p.lon])
}

function currentPlanStyle(responder) {
  return responder === 'boat'
    ? { ...ROUTE_STYLE, dashArray: BOAT_DASH }
    : { ...ROUTE_STYLE }
}

const FADED_PLAN_STYLE = {
  color: COLORS.route,
  weight: 4,
  opacity: 0.35,
  dashArray: '8 8',
  interactive: false,
}

// Road styling driven by the Firestore road statuses. A road_id with no entry
// is treated as verified open, per the data contract. Visual hierarchy:
// verified-open roads are thin and quiet so the closed road (and the route)
// stand out as the most prominent lines on the map.
function roadStyle(roadStatuses) {
  return (feature) => {
    const status = roadStatuses[feature?.properties?.road_id]
    if (status === 'closed') {
      // Loudest road: thick, red, fully opaque.
      return { color: COLORS.closed, weight: 6, opacity: 1 }
    }
    if (status === 'unverified') {
      return { color: COLORS.unverified, weight: 3, opacity: 1, dashArray: '6 6' }
    }
    // no document / verified_open — quiet, but still lighter than closed/route.
    return { color: COLORS.open, weight: 3, opacity: 0.6 }
  }
}

// --- divIcons (Leaflet's default image icons break under Vite) ------------

function caseIcon(peopleLabel, selected) {
  // Case pins are always red (urgency). Selection is shown by a larger pin with
  // an offset blue halo ring + white gap, so a selected pin still reads clearly
  // as the same red case pin — just emphasised, not a different colour.
  const size = selected ? 36 : 28
  const half = size / 2
  const fontSize = selected ? 15 : 13
  const ring = selected
    ? 'box-shadow:0 0 0 3px #fff, 0 0 0 6px #2563eb, 0 2px 6px rgba(0,0,0,0.3);'
    : 'box-shadow:0 1px 3px rgba(0,0,0,0.3);'
  return L.divIcon({
    className: '',
    html: `<div style="display:flex;align-items:center;justify-content:center;width:${size}px;height:${size}px;border-radius:9999px;background:#dc2626;color:#fff;font-weight:700;font-size:${fontSize}px;border:2px solid #fff;${ring}">${peopleLabel}</div>`,
    iconSize: [size, size],
    iconAnchor: [half, half],
  })
}

function emojiIcon(emoji, bg) {
  return L.divIcon({
    className: '',
    html: `<div style="display:flex;align-items:center;justify-content:center;width:26px;height:26px;border-radius:6px;background:${bg};font-size:15px;border:2px solid #fff;">${emoji}</div>`,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  })
}

const truckIcon = emojiIcon('🚚', '#f59e0b')
const boatIcon = emojiIcon('🛟', '#0ea5e9')

// A "?" marker with the people count, placed at a candidate circle's centre.
function candidateIcon(peopleLabel) {
  return L.divIcon({
    className: '',
    html: `<div style="display:flex;align-items:center;justify-content:center;gap:1px;width:28px;height:28px;border-radius:9999px;background:#fff;color:#b45309;font-weight:700;font-size:12px;border:2px dashed #d97706;">?${peopleLabel}</div>`,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
  })
}

// Marker for a plan's from_point (the responder's start).
const fromPointIcon = emojiIcon('📍', '#2563eb')

// Draws the selected case's current plan path, and keeps the just-superseded
// path as a faded dashed line for FADE_MS when current_plan_id changes on the
// SAME case (a re-plan). Switching to a different case does not leave a ghost.
function PlanLayer({ selectedCase }) {
  const plan = selectedCase?.current_plan ?? null
  const caseId = selectedCase?.id ?? null
  const planId = plan?.id ?? null

  // Remember what we last drew so we can fade it out on the next change.
  const lastRef = useRef({ caseId: null, planId: null, latlngs: [] })
  const [fading, setFading] = useState(null) // { latlngs } or null
  const timerRef = useRef(null)

  useEffect(() => {
    const prev = lastRef.current
    const latlngs = pathToLatLngs(plan?.path)

    // A re-plan: same case, different plan id, and we had a path before.
    const isReplan =
      prev.caseId === caseId &&
      prev.planId !== null &&
      planId !== prev.planId &&
      prev.latlngs.length > 0

    if (isReplan) {
      setFading({ latlngs: prev.latlngs })
      if (timerRef.current) clearTimeout(timerRef.current)
      timerRef.current = setTimeout(() => setFading(null), FADE_MS)
    } else {
      // Case switch or first render: no ghost line.
      setFading(null)
      if (timerRef.current) clearTimeout(timerRef.current)
    }

    lastRef.current = { caseId, planId, latlngs }
  }, [caseId, planId, plan])

  useEffect(
    () => () => {
      if (timerRef.current) clearTimeout(timerRef.current)
    },
    [],
  )

  const latlngs = pathToLatLngs(plan?.path)
  const from = plan?.from_point
  // A "none" responder has no usable route, so don't draw a route line or a
  // "rescuer starts here" from_point pin — there is no approach to anchor it.
  const hasRoute = plan != null && plan.responder !== 'none'

  return (
    <>
      {fading && fading.latlngs.length > 1 && (
        <Polyline positions={fading.latlngs} pathOptions={FADED_PLAN_STYLE} />
      )}
      {hasRoute && latlngs.length > 1 && (
        <Polyline positions={latlngs} pathOptions={currentPlanStyle(plan.responder)} />
      )}
      {hasRoute &&
        from &&
        typeof from.lat === 'number' &&
        typeof from.lon === 'number' && (
          <Marker position={[from.lat, from.lon]} icon={fromPointIcon}>
            <Tooltip>{from.name ?? 'Start'}</Tooltip>
          </Marker>
        )}
    </>
  )
}

// On first load, fit the map to the flood area if present, else to the roads.
// Runs once, after the data arrives.
function FitOnLoad({ floodGeo, roadsGeo }) {
  const map = useMap()
  const doneRef = useRef(false)
  useEffect(() => {
    if (doneRef.current) return
    const source = floodGeo ?? roadsGeo
    if (!source) return
    const pts = geoJsonLatLngs(source)
    if (pts.length === 0) return
    doneRef.current = true
    map.fitBounds(L.latLngBounds(pts), { padding: [40, 40] })
  }, [map, floodGeo, roadsGeo])
  return null
}

// While "set location" mode is on, a map click (anywhere not on a candidate)
// reports the clicked point; Esc cancels.
function LocationClickHandler({ active, onPick, onCancel }) {
  useMapEvents({
    click: (e) => {
      if (active) onPick({ lat: e.latlng.lat, lon: e.latlng.lng })
    },
  })
  useEffect(() => {
    if (!active) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') onCancel()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [active, onCancel])
  return null
}

// Imperative camera move when the selected case changes:
//   - uncertain case -> fit the bounds of all its candidate circles
//   - otherwise       -> flyTo its confirmed/located point
function FlyToSelected({ selectedCase }) {
  const map = useMap()
  useEffect(() => {
    if (!selectedCase) return

    if (selectedCase.location_status === 'uncertain') {
      const pts = (selectedCase.candidates ?? [])
        .filter((c) => typeof c.lat === 'number' && typeof c.lon === 'number')
        .map((c) => [c.lat, c.lon])
      if (pts.length > 0) {
        const bounds = L.latLngBounds(pts)
        // Pad so the ~120m candidate circles aren't clipped at the edges.
        map.flyToBounds(bounds, { padding: [60, 60], maxZoom: 17, duration: 0.8 })
      }
      return
    }

    const loc = selectedCase.location
    if (loc && typeof loc.lat === 'number' && typeof loc.lon === 'number') {
      map.flyTo([loc.lat, loc.lon], Math.max(map.getZoom(), 16), {
        duration: 0.8,
      })
    }
  }, [map, selectedCase])
  return null
}

function MapView({
  cases = [],
  roads = {},
  selectedCase = null,
  usingMock = false,
  settingLocation = false,
  onLocationModeDone,
}) {
  const [roadsGeo, setRoadsGeo] = useState(null)
  const [floodGeo, setFloodGeo] = useState(null)
  const [points, setPoints] = useState(null)
  // The road whose popup is open: { road_id, name, position: [lat, lon] }.
  const [activeRoad, setActiveRoad] = useState(null)
  const [busy, setBusy] = useState(false)
  // Transient toast, e.g. "Mock mode: not saved".
  const [toast, setToast] = useState(null)

  useEffect(() => {
    let active = true
    Promise.all([
      fetchJson('/data/roads.geojson'),
      fetchJson('/data/flood_area.geojson'),
      fetchJson('/data/points.json'),
    ]).then(([r, f, p]) => {
      if (!active) return
      setRoadsGeo(r)
      setFloodGeo(f)
      setPoints(p)
    })
    return () => {
      active = false
    }
  }, [])

  const center = useMemo(
    () => geoJsonCenter(roadsGeo) ?? FALLBACK_CENTER,
    [roadsGeo],
  )

  // Re-style the roads layer whenever the status map changes by changing its
  // key (forces GeoJSON to re-run its style callback).
  const roadsKey = useMemo(
    () =>
      Object.entries(roads)
        .map(([id, s]) => `${id}:${s}`)
        .sort()
        .join('|'),
    [roads],
  )

  const staging = Array.isArray(points?.staging) ? points.staging : []
  const launch = Array.isArray(points?.launch) ? points.launch : []

  const casesWithLocation = cases.filter(
    (c) => c.location && typeof c.location.lat === 'number' && typeof c.location.lon === 'number',
  )

  // Bind a click on each hit-layer feature to open the road popup.
  const onEachRoadHit = (feature, layer) => {
    layer.on('click', (e) => {
      const rawName =
        typeof feature?.properties?.name === 'string'
          ? feature.properties.name.trim()
          : ''
      setActiveRoad({
        road_id: feature?.properties?.road_id ?? null,
        name: roadName(feature), // display name ("Unnamed road" if blank)
        rawName, // '' when the road has no name
        position: [e.latlng.lat, e.latlng.lng],
      })
    })
  }

  // Close or reopen the active road: write the road doc and a log entry.
  const toggleRoad = async () => {
    if (!db || !activeRoad?.road_id || busy) return
    const { road_id, rawName } = activeRoad
    const currentlyClosed = roads[road_id] === 'closed'
    const nextStatus = currentlyClosed ? 'verified_open' : 'closed'
    const verb = currentlyClosed ? 'reopened' : 'closed'
    // Named -> "Road <name> closed"; unnamed -> "Unnamed road closed".
    // Either way the summary never contains a raw id.
    const summary = rawName
      ? `Road ${rawName} ${verb}`
      : `Unnamed road ${verb}`

    setBusy(true)
    try {
      await setDoc(doc(db, 'roads', road_id), {
        status: nextStatus,
        set_by: 'judge',
        updated_at: serverTimestamp(),
      })
      await addDoc(collection(db, 'log'), {
        time: serverTimestamp(),
        case_id: null,
        actor: 'judge',
        tool: 'close_road',
        summary,
      })
      setActiveRoad(null)
    } catch {
      // Leave the popup open so the user can retry.
    } finally {
      setBusy(false)
    }
  }

  const activeClosed = activeRoad ? roads[activeRoad.road_id] === 'closed' : false

  // Flash a toast for a couple of seconds.
  const flashToast = (message) => {
    setToast(message)
    setTimeout(() => setToast(null), 2500)
  }

  // Confirm the selected case's location from a picked {lat, lon}.
  const setCaseLocation = async ({ lat, lon }) => {
    if (!settingLocation || !selectedCase?.id || busy) return

    // In mock mode the case id isn't in Firestore; don't write.
    if (usingMock) {
      flashToast('Mock mode: not saved')
      onLocationModeDone?.()
      return
    }
    if (!db) {
      onLocationModeDone?.()
      return
    }

    setBusy(true)
    try {
      await updateDoc(doc(db, 'cases', selectedCase.id), {
        location: { lat, lon },
        location_status: 'confirmed',
        updated_at: serverTimestamp(),
      })
      await addDoc(collection(db, 'log'), {
        time: serverTimestamp(),
        case_id: selectedCase.id,
        actor: 'coordinator',
        tool: 'confirm_location',
        summary: `Location confirmed for ${caseSummaryForLog(selectedCase.summary_en)}`,
      })
    } catch {
      flashToast('Could not save location')
    } finally {
      setBusy(false)
      onLocationModeDone?.()
    }
  }

  return (
    <div className="relative h-full w-full overflow-hidden rounded-xl border border-slate-200 shadow-sm">
      {/* Set-location banner */}
      {settingLocation && (
        <div className="pointer-events-none absolute inset-x-0 top-0 z-[1000] flex items-center justify-center gap-2 bg-blue-600 px-4 py-2.5 text-center text-base font-medium text-white shadow-md">
          <span aria-hidden="true">📍</span>
          Click the map to set this case's location
          <kbd className="rounded bg-white/20 px-1.5 py-0.5 text-sm">Esc</kbd>
          to cancel
        </div>
      )}

      {/* Toast */}
      {toast && (
        <div className="absolute bottom-4 left-1/2 z-[1000] -translate-x-1/2 rounded-lg bg-amber-100 px-3.5 py-1.5 text-sm font-medium text-amber-800 shadow-lg">
          {toast}
        </div>
      )}

      {/* Map legend */}
      <div className="pointer-events-none absolute bottom-3 left-3 z-[900] rounded-lg bg-white/90 px-3 py-2 text-xs shadow-md backdrop-blur-sm">
        <div className="mb-1 font-semibold text-slate-700">Roads</div>
        <div className="flex flex-col gap-0.5 text-slate-600">
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-1 w-4 rounded bg-[#16a34a]" /> open
          </span>
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-1 w-4 rounded bg-[#dc2626]" /> closed
          </span>
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-1 w-4 rounded bg-[#2563eb]" /> route
          </span>
        </div>
      </div>

      <MapContainer
        center={center}
        zoom={FALLBACK_ZOOM}
        className={`h-full w-full ${settingLocation ? 'cursor-crosshair' : ''}`}
        style={{ height: '100%', width: '100%' }}
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />

        {/* Flood area (if present). Non-interactive so it never intercepts
            clicks meant for the roads underneath / hit layer on top. */}
        {floodGeo && (
          <GeoJSON
            data={floodGeo}
            interactive={false}
            style={{
              color: '#2563eb',
              weight: 1,
              fillColor: '#3b82f6',
              fillOpacity: 0.25,
              interactive: false,
            }}
          />
        )}

        {/* Roads, styled from live statuses; keyed so it re-styles on change */}
        {roadsGeo && (
          <GeoJSON key={roadsKey} data={roadsGeo} style={roadStyle(roads)} />
        )}

        {/* Staging points as truck icons */}
        {staging.map((pt, i) => (
          <Marker key={`staging-${i}`} position={[pt.lat, pt.lon]} icon={truckIcon} />
        ))}

        {/* Launch points as boat icons */}
        {launch.map((pt, i) => (
          <Marker key={`launch-${i}`} position={[pt.lat, pt.lon]} icon={boatIcon} />
        ))}

        {/* Case markers */}
        {casesWithLocation.map((c) => (
          <Marker
            key={c.id}
            position={[c.location.lat, c.location.lon]}
            icon={caseIcon(c.people != null ? String(c.people) : '?', c.id === selectedCase?.id)}
          />
        ))}

        {/* Uncertain cases: dashed circle + "?" marker around each candidate.
            The selected case's circles are thicker and fully opaque; other
            cases' circles are fainter. */}
        {cases
          .filter((c) => c.location_status === 'uncertain')
          .flatMap((c) => {
            const isSelected = c.id === selectedCase?.id
            const circleStyle = isSelected
              ? { color: '#dc2626', weight: 3, opacity: 1, dashArray: '6 6', fillOpacity: 0.12 }
              : { color: '#dc2626', weight: 1, opacity: 0.4, dashArray: '6 6', fillOpacity: 0.04 }
            const peopleLabel = c.people != null ? String(c.people) : ''
            return (c.candidates ?? [])
              .filter((cand) => typeof cand.lat === 'number' && typeof cand.lon === 'number')
              .flatMap((cand, i) => [
                <Circle
                  key={`${c.id}-cand-${i}-ring`}
                  center={[cand.lat, cand.lon]}
                  radius={120}
                  pathOptions={circleStyle}
                  eventHandlers={
                    settingLocation && isSelected
                      ? {
                          click: (e) => {
                            // Use this candidate's coords, not the raw click,
                            // and don't let the map-click handler also fire.
                            L.DomEvent.stopPropagation(e)
                            setCaseLocation({ lat: cand.lat, lon: cand.lon })
                          },
                        }
                      : undefined
                  }
                />,
                <Marker
                  key={`${c.id}-cand-${i}-mark`}
                  position={[cand.lat, cand.lon]}
                  icon={candidateIcon(peopleLabel)}
                  opacity={isSelected ? 1 : 0.5}
                >
                  <Tooltip>Possible location</Tooltip>
                </Marker>,
              ])
          })}

        {/* Road action popup */}
        {activeRoad && (
          <Popup
            position={activeRoad.position}
            eventHandlers={{ remove: () => setActiveRoad(null) }}
          >
            <div className="flex min-w-[180px] flex-col gap-2">
              <p className="text-base font-semibold text-slate-800">
                {activeRoad.name}
              </p>
              <p className="flex items-center gap-1.5 text-sm">
                <span
                  className={`inline-block h-2 w-2 rounded-full ${
                    activeClosed ? 'bg-red-500' : 'bg-green-500'
                  }`}
                />
                <span className="text-slate-500">
                  {activeClosed ? 'Currently closed' : 'Currently open'}
                </span>
              </p>
              <button
                type="button"
                onClick={toggleRoad}
                disabled={busy}
                className={`rounded-lg px-3 py-2 text-base font-medium text-white transition-colors disabled:opacity-60 ${
                  activeClosed
                    ? 'bg-green-600 hover:bg-green-700'
                    : 'bg-red-600 hover:bg-red-700'
                }`}
              >
                {busy ? 'Saving…' : activeClosed ? '↻ Reopen road' : '✕ Close this road'}
              </button>
            </div>
          </Popup>
        )}

        {/* Selected case's current plan path + from_point */}
        <PlanLayer selectedCase={selectedCase} />

        {/* Invisible fat hit layer, rendered last so it is the top-most
            clickable layer — above the flood area and the route lines — making
            roads easy to click. Disabled while setting a location, so a map
            click sets the location instead of closing a road. */}
        {roadsGeo && db && !settingLocation && (
          <GeoJSON
            key="roads-hit"
            data={roadsGeo}
            style={ROAD_HIT_STYLE}
            onEachFeature={onEachRoadHit}
          />
        )}

        {/* Map-click + Esc handling while setting a location */}
        <LocationClickHandler
          active={settingLocation}
          onPick={setCaseLocation}
          onCancel={() => onLocationModeDone?.()}
        />

        <FitOnLoad floodGeo={floodGeo} roadsGeo={roadsGeo} />
        <FlyToSelected selectedCase={selectedCase} />
      </MapContainer>
    </div>
  )
}

export default MapView

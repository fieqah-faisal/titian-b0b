import { useEffect, useMemo, useState } from 'react'
import { MapContainer, TileLayer, GeoJSON, Marker, Circle, useMap } from 'react-leaflet'
import L from 'leaflet'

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

// Route line styling (used later when plan paths are drawn). Blue, weight 6 —
// together with closed roads these are the most visible things on the map.
export const ROUTE_STYLE = { color: '#2563eb', weight: 6, opacity: 1 }

// Road styling driven by the Firestore road statuses. A road_id with no entry
// is treated as verified open, per the data contract. Visual hierarchy:
// verified-open roads are thin and quiet so the closed road (and the route)
// stand out as the most prominent lines on the map.
function roadStyle(roadStatuses) {
  return (feature) => {
    const status = roadStatuses[feature?.properties?.road_id]
    if (status === 'closed') {
      // Loudest road: thick, red, fully opaque.
      return { color: '#dc2626', weight: 6, opacity: 1 }
    }
    if (status === 'unverified') {
      return { color: '#6b7280', weight: 3, opacity: 1, dashArray: '6 6' }
    }
    // no document / verified_open — quiet, but still lighter than closed/route.
    return { color: '#15803d', weight: 3, opacity: 0.6 }
  }
}

// --- divIcons (Leaflet's default image icons break under Vite) ------------

function caseIcon(peopleLabel, selected) {
  const ring = selected ? 'box-shadow:0 0 0 3px #1d4ed8;' : ''
  return L.divIcon({
    className: '',
    html: `<div style="display:flex;align-items:center;justify-content:center;width:28px;height:28px;border-radius:9999px;background:#dc2626;color:#fff;font-weight:700;font-size:13px;border:2px solid #fff;${ring}">${peopleLabel}</div>`,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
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

// Imperative flyTo whenever the selected case (with a location) changes.
function FlyToSelected({ selectedCase }) {
  const map = useMap()
  useEffect(() => {
    const loc = selectedCase?.location
    if (loc && typeof loc.lat === 'number' && typeof loc.lon === 'number') {
      map.flyTo([loc.lat, loc.lon], Math.max(map.getZoom(), 16), {
        duration: 0.8,
      })
    }
  }, [map, selectedCase])
  return null
}

function MapView({ cases = [], roads = {}, selectedCase = null }) {
  const [roadsGeo, setRoadsGeo] = useState(null)
  const [floodGeo, setFloodGeo] = useState(null)
  const [points, setPoints] = useState(null)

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

  return (
    <div className="h-full w-full overflow-hidden rounded-lg border border-gray-300">
      <MapContainer
        center={center}
        zoom={FALLBACK_ZOOM}
        className="h-full w-full"
        style={{ height: '100%', width: '100%' }}
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />

        {/* Flood area (if present) */}
        {floodGeo && (
          <GeoJSON
            data={floodGeo}
            style={{ color: '#2563eb', weight: 1, fillColor: '#3b82f6', fillOpacity: 0.25 }}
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

        {/* Uncertain cases: dashed circle around each candidate */}
        {cases
          .filter((c) => c.location_status === 'uncertain')
          .flatMap((c) =>
            (c.candidates ?? [])
              .filter((cand) => typeof cand.lat === 'number' && typeof cand.lon === 'number')
              .map((cand, i) => (
                <Circle
                  key={`${c.id}-cand-${i}`}
                  center={[cand.lat, cand.lon]}
                  radius={120}
                  pathOptions={{ color: '#dc2626', weight: 2, dashArray: '6 6', fillOpacity: 0.05 }}
                />
              )),
          )}

        <FlyToSelected selectedCase={selectedCase} />
      </MapContainer>
    </div>
  )
}

export default MapView

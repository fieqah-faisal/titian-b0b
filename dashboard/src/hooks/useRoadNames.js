import { useEffect, useState } from 'react'
import { roadNamesFromGeoJson } from '../lib/display'

// Fetches roads.geojson once and returns a road_id -> name map (name may be
// null for unnamed roads). Empty object until loaded or if the file is absent.
export function useRoadNames() {
  const [names, setNames] = useState({})

  useEffect(() => {
    let active = true
    fetch('/data/roads.geojson')
      .then((res) => (res.ok ? res.json() : null))
      .then((geo) => {
        if (active && geo) setNames(roadNamesFromGeoJson(geo))
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  return names
}

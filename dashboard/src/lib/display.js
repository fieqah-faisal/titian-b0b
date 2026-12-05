// One colour set for the whole dashboard (projector-friendly).
export const COLORS = {
  open: '#16a34a', // verified-open roads
  closed: '#dc2626', // closed roads
  unverified: '#6b7280', // unverified (grey, dashed)
  route: '#2563eb', // plan route lines
}

// Display name for a road. Backend/geojson leave `name` null for unnamed OSM
// ways; show "Unnamed road" rather than the raw road_id.
export function roadDisplayName(name) {
  const trimmed = typeof name === 'string' ? name.trim() : ''
  return trimmed || 'Unnamed road'
}

// A road_id looks like digits_digits, e.g. "33350442_7780782394".
const ROAD_ID_RE = /\b(\d+_\d+)\b/g

// Replace raw road ids in a log summary with readable names, for DISPLAY only.
// - named road            -> the name
// - unnamed, "Road <id>"  -> "an unnamed road" ("An unnamed road" at a sentence start)
// - unnamed, bare "<id>"   -> same
// `names` is a road_id -> name map (name may be falsy for unnamed roads).
export function humanizeRoadIds(text, names) {
  if (typeof text !== 'string' || !text) return text ?? ''

  // Match an optional "Road "/"road " prefix immediately before the id so we
  // can absorb it into the replacement for unnamed roads.
  const re = /(\b[Rr]oad\s+)?\b(\d+_\d+)\b/g

  return text.replace(re, (match, prefix, id, offset, full) => {
    const name = names?.[id]
    if (name) {
      // Keep any "Road "/"road " prefix; just swap the id for the name.
      return `${prefix ?? ''}${name}`
    }
    // Unnamed: replace the whole "Road <id>" / "<id>" span with the phrase.
    // Capitalise when the replaced span begins a sentence.
    const before = full.slice(0, offset).replace(/\s+$/, '')
    const atSentenceStart = before === '' || /[.!?]$/.test(before)
    return atSentenceStart ? 'An unnamed road' : 'an unnamed road'
  })
}

// Build a road_id -> name map from a roads.geojson FeatureCollection.
export function roadNamesFromGeoJson(geo) {
  const map = {}
  for (const f of geo?.features ?? []) {
    const id = f?.properties?.road_id
    if (id) map[id] = f.properties.name ?? null
  }
  return map
}

// Exported for tests/other callers that need the bare pattern.
export { ROAD_ID_RE }

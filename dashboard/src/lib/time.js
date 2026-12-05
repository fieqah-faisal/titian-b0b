// Milliseconds for a case/record created_at. Supports Date (mock), Firestore
// Timestamp (toMillis()), and ISO strings; returns 0 when absent/invalid.
export function createdMillis(record) {
  const v = record?.created_at
  if (!v) return 0
  if (typeof v.toMillis === 'function') return v.toMillis()
  if (v instanceof Date) return v.getTime()
  const parsed = new Date(v).getTime()
  return Number.isNaN(parsed) ? 0 : parsed
}

// Newest-first comparator by created_at.
export function byNewest(a, b) {
  return createdMillis(b) - createdMillis(a)
}

// Milliseconds for any timestamp-ish value (Date, Firestore Timestamp, ISO).
// Returns null when absent/invalid so callers can distinguish "no value".
export function valueMillis(v) {
  if (!v) return null
  if (typeof v.toMillis === 'function') return v.toMillis()
  if (v instanceof Date) return v.getTime()
  const parsed = new Date(v).getTime()
  return Number.isNaN(parsed) ? null : parsed
}

// A short local date+time for a timestamp-ish value, or "" when absent.
export function formatClock(v) {
  const ms = valueMillis(v)
  if (ms == null) return ''
  try {
    return new Date(ms).toLocaleString([], {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return ''
  }
}

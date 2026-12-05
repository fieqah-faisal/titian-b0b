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

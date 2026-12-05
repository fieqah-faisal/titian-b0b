import { useEffect, useState } from 'react'
import {
  collection,
  limit,
  onSnapshot,
  orderBy,
  query,
  where,
} from 'firebase/firestore'
import { db, isFirebaseConfigured } from '../firebase'
import {
  mockCases,
  mockPlans,
  mockLog,
  mockMessages,
  mockRoads,
} from '../mock'

// Build a road_id -> status map from an array of road docs.
function roadsToMap(roads) {
  const map = {}
  for (const road of roads) map[road.id] = road.status
  return map
}

// Milliseconds for a log entry's `time`. Supports Date (mock), Firestore
// Timestamp (toMillis), and a null/unresolved serverTimestamp (treated as now
// so a just-written entry sorts to the top until the server value arrives).
function logMillis(entry) {
  const t = entry?.time
  if (!t) return Date.now()
  if (typeof t.toMillis === 'function') return t.toMillis()
  if (t instanceof Date) return t.getTime()
  const parsed = new Date(t).getTime()
  return Number.isNaN(parsed) ? Date.now() : parsed
}

// Merge two log arrays, newest first, de-duplicated by id, capped at 20.
function mergeLog(a, b) {
  const byId = new Map()
  for (const e of [...a, ...b]) byId.set(e.id, e)
  return [...byId.values()].sort((x, y) => logMillis(y) - logMillis(x)).slice(0, 20)
}

// Given all plans and the cases, attach the current and previous plan version
// to each case. Plans are sorted by version in the browser (no Firestore index
// needed). current = the plan whose id is case.current_plan_id; previous = the
// plan with the next-lower version for that case.
function attachPlans(cases, plans) {
  const byCase = {}
  for (const plan of plans) {
    ;(byCase[plan.case_id] ??= []).push(plan)
  }
  for (const list of Object.values(byCase)) {
    list.sort((a, b) => a.version - b.version)
  }

  return cases.map((c) => {
    const list = byCase[c.id] ?? []
    const currentIndex = c.current_plan_id
      ? list.findIndex((p) => p.id === c.current_plan_id)
      : list.length - 1
    const current = currentIndex >= 0 ? list[currentIndex] : null
    const previous = currentIndex > 0 ? list[currentIndex - 1] : null
    return { ...c, plans: list, current_plan: current, previous_plan: previous }
  })
}

// Mock log, newest first. Kept separately so mock mode can merge live log
// entries (e.g. road taps) on top of it.
const MOCK_LOG = [...mockLog].sort((a, b) => logMillis(b) - logMillis(a))

const MOCK_SNAPSHOT = {
  loading: false,
  usingMock: true,
  cases: attachPlans(mockCases, mockPlans),
  log: MOCK_LOG.slice(0, 20),
  messages: mockMessages,
  roads: roadsToMap(mockRoads),
  roadDocs: mockRoads,
}

// Force mock data when VITE_USE_MOCK=true, even if Firebase is configured.
const forceMock = import.meta.env.VITE_USE_MOCK === 'true'
// Use mock data when forced, or when Firebase isn't configured at all.
const useMock = forceMock || !isFirebaseConfigured

export function useLiveData() {
  const [data, setData] = useState(() =>
    useMock
      ? MOCK_SNAPSHOT
      : {
          loading: true,
          usingMock: false,
          cases: [],
          log: [],
          messages: [],
          roads: {},
          roadDocs: [],
        },
  )

  useEffect(() => {
    // Nothing to subscribe to without a Firestore connection.
    if (!db) return undefined

    const docs = (snap) => snap.docs.map((d) => ({ id: d.id, ...d.data() }))
    const unsubscribers = []

    // Roads are real entities, so we always read them live from Firestore —
    // even in mock mode, where everything else comes from mock data.
    unsubscribers.push(
      onSnapshot(collection(db, 'roads'), (snap) => {
        const roadDocs = docs(snap)
        setData((prev) => ({
          ...prev,
          roads: roadsToMap(roadDocs),
          roadDocs,
        }))
      }),
    )

    if (useMock) {
      // Cases/plans/messages stay from the mock snapshot. The log, however,
      // merges live entries (e.g. road taps) on top of the mock log so they
      // show up immediately.
      unsubscribers.push(
        onSnapshot(
          query(collection(db, 'log'), orderBy('time', 'desc'), limit(20)),
          (snap) =>
            setData((prev) => ({ ...prev, log: mergeLog(MOCK_LOG, docs(snap)) })),
        ),
      )
    } else {
      // Raw snapshot holders; recombined whenever either updates.
      let rawCases = []
      let rawPlans = []

      const recombine = () => {
        setData((prev) => ({
          ...prev,
          loading: false,
          cases: attachPlans(rawCases, rawPlans),
        }))
      }

      // cases where merged_into == null
      unsubscribers.push(
        onSnapshot(
          query(collection(db, 'cases'), where('merged_into', '==', null)),
          (snap) => {
            rawCases = docs(snap)
            recombine()
          },
        ),
      )

      // plans: listen to all, group + sort by version in the browser so no
      // composite index is required.
      unsubscribers.push(
        onSnapshot(collection(db, 'plans'), (snap) => {
          rawPlans = docs(snap)
          recombine()
        }),
      )

      // log ordered by time descending, newest 20
      unsubscribers.push(
        onSnapshot(
          query(collection(db, 'log'), orderBy('time', 'desc'), limit(20)),
          (snap) => setData((prev) => ({ ...prev, log: docs(snap) })),
        ),
      )

      // messages where status == "waiting"
      unsubscribers.push(
        onSnapshot(
          query(collection(db, 'messages'), where('status', '==', 'waiting')),
          (snap) => setData((prev) => ({ ...prev, messages: docs(snap) })),
        ),
      )
    }

    // Clean up every listener on unmount.
    return () => {
      for (const unsub of unsubscribers) unsub()
    }
  }, [])

  return data
}

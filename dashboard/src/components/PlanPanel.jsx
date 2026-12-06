import { useEffect, useRef, useState } from 'react'
import {
  addDoc,
  collection,
  doc,
  serverTimestamp,
  updateDoc,
} from 'firebase/firestore'
import { db } from '../firebase'
import { humanizeRoadIds, roadDisplayName } from '../lib/display'
import { useRoadNames } from '../hooks/useRoadNames'

function etaLabel(min) {
  return min != null ? `${min} min` : 'ETA unknown'
}

// Small badge describing the responder mode.
function ResponderBadge({ responder }) {
  const map = {
    vehicle: { label: '🚚 Vehicle', cls: 'bg-blue-100 text-blue-800' },
    boat: { label: '🛟 Boat', cls: 'bg-cyan-100 text-cyan-800' },
    none: { label: '⚠ No approach', cls: 'bg-red-100 text-red-800' },
  }
  const r = map[responder] ?? { label: responder, cls: 'bg-slate-100 text-slate-600' }
  return <span className={`tt-chip ${r.cls}`}>{r.label}</span>
}

// "Staging A, 8 min" for a plan's from_point + eta.
function pointLabel(plan) {
  if (!plan) return '—'
  const name = plan.from_point?.name ?? 'unknown start'
  return `${name}, ${etaLabel(plan.eta_min)}`
}

const shortText = (s) => (s ?? '').slice(0, 40)

// Waiting messages for the selected case: editable text, then approve/send.
function MessagesSection({ selectedCase, messages = [], usingMock }) {
  // Edited text per message id (falls back to the message's own text).
  const [drafts, setDrafts] = useState({})
  const [busyId, setBusyId] = useState(null)
  const [toast, setToast] = useState(null)

  if (!selectedCase) return null

  const waiting = messages.filter(
    (m) => m.status === 'waiting' && m.case_id === selectedCase.id,
  )

  const flash = (type, message) => {
    setToast({ type, message })
    setTimeout(() => setToast(null), 2500)
  }

  const draftFor = (m) => drafts[m.id] ?? m.text ?? ''

  const approve = async (m) => {
    if (busyId) return
    const text = draftFor(m).trim()
    if (!text) return

    // chat_id set -> bot sends; null -> coordinator sent it by phone.
    const nextStatus = m.chat_id ? 'approved' : 'sent_by_phone'

    if (usingMock) {
      flash('mock', 'Mock mode: not saved')
      return
    }
    if (!db) return

    setBusyId(m.id)
    try {
      await updateDoc(doc(db, 'messages', m.id), {
        status: nextStatus,
        text,
      })
      await addDoc(collection(db, 'log'), {
        time: serverTimestamp(),
        case_id: selectedCase.id,
        actor: 'coordinator',
        tool: 'approve_message',
        summary: `Approved message: ${shortText(text)}`,
      })
    } catch {
      flash('error', 'Could not save. Try again.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="mt-4 border-t border-slate-200 pt-3">
      <h3 className="tt-title flex items-center gap-2">
        <span aria-hidden="true">💬</span> Messages to send
        {waiting.length > 0 && (
          <span className="tt-chip bg-blue-100 text-blue-700">{waiting.length}</span>
        )}
      </h3>

      {waiting.length === 0 ? (
        <p className="tt-meta mt-1">No messages waiting.</p>
      ) : (
        <ul className="mt-2 flex flex-col gap-3">
          {waiting.map((m) => {
            const byPhone = !m.chat_id
            return (
              <li key={m.id} className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
                <div className="flex items-center justify-between text-xs font-medium">
                  <span className="tt-chip bg-slate-200 text-slate-600 uppercase">
                    {m.language}
                  </span>
                  <span className="text-slate-500">
                    {byPhone ? '📞 phone' : '🤖 via bot'}
                  </span>
                </div>
                <textarea
                  value={draftFor(m)}
                  onChange={(e) =>
                    setDrafts((d) => ({ ...d, [m.id]: e.target.value }))
                  }
                  rows={3}
                  className="tt-input mt-2 resize-y bg-white"
                />
                <button
                  type="button"
                  onClick={() => approve(m)}
                  disabled={!draftFor(m).trim() || busyId === m.id}
                  className="tt-btn-primary mt-2 w-full"
                >
                  {busyId === m.id
                    ? 'Saving…'
                    : byPhone
                      ? '📞 Mark sent by phone'
                      : '✓ Approve & send'}
                </button>
              </li>
            )
          })}
        </ul>
      )}

      {toast && (
        <p
          className={`mt-2 inline-block rounded-md px-2 py-0.5 text-sm font-medium ${
            toast.type === 'mock'
              ? 'bg-amber-100 text-amber-800'
              : 'text-red-700'
          }`}
        >
          {toast.message}
        </p>
      )}
    </div>
  )
}

function PlanPanel({
  selectedCase = null,
  messages = [],
  usingMock = false,
  settingLocation = false,
  onToggleSetLocation,
}) {
  const current = selectedCase?.current_plan ?? null
  const previous = selectedCase?.previous_plan ?? null
  const roadNames = useRoadNames()

  const [editing, setEditing] = useState(false)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState(null) // { type, message }
  // Two-step confirm for resolving: { status, label } once armed, else null.
  const [pendingResolve, setPendingResolve] = useState(null)
  const resolveTimerRef = useRef(null)

  // Clear the arm-timer on unmount, and whenever the selected case changes
  // (so an armed confirm never carries over to a different case).
  useEffect(() => {
    return () => {
      if (resolveTimerRef.current) clearTimeout(resolveTimerRef.current)
    }
  }, [])
  useEffect(() => {
    setPendingResolve(null)
    if (resolveTimerRef.current) clearTimeout(resolveTimerRef.current)
  }, [selectedCase?.id])

  // Arm a resolve action; auto-cancels after 4s if not confirmed.
  const armResolve = (nextStatus, label) => {
    setStatus(null)
    setPendingResolve({ status: nextStatus, label })
    if (resolveTimerRef.current) clearTimeout(resolveTimerRef.current)
    resolveTimerRef.current = setTimeout(() => setPendingResolve(null), 4000)
  }
  const cancelResolve = () => {
    setPendingResolve(null)
    if (resolveTimerRef.current) clearTimeout(resolveTimerRef.current)
  }

  // In mock mode the case IDs don't exist in Firestore, so writing would fail
  // and leave junk in the log. Buttons still work, but only show a toast.
  const canWrite = Boolean(db) && Boolean(selectedCase?.id) && !usingMock

  const logEntry = (tool, summary) =>
    addDoc(collection(db, 'log'), {
      time: serverTimestamp(),
      case_id: selectedCase.id,
      actor: 'coordinator',
      tool,
      summary,
    })

  const approveDispatch = async () => {
    if (busy) return
    if (usingMock) {
      setStatus({ type: 'mock', message: 'Mock mode: not saved' })
      return
    }
    if (!canWrite) return
    setBusy(true)
    setStatus(null)
    try {
      await updateDoc(doc(db, 'cases', selectedCase.id), {
        status: 'dispatched',
        dispatched_at: serverTimestamp(),
        updated_at: serverTimestamp(),
      })
      await logEntry(
        'dispatch',
        `Approved dispatch on plan version ${current.version}.`,
      )
      setStatus({ type: 'ok', message: 'Dispatch approved.' })
    } catch {
      setStatus({ type: 'error', message: 'Could not approve. Try again.' })
    } finally {
      setBusy(false)
    }
  }

  const saveNote = async () => {
    if (busy) return
    const trimmed = note.trim()
    if (!trimmed) return
    if (usingMock) {
      setNote('')
      setEditing(false)
      setStatus({ type: 'mock', message: 'Mock mode: not saved' })
      return
    }
    if (!canWrite) return
    setBusy(true)
    setStatus(null)
    try {
      await logEntry('note', `Coordinator note: ${trimmed}`)
      setNote('')
      setEditing(false)
      setStatus({ type: 'ok', message: 'Note saved to log.' })
    } catch {
      setStatus({ type: 'error', message: 'Could not save note. Try again.' })
    } finally {
      setBusy(false)
    }
  }

  // Resolve the case to a terminal status (rescued / handed_to_999 / closed).
  // Called only after the two-step confirm.
  const resolveCase = async (nextStatus, label) => {
    cancelResolve()
    if (busy) return
    if (usingMock) {
      setStatus({ type: 'mock', message: 'Mock mode: not saved' })
      return
    }
    if (!canWrite) return
    setBusy(true)
    setStatus(null)
    try {
      await updateDoc(doc(db, 'cases', selectedCase.id), {
        status: nextStatus,
        updated_at: serverTimestamp(),
      })
      await logEntry('resolve', `Case marked ${label}.`)
      setStatus({ type: 'ok', message: `Marked ${label}.` })
    } catch {
      setStatus({ type: 'error', message: 'Could not resolve. Try again.' })
    } finally {
      setBusy(false)
    }
  }

  // ---- render --------------------------------------------------------------

  // Shared feedback line (dispatch / note / firebase status).
  const feedback = (
    <>
      {!canWrite && !usingMock && <p className="tt-meta mt-2">Firebase not connected</p>}
      {status && (
        <p
          className={`mt-2 inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-sm font-medium ${
            status.type === 'ok'
              ? 'bg-green-100 text-green-800'
              : status.type === 'mock'
                ? 'bg-amber-100 text-amber-800'
                : 'bg-red-100 text-red-800'
          }`}
        >
          {status.message}
        </p>
      )}
    </>
  )

  const dispatchButtons = (
    <>
      <div className="mt-3 flex gap-2">
        <button
          type="button"
          onClick={approveDispatch}
          disabled={(!canWrite && !usingMock) || busy}
          className="tt-btn-success flex-1"
        >
          {busy ? 'Working…' : '✓ Approve dispatch'}
        </button>
        <button
          type="button"
          onClick={() => setEditing((v) => !v)}
          disabled={(!canWrite && !usingMock) || busy}
          className="tt-btn-ghost"
        >
          Edit
        </button>
      </div>
      {editing && (
        <div className="mt-2 flex flex-col gap-2">
          <textarea
            value={note}
            onChange={(e) => setNote(e.target.value)}
            rows={2}
            placeholder="Add a note for the log…"
            className="tt-input resize-y"
          />
          <button
            type="button"
            onClick={saveNote}
            disabled={!note.trim() || busy}
            className="tt-btn-ghost self-start"
          >
            Save note
          </button>
        </div>
      )}
      {feedback}
    </>
  )

  let body
  if (!current) {
    body = (
      <div className="mt-3 flex flex-col items-center gap-1 rounded-lg bg-slate-50 py-6 text-center">
        <span className="text-2xl" aria-hidden="true">🗺️</span>
        <p className="font-medium text-slate-600">
          {selectedCase ? 'No plan yet' : 'No case selected'}
        </p>
        <p className="tt-meta">
          {selectedCase
            ? 'The agent will plan a route once the location is set.'
            : 'Select a case from the queue.'}
        </p>
      </div>
    )
  } else if (current.responder === 'none') {
    const checks = current.field_check_road_ids ?? []
    body = (
      <div className="mt-3 rounded-lg border border-red-200 bg-red-50 p-3">
        <p className="flex items-center gap-2 font-semibold text-red-800">
          <span aria-hidden="true">⚠</span> No verified ground approach
        </p>
        {current.reason && (
          <p className="mt-1 text-sm text-slate-600">{current.reason}</p>
        )}
        <p className="mt-2 text-sm font-medium text-slate-700">Roads to field-check:</p>
        {checks.length > 0 ? (
          <ul className="mt-1 flex flex-wrap gap-1">
            {checks.map((rid) => (
              <li key={rid} className="tt-chip bg-white text-xs text-slate-700">
                {roadDisplayName(roadNames[rid])}
              </li>
            ))}
          </ul>
        ) : (
          <p className="tt-meta mt-1">None listed.</p>
        )}
        {dispatchButtons}
      </div>
    )
  } else if (current.version > 1) {
    body = (
      <div className="mt-3 rounded-lg border border-amber-300 bg-amber-50 p-3">
        <div className="flex items-center justify-between">
          <p className="flex items-center gap-2 font-bold text-amber-800">
            <span aria-hidden="true">🔄</span> Plan changed
          </p>
          <ResponderBadge responder={current.responder} />
        </div>

        {current.what_changed && (
          <p className="mt-2 text-slate-700">
            {humanizeRoadIds(current.what_changed, roadNames)}
          </p>
        )}

        <div className="mt-3 flex items-center gap-2 rounded-lg bg-white/70 p-2 text-sm">
          <span className="text-slate-500 line-through">{pointLabel(previous)}</span>
          <span className="text-amber-600" aria-hidden="true">→</span>
          <span className="font-semibold text-slate-900">{pointLabel(current)}</span>
        </div>

        {current.reason && (
          <p className="mt-2 text-sm text-slate-600">
            <span className="font-semibold text-slate-700">Why:</span> {current.reason}
          </p>
        )}

        {dispatchButtons}
      </div>
    )
  } else {
    body = (
      <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
        <div className="flex items-center justify-between">
          <span className="tt-chip bg-slate-200 text-slate-600">
            Version {current.version}
          </span>
          <ResponderBadge responder={current.responder} />
        </div>
        <div className="mt-3 flex items-center gap-2 text-base">
          <span className="text-slate-500">📍 from</span>
          <span className="font-semibold text-slate-900">
            {current.from_point?.name ?? 'unknown start'}
          </span>
          <span className="ml-auto rounded-md bg-blue-600 px-2 py-0.5 text-sm font-semibold text-white">
            {etaLabel(current.eta_min)}
          </span>
        </div>
        {current.reason && (
          <p className="mt-2 text-sm text-slate-600">
            <span className="font-semibold text-slate-700">Why:</span> {current.reason}
          </p>
        )}
      </div>
    )
  }

  const locationButtonLabel =
    selectedCase?.location_status === 'confirmed' ? 'Change location' : 'Set location'

  return (
    <section className="tt-card p-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="tt-title flex items-center gap-2">
          <span aria-hidden="true">🧭</span> Plan
        </h2>
        {selectedCase && (
          <button
            type="button"
            onClick={() => onToggleSetLocation?.()}
            aria-pressed={settingLocation}
            className={`rounded-lg px-2.5 py-1.5 text-sm font-medium transition-colors ${
              settingLocation
                ? 'bg-blue-600 text-white'
                : 'border border-slate-300 text-slate-700 hover:bg-slate-50'
            }`}
          >
            {settingLocation ? '✕ Cancel' : `📍 ${locationButtonLabel}`}
          </button>
        )}
      </div>
      {body}

      {selectedCase &&
        !['rescued', 'handed_to_999', 'closed'].includes(selectedCase.status) && (
          <div className="mt-4 border-t border-slate-200 pt-3">
            <h3 className="tt-title flex items-center gap-2">
              <span aria-hidden="true">🏁</span> Resolve case
            </h3>
            {pendingResolve ? (
              <div className="mt-2 flex flex-col gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2.5">
                <p className="text-sm font-medium text-amber-800">
                  Mark this case <strong>{pendingResolve.label}</strong>? This moves
                  it to Resolved.
                </p>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() =>
                      resolveCase(pendingResolve.status, pendingResolve.label)
                    }
                    disabled={busy}
                    className="tt-btn-danger flex-1"
                  >
                    {busy ? 'Working…' : `Confirm ${pendingResolve.label}`}
                  </button>
                  <button
                    type="button"
                    onClick={cancelResolve}
                    disabled={busy}
                    className="tt-btn-ghost"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            ) : (
              <div className="mt-2 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => armResolve('rescued', 'rescued')}
                  disabled={(!canWrite && !usingMock) || busy}
                  className="tt-btn-success flex-1"
                >
                  ✓ Rescued
                </button>
                <button
                  type="button"
                  onClick={() => armResolve('handed_to_999', 'handed to 999')}
                  disabled={(!canWrite && !usingMock) || busy}
                  className="tt-btn-ghost flex-1"
                >
                  ☎ 999
                </button>
                <button
                  type="button"
                  onClick={() => armResolve('closed', 'closed')}
                  disabled={(!canWrite && !usingMock) || busy}
                  className="tt-btn-ghost flex-1"
                >
                  Close
                </button>
              </div>
            )}
          </div>
        )}

      {selectedCase &&
        ['rescued', 'handed_to_999', 'closed'].includes(selectedCase.status) && (
          <div className="mt-4 flex items-center gap-2 rounded-lg bg-green-50 px-3 py-2 text-sm font-medium text-green-800">
            <span aria-hidden="true">✅</span>
            Case resolved — {selectedCase.status.replace(/_/g, ' ')}
          </div>
        )}

      <MessagesSection
        selectedCase={selectedCase}
        messages={messages}
        usingMock={usingMock}
      />
    </section>
  )
}

export default PlanPanel

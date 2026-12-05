import { useState } from 'react'
import {
  addDoc,
  collection,
  doc,
  serverTimestamp,
  updateDoc,
} from 'firebase/firestore'
import { db } from '../firebase'

function etaLabel(min) {
  return min != null ? `${min} min` : 'ETA unknown'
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
    <div className="mt-4 border-t border-gray-200 pt-3">
      <h3 className="text-base font-semibold text-gray-800">Messages to send</h3>

      {waiting.length === 0 ? (
        <p className="mt-1 text-sm text-gray-500">No messages waiting.</p>
      ) : (
        <ul className="mt-2 flex flex-col gap-3">
          {waiting.map((m) => {
            const byPhone = !m.chat_id
            return (
              <li key={m.id} className="rounded border border-gray-200 p-2">
                <div className="flex items-center justify-between text-sm text-gray-500">
                  <span className="uppercase">{m.language}</span>
                  <span>{byPhone ? 'no chat — phone' : 'via bot'}</span>
                </div>
                <textarea
                  value={draftFor(m)}
                  onChange={(e) =>
                    setDrafts((d) => ({ ...d, [m.id]: e.target.value }))
                  }
                  rows={3}
                  className="mt-1 w-full resize-y rounded border border-gray-300 p-2 text-base"
                />
                <button
                  type="button"
                  onClick={() => approve(m)}
                  disabled={!draftFor(m).trim() || busyId === m.id}
                  className="mt-1 rounded bg-blue-600 px-3 py-1.5 text-base font-medium text-white disabled:cursor-not-allowed disabled:bg-gray-300"
                >
                  {busyId === m.id
                    ? 'Saving…'
                    : byPhone
                      ? 'Mark sent by phone'
                      : 'Approve and send'}
                </button>
              </li>
            )
          })}
        </ul>
      )}

      {toast && (
        <p
          className={`mt-2 inline-block rounded px-2 py-0.5 text-sm font-medium ${
            toast.type === 'mock'
              ? 'bg-yellow-100 text-yellow-800'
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

  const [editing, setEditing] = useState(false)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState(null) // { type, message }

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

  // ---- render --------------------------------------------------------------

  let body
  if (!current) {
    body = (
      <p className="mt-2 text-base text-gray-500">
        {selectedCase ? 'No plan yet for this case.' : 'No case selected.'}
      </p>
    )
  } else if (current.responder === 'none') {
    // No drivable/boatable route: show the manual field checks.
    const checks = current.field_check_road_ids ?? []
    body = (
      <div className="mt-2 text-base text-gray-800">
        <p className="font-semibold text-red-700">No verified ground approach</p>
        {current.reason && (
          <p className="mt-1 text-sm text-gray-600">{current.reason}</p>
        )}
        <p className="mt-2 text-sm font-medium text-gray-700">
          Roads to field-check:
        </p>
        {checks.length > 0 ? (
          <ul className="mt-1 flex flex-wrap gap-1">
            {checks.map((rid) => (
              <li
                key={rid}
                className="rounded bg-gray-100 px-2 py-0.5 text-sm text-gray-700"
              >
                {rid}
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-1 text-sm text-gray-500">None listed.</p>
        )}
      </div>
    )
  } else if (current.version > 1) {
    // Re-planned: highlighted "Plan changed" card with before -> after.
    body = (
      <div className="mt-2 rounded-lg border-2 border-amber-400 bg-amber-50 p-3 text-base text-gray-800">
        <p className="font-bold text-amber-800">Plan changed</p>

        {current.what_changed && <p className="mt-1">{current.what_changed}</p>}

        <p className="mt-2 font-medium">
          {pointLabel(previous)}{' '}
          <span className="text-gray-500">→</span> {pointLabel(current)}
        </p>

        {current.reason && (
          <p className="mt-2 text-sm">
            <span className="font-semibold">Reason:</span> {current.reason}
          </p>
        )}

        <div className="mt-3 flex gap-2">
          <button
            type="button"
            onClick={approveDispatch}
            disabled={(!canWrite && !usingMock) || busy}
            className="rounded bg-blue-600 px-3 py-1.5 text-base font-medium text-white disabled:cursor-not-allowed disabled:bg-gray-300"
          >
            {busy ? 'Working…' : 'Approve dispatch'}
          </button>
          <button
            type="button"
            onClick={() => setEditing((v) => !v)}
            disabled={(!canWrite && !usingMock) || busy}
            className="rounded border border-gray-400 px-3 py-1.5 text-base font-medium text-gray-700 disabled:cursor-not-allowed disabled:opacity-50"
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
              className="w-full resize-y rounded border border-gray-300 p-2 text-base"
            />
            <button
              type="button"
              onClick={saveNote}
              disabled={!note.trim() || busy}
              className="self-start rounded bg-gray-700 px-3 py-1.5 text-base font-medium text-white disabled:cursor-not-allowed disabled:bg-gray-300"
            >
              Save note
            </button>
          </div>
        )}

        {!canWrite && !usingMock && (
          <p className="mt-2 text-sm text-gray-500">Firebase not connected</p>
        )}
        {status && (
          <p
            className={`mt-2 inline-block rounded px-2 py-0.5 text-sm font-medium ${
              status.type === 'ok'
                ? 'text-green-700'
                : status.type === 'mock'
                  ? 'bg-yellow-100 text-yellow-800'
                  : 'text-red-700'
            }`}
          >
            {status.message}
          </p>
        )}
      </div>
    )
  } else {
    // Version 1: plain plan.
    body = (
      <div className="mt-2 text-base text-gray-800">
        <p>
          <span className="font-semibold">Version {current.version}</span> ·{' '}
          {current.responder} from {current.from_point?.name}
        </p>
        <p className="mt-1">ETA: {etaLabel(current.eta_min)}</p>
        {current.reason && (
          <p className="mt-2 text-sm">
            <span className="font-semibold">Reason:</span> {current.reason}
          </p>
        )}
      </div>
    )
  }

  const locationButtonLabel =
    selectedCase?.location_status === 'confirmed' ? 'Change location' : 'Set location'

  return (
    <section className="rounded-lg border border-gray-300 bg-white p-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-base font-semibold text-gray-800">Plan</h2>
        {selectedCase && (
          <button
            type="button"
            onClick={() => onToggleSetLocation?.()}
            aria-pressed={settingLocation}
            className={`rounded px-2 py-1 text-sm font-medium ${
              settingLocation
                ? 'bg-blue-600 text-white'
                : 'border border-gray-400 text-gray-700 hover:bg-gray-50'
            }`}
          >
            {settingLocation ? 'Cancel' : locationButtonLabel}
          </button>
        )}
      </div>
      {body}

      <MessagesSection
        selectedCase={selectedCase}
        messages={messages}
        usingMock={usingMock}
      />
    </section>
  )
}

export default PlanPanel

import { useRef, useState } from 'react'
import { addDoc, collection, serverTimestamp } from 'firebase/firestore'
import { db, isFirebaseConfigured } from '../firebase'

const MAX_EDGE = 800 // px, longest side
const JPEG_QUALITY = 0.7
const MAX_B64_CHARS = 900_000

// Scale an image file to max 800px on the longest side, export JPEG q0.7, and
// return ONLY the base64 payload (no "data:image/jpeg;base64," prefix).
function fileToScaledBase64(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file)
    const img = new Image()
    img.onload = () => {
      URL.revokeObjectURL(url)
      const longest = Math.max(img.width, img.height)
      const scale = longest > MAX_EDGE ? MAX_EDGE / longest : 1
      const w = Math.round(img.width * scale)
      const h = Math.round(img.height * scale)
      const canvas = document.createElement('canvas')
      canvas.width = w
      canvas.height = h
      const ctx = canvas.getContext('2d')
      ctx.drawImage(img, 0, 0, w, h)
      const dataUrl = canvas.toDataURL('image/jpeg', JPEG_QUALITY)
      const base64 = dataUrl.split(',')[1] ?? ''
      resolve(base64)
    }
    img.onerror = () => {
      URL.revokeObjectURL(url)
      reject(new Error('Could not read that image.'))
    }
    img.src = url
  })
}

function PasteBox({ usingMock = false, onPasteSubmitted }) {
  const [text, setText] = useState('')
  const [imageFile, setImageFile] = useState(null)
  const [previewUrl, setPreviewUrl] = useState(null)
  const [status, setStatus] = useState(null) // { type: 'ok' | 'error', message }
  const [submitting, setSubmitting] = useState(false)
  const fileInputRef = useRef(null)

  const setImage = (file) => {
    if (!file || !file.type.startsWith('image/')) return
    setImageFile(file)
    setPreviewUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev)
      return URL.createObjectURL(file)
    })
    setStatus(null)
  }

  const clearImage = () => {
    setImageFile(null)
    setPreviewUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev)
      return null
    })
    if (fileInputRef.current) fileInputRef.current.value = ''
  }

  const handlePaste = (e) => {
    const item = [...e.clipboardData.items].find((it) => it.type.startsWith('image/'))
    if (item) {
      const file = item.getAsFile()
      if (file) {
        e.preventDefault()
        setImage(file)
      }
    }
  }

  const handleDrop = (e) => {
    e.preventDefault()
    const file = [...e.dataTransfer.files].find((f) => f.type.startsWith('image/'))
    if (file) setImage(file)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setStatus(null)

    if (!isFirebaseConfigured || !db) return // Submit is disabled anyway
    const trimmed = text.trim()
    if (!trimmed && !imageFile) return

    setSubmitting(true)
    try {
      let imageB64 = null
      if (imageFile) {
        imageB64 = await fileToScaledBase64(imageFile)
        if (imageB64.length > MAX_B64_CHARS) {
          setStatus({
            type: 'error',
            message: 'Image is too large even after scaling. Try a smaller crop.',
          })
          setSubmitting(false)
          return
        }
      }

      await addDoc(collection(db, 'reports'), {
        source: 'paste',
        text: trimmed || null,
        image_b64: imageB64,
        location: null,
        chat_id: null,
        sender_hash: null,
        received_at: serverTimestamp(),
        processed: false,
        case_id: null,
      })

      setText('')
      clearImage()
      setStatus({ type: 'ok', message: 'Sent to Titian Agent' })
      onPasteSubmitted?.()
    } catch {
      setStatus({ type: 'error', message: 'Could not send. Please try again.' })
    } finally {
      setSubmitting(false)
    }
  }

  const canSubmit =
    isFirebaseConfigured && !submitting && (text.trim().length > 0 || imageFile)

  return (
    <section className="tt-card p-4">
      <div className="flex items-center justify-between">
        <h2 className="tt-title flex items-center gap-2">
          <span aria-hidden="true">📝</span> New report
        </h2>
        {usingMock && (
          <span className="tt-chip bg-amber-100 text-amber-800">mock</span>
        )}
      </div>

      <form onSubmit={handleSubmit} className="mt-3 flex flex-col gap-2.5">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onPaste={handlePaste}
          onDrop={handleDrop}
          onDragOver={(e) => e.preventDefault()}
          rows={3}
          placeholder="Paste a WhatsApp message… or Ctrl+V / drop a screenshot"
          className="tt-input resize-y"
        />

        {previewUrl ? (
          <div className="flex items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 p-2">
            <img
              src={previewUrl}
              alt="Attached preview"
              className="h-14 w-14 rounded-md border border-slate-200 object-cover"
            />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-slate-700">
                Image attached
              </p>
              <button
                type="button"
                onClick={clearImage}
                className="text-sm font-medium text-red-600 hover:underline"
              >
                Remove
              </button>
            </div>
          </div>
        ) : (
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="flex items-center justify-center gap-2 rounded-lg border border-dashed border-slate-300 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-500 hover:border-slate-400 hover:text-slate-700"
          >
            <span aria-hidden="true">📎</span> Attach a screenshot
          </button>
        )}
        <input
          ref={fileInputRef}
          type="file"
          accept="image/*"
          onChange={(e) => setImage(e.target.files?.[0])}
          className="hidden"
        />

        <button type="submit" disabled={!canSubmit} className="tt-btn-primary w-full">
          {submitting ? 'Sending…' : 'Send to Titian Agent'}
        </button>

        {!isFirebaseConfigured && (
          <p className="tt-meta">Firebase not connected</p>
        )}
        {status && (
          <p
            className={`flex items-center gap-1.5 text-sm font-medium ${
              status.type === 'ok' ? 'text-green-700' : 'text-red-700'
            }`}
          >
            <span aria-hidden="true">{status.type === 'ok' ? '✓' : '⚠'}</span>
            {status.message}
          </p>
        )}
      </form>
    </section>
  )
}

export default PasteBox

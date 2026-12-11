import { useEffect, useRef, useState } from 'react'

/** In-browser webcam capture with MediaRecorder; the clip stays in memory until you upload it. */
export default function WebcamRecorder({ onClip, disabled }) {
  const video = useRef(null)
  const rec = useRef(null)
  const stream = useRef(null)
  const chunks = useRef([])
  const [state, setState] = useState('idle') // idle | live | recording | unsupported | denied
  const [secs, setSecs] = useState(0)

  useEffect(() => () => stop(true), [])
  useEffect(() => {
    if (state !== 'recording') return
    const t = setInterval(() => setSecs((s) => s + 1), 1000)
    return () => clearInterval(t)
  }, [state])

  async function open() {
    if (!navigator.mediaDevices?.getUserMedia || typeof window.MediaRecorder === 'undefined') return setState('unsupported')
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({ video: { width: 1280, height: 720 }, audio: true })
      video.current.srcObject = stream.current
      await video.current.play()
      setState('live')
    } catch {
      setState('denied')
    }
  }
  function start() {
    chunks.current = []
    const type = ['video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm', 'video/mp4'].find((t) => MediaRecorder.isTypeSupported(t))
    rec.current = new MediaRecorder(stream.current, type ? { mimeType: type } : undefined)
    rec.current.ondataavailable = (e) => e.data.size && chunks.current.push(e.data)
    rec.current.onstop = () => {
      const mime = rec.current.mimeType || 'video/webm'
      const ext = mime.includes('mp4') ? 'mp4' : 'webm'
      onClip(new File(chunks.current, `webcam.${ext}`, { type: mime }))
      setState('live')
    }
    setSecs(0)
    rec.current.start(1000)
    setState('recording')
  }
  function stop(close = false) {
    if (rec.current?.state === 'recording') rec.current.stop()
    if (close) { stream.current?.getTracks().forEach((t) => t.stop()); stream.current = null }
  }

  if (state === 'unsupported') return <p className="text-warn text-sm">▲ This browser can't record video. Use “Upload a file” instead.</p>
  if (state === 'denied') return <p className="text-warn text-sm">▲ No camera found or permission was denied. Allow camera access in your browser, or upload a file instead.</p>
  return (
    <div className="space-y-3">
      <video ref={video} muted playsInline className={`w-full max-h-80 rounded-[14px] bg-base ${state === 'idle' ? 'hidden' : ''}`} style={{ transform: 'scaleX(-1)' }} aria-label="Webcam preview" />
      <div className="flex flex-wrap gap-2 items-center">
        {state === 'idle' && <button type="button" onClick={open} disabled={disabled} className="px-4 py-2 rounded-[14px] bg-raised hover:bg-purple-600">📷 Turn on camera</button>}
        {state === 'live' && <button type="button" onClick={start} disabled={disabled} className="px-4 py-2 rounded-[14px] bg-pink-400 text-base font-semibold">● Start recording</button>}
        {state === 'recording' && <button type="button" onClick={() => stop()} className="px-4 py-2 rounded-[14px] bg-bad text-base font-semibold">■ Stop ({secs} s)</button>}
        {state !== 'idle' && <button type="button" onClick={() => { stop(true); setState('idle') }} className="px-3 py-2 text-sm text-muted underline">Turn off camera</button>}
      </div>
      <p className="text-xs text-muted">The preview is mirrored like a mirror; the recording is not. Recording stays in this browser until you press Start analysis.</p>
    </div>
  )
}

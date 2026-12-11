/** Blocking error banner (role="alert") with friendly titles for the documented error codes. */
const TITLES = {
  NO_PERSON_DETECTED: 'No person detected',
  LOW_LIGHT: 'Video too dark',
  VIDEO_TOO_SHORT: 'Video too short',
  VIDEO_TOO_LONG: 'Video too long',
  UNSUPPORTED_FORMAT: 'Unsupported format',
  FILE_TOO_LARGE: 'File too large',
  VIDEO_UNREADABLE: 'Video could not be read',
  CONSENT_REQUIRED: 'Permission needed',
  TOO_MANY_ACTIVE_JOBS: 'Analysis already running',
  PIPELINE_ERROR: 'Analysis failed',
  UNAUTHENTICATED: 'Please sign in',
  INVALID_CREDENTIALS: 'Sign-in failed',
  EMAIL_TAKEN: 'Email already registered',
  FORBIDDEN: 'Not allowed',
  VALIDATION_ERROR: 'Check the form',
  SESSION_NOT_READY: 'Not ready yet',
}

export default function ErrorBanner({ error, onDismiss }) {
  if (!error) return null
  return (
    <div role="alert" className="rise rounded-[14px] border border-bad/60 bg-bad/10 p-4 flex gap-3 items-start">
      <span aria-hidden="true" className="text-bad text-xl leading-none">■</span>
      <div className="flex-1">
        <p className="font-semibold text-bad">{TITLES[error.code] || 'Something went wrong'}</p>
        <p className="text-text">{error.message}</p>
        {error.hint && <p className="text-muted text-sm mt-1">Tip: {error.hint}</p>}
      </div>
      {onDismiss && (
        <button onClick={onDismiss} className="text-muted hover:text-text text-sm" aria-label="Dismiss error">✕</button>
      )}
    </div>
  )
}

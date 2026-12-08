import React from 'react'
import { AlertTriangle, Info, Loader2 } from 'lucide-react'

export function LoadingState({ message = 'Loading…' }) {
  return (
    <div className="state-box" role="status" aria-live="polite">
      <Loader2 size={18} style={{ animation: 'spin 1s linear infinite', flexShrink: 0 }} aria-hidden="true" />
      <span>{message}</span>
    </div>
  )
}

export function ErrorState({ message = 'Something went wrong. Please retry.', action }) {
  return (
    <div className="state-box error" role="alert">
      <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
      <div style={{ flex: 1 }}>
        <div>{message}</div>
        {action && <div style={{ marginTop: 10 }}>{action}</div>}
      </div>
    </div>
  )
}

export function EmptyState({ title, message, action }) {
  return (
    <div className="state-box empty">
      <Info size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
      <div style={{ flex: 1 }}>
        {title && <strong style={{ display: 'block', color: 'var(--navy-deep)', marginBottom: 4 }}>{title}</strong>}
        <div>{message}</div>
        {action && <div style={{ marginTop: 12 }}>{action}</div>}
      </div>
    </div>
  )
}

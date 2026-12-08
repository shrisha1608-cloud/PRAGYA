import React from 'react'
import { AlertTriangle, CheckCircle2, Clock3, XCircle } from 'lucide-react'
import { useI18n } from '../../context/I18nContext'

export function resolveTone(status = '') {
  const s = String(status).toUpperCase()
  if (s === 'SUPPORTED' || s === 'INDEXED' || s === 'READY' || s === 'AVAILABLE') return 'success'
  if (s === 'PARTIALLY_SUPPORTED' || s === 'PROCESSING' || s === 'PENDING') return 'warning'
  if (s === 'UNSUPPORTED' || s === 'CONTRADICTED' || s === 'FAILED' || s === 'UNAVAILABLE') return 'danger'
  return 'neutral'
}

export default function StatusBadge({ status, label, tone }) {
  const { t } = useI18n()
  const key = String(status || '').toUpperCase()
  const resolvedTone = tone || resolveTone(key)
  const translated = key ? t(`status.${key}`) : ''
  const display = label || (translated && translated !== `status.${key}` ? translated : key.replace(/_/g, ' ') || 'UNKNOWN')

  const Icon =
    resolvedTone === 'success' ? CheckCircle2 :
    resolvedTone === 'warning' ? Clock3 :
    resolvedTone === 'danger' ? XCircle :
    AlertTriangle

  return (
    <span className={`status-badge ${resolvedTone}`}>
      <Icon size={13} aria-hidden="true" />
      <span>{display}</span>
    </span>
  )
}

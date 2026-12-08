import React, { useEffect, useState } from 'react'
import { BookOpen, FileText, X } from 'lucide-react'
import { getDocumentPage } from '../../services/api'
import { ErrorState, LoadingState } from './StateBlocks'

export default function SourceInspectorModal({ source, page, highlightQuote = '', onClose }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!source || !page) return
    let active = true
    setLoading(true)
    setError('')
    getDocumentPage(source, page)
      .then(res => { if (active) setData(res) })
      .catch(err => { if (active) setError(err?.message || 'Could not load source page.') })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [source, page])

  useEffect(() => {
    const onKey = e => { if (e.key === 'Escape') onClose?.() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  if (!source || !page) return null

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Source inspection: ${source} page ${page}`}
      onClick={onClose}
      style={{
        position: 'fixed',
        inset: 0,
        background: 'rgba(15, 23, 42, 0.55)',
        zIndex: 1000,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 20,
      }}
    >
      <div
        className="surface-card"
        onClick={e => e.stopPropagation()}
        style={{
          width: '100%',
          maxWidth: 780,
          maxHeight: '84vh',
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
          padding: 0,
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 12,
            padding: '16px 20px',
            borderBottom: '1px solid var(--border-subtle)',
            background: 'var(--warm-white)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
            <BookOpen size={18} color="var(--navy-primary)" style={{ flexShrink: 0 }} />
            <div style={{ minWidth: 0 }}>
              <strong style={{ display: 'block', color: 'var(--navy-deep)', fontSize: '0.95rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {source}
              </strong>
              <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                Verified Source Inspection · Page {page}
                {data?.chunk_count ? ` · ${data.chunk_count} indexed chunk(s)` : ''}
              </span>
            </div>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close source viewer">
            <X size={16} />
          </button>
        </div>

        <div style={{ padding: 20, overflowY: 'auto', display: 'grid', gap: 14 }}>
          {highlightQuote && (
            <div style={{ padding: '10px 14px', borderLeft: '3px solid var(--saffron)', background: 'var(--sandstone-soft)', borderRadius: 'var(--radius-sm)', fontSize: '0.86rem' }}>
              <strong style={{ display: 'block', fontSize: '0.75rem', textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--navy-deep)', marginBottom: 4 }}>
                Cited Excerpt
              </strong>
              <span>“{highlightQuote}”</span>
            </div>
          )}

          {loading && <LoadingState message={`Loading page ${page} from ${source}…`} />}
          {!loading && error && <ErrorState message={error} />}
          {!loading && !error && data && (
            <div style={{ display: 'grid', gap: 12 }}>
              {(data.chunks || []).map(chunk => (
                <div
                  key={chunk.chunk_id}
                  style={{
                    padding: 14,
                    border: '1px solid var(--border-subtle)',
                    borderRadius: 'var(--radius-sm)',
                    background: '#fff',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, fontSize: '0.76rem', color: 'var(--text-muted)' }}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                      <FileText size={12} /> Chunk #{chunk.chunk_id}
                    </span>
                    {chunk.section && <span>{chunk.section}</span>}
                  </div>
                  <p style={{ margin: 0, fontSize: '0.88rem', lineHeight: 1.65, color: 'var(--text-body)', whiteSpace: 'pre-wrap' }}>
                    {chunk.text}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

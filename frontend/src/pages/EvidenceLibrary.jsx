import React, { useEffect, useRef, useState } from 'react'
import { FileText, Info, RefreshCw, Search, UploadCloud } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import { useI18n } from '../context/I18nContext'
import { getDocuments, uploadDocument } from '../services/api'
import GovernmentPageHeader from '../components/common/GovernmentPageHeader'
import StatusBadge from '../components/common/StatusBadge'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StateBlocks'

export default function EvidenceLibrary() {
  const { user } = useAuth()
  const { t } = useI18n()
  const isAdmin = user?.role === 'admin'

  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [documents, setDocuments] = useState([])
  const [loading, setLoading] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const pollTimerRef = useRef(null)
  const fileInputRef = useRef(null)

  const clearPoll = () => {
    if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current)
      pollTimerRef.current = null
    }
  }

  const refresh = async () => {
    setLoading(true)
    setError('')
    try {
      const data = await getDocuments()
      setDocuments(data.documents || [])
    } catch (err) {
      setDocuments([])
      setError(err?.message || t('settings.healthFailed'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    refresh()
    return () => clearPoll()
  }, [])

  const onFileSelect = async e => {
    const file = e.target.files?.[0]
    if (fileInputRef.current) fileInputRef.current.value = ''
    if (!file || uploading) return

    clearPoll()
    setUploading(true)
    setError('')
    setNotice(t('library.uploadingNotice', { name: file.name }))

    try {
      const data = await uploadDocument(file)
      const uploaded = data.document
      setNotice(t('library.processingNotice', { name: uploaded.title }))
      setDocuments(prev => [uploaded, ...prev.filter(item => item.id !== uploaded.id)])

      let tries = 0
      pollTimerRef.current = setInterval(async () => {
        tries += 1
        try {
          const list = await getDocuments()
          const nextDocs = list.documents || []
          setDocuments(nextDocs)
          const current = nextDocs.find(x => x.id === uploaded.id)
          if (current && current.status && current.status !== 'PROCESSING') {
            clearPoll()
            if (current.status === 'INDEXED') {
              setNotice(t('library.indexedNotice', { name: current.title, chunks: current.chunks ?? 0 }))
            } else {
              setError(current.error || t('library.uploadFailed'))
              setNotice('')
            }
          }
        } catch {
          // continue polling
        }
        if (tries >= 60) {
          clearPoll()
          setNotice(t('library.timeoutNotice'))
        }
      }, 2000)
    } catch (err) {
      setError(err?.message || t('library.uploadFailed'))
      setNotice('')
    } finally {
      setUploading(false)
    }
  }

  const filtered = documents.filter(d => {
    const matchesText = `${d.title} ${d.type || ''} ${d.department || ''}`
      .toLowerCase()
      .includes(query.toLowerCase())
    const matchesStatus = statusFilter === 'ALL' || String(d.status || '').toUpperCase() === statusFilter
    return matchesText && matchesStatus
  })

  const filterLabels = {
    ALL: t('library.allDocs'),
    INDEXED: t('library.indexed'),
    PROCESSING: t('library.processing'),
    FAILED: t('library.failed'),
  }

  return (
    <>
      <GovernmentPageHeader
        title={t('library.title')}
        description={t('library.description')}
        headerKey="evidence"
        breadcrumbs={[{ label: t('nav.workspace'), to: '/workspace' }, { label: t('library.title') }]}
        actions={
          isAdmin ? (
            <label className="btn btn-primary btn-sm" style={{ cursor: uploading ? 'not-allowed' : 'pointer' }}>
              <UploadCloud size={15} /> {uploading ? t('library.uploading') : t('library.uploadBtn')}
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,application/pdf"
                onChange={onFileSelect}
                disabled={uploading}
                hidden
              />
            </label>
          ) : (
            <StatusBadge status="READ_ONLY" label={t('library.readOnly')} tone="neutral" />
          )
        }
      />

      <div className="workspace-content">
        <div className="surface-card">
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center', justifyContent: 'space-between', marginBottom: 16 }}>
            <div className="search-bar-row" style={{ flex: 1, minWidth: 220 }}>
              <Search size={16} color="var(--text-muted)" />
              <input
                value={query}
                onChange={e => setQuery(e.target.value)}
                placeholder={t('library.searchPlaceholder')}
                aria-label={t('a11y.searchDocuments')}
              />
            </div>

            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }} role="group" aria-label="Filter by status">
              {['ALL', 'INDEXED', 'PROCESSING', 'FAILED'].map(st => (
                <button
                  key={st}
                  type="button"
                  className={`btn btn-sm ${statusFilter === st ? 'btn-primary' : 'btn-secondary'}`}
                  onClick={() => setStatusFilter(st)}
                >
                  {filterLabels[st]}
                </button>
              ))}
              <button type="button" className="btn btn-secondary btn-sm" onClick={refresh} disabled={loading}>
                <RefreshCw size={14} /> {t('library.refresh')}
              </button>
            </div>
          </div>

          {notice && (
            <div className="state-box" style={{ marginBottom: 14 }}>
              <Info size={16} />
              <span>{notice}</span>
            </div>
          )}

          {error && <div style={{ marginBottom: 14 }}><ErrorState message={error} /></div>}

          {loading ? (
            <LoadingState message={t('library.loading')} />
          ) : filtered.length === 0 ? (
            <EmptyState
              title={t('library.emptyTitle')}
              message={documents.length === 0 ? t('library.emptyNoDocs') : t('library.emptyFiltered')}
            />
          ) : (
            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>{t('dashboard.colDocument')}</th>
                    <th>{t('library.colSource')}</th>
                    <th>{t('dashboard.colPages')}</th>
                    <th>{t('dashboard.colChunks')}</th>
                    <th>{t('library.colSections')}</th>
                    <th>{t('dashboard.colStatus')}</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map(doc => (
                    <tr key={doc.id || doc.title}>
                      <td>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                          <FileText size={16} color="var(--navy-primary)" style={{ flexShrink: 0 }} />
                          <div>
                            <strong style={{ color: 'var(--navy-deep)' }}>{doc.title}</strong>
                            {doc.error && (
                              <div style={{ fontSize: '0.78rem', color: 'var(--status-danger-text)' }}>{doc.error}</div>
                            )}
                          </div>
                        </div>
                      </td>
                      <td>{doc.department || t('library.title')}</td>
                      <td>{doc.pages ?? '—'}</td>
                      <td>{doc.chunks ?? '—'}</td>
                      <td>{doc.sections ?? '—'}</td>
                      <td><StatusBadge status={doc.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </>
  )
}

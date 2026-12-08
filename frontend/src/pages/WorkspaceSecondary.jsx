import React, { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  BookOpen,
  Database,
  Download,
  FileText,
  Globe2,
  Info,
  LogOut,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { SUPPORTED_LANGUAGES, useI18n } from '../context/I18nContext'
import { useAuth } from '../auth/AuthProvider'
import { getDocuments, health, triggerReindex } from '../services/api'
import GovernmentPageHeader from '../components/common/GovernmentPageHeader'
import StatusBadge from '../components/common/StatusBadge'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StateBlocks'

function downloadTextFile(filename, content) {
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

export function Insights() {
  const { t } = useI18n()
  const [docs, setDocs] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    getDocuments()
      .then(data => { if (active) setDocs(data.documents || []) })
      .catch(err => { if (active) setError(err?.message || t('settings.healthFailed')) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [t])

  const indexed = docs.filter(d => d.status === 'INDEXED')
  const totalPages = indexed.reduce((s, d) => s + (Number(d.pages) || 0), 0)
  const totalChunks = indexed.reduce((s, d) => s + (Number(d.chunks) || 0), 0)
  const totalSections = indexed.reduce((s, d) => s + (Number(d.sections) || 0), 0)

  const exportSummary = () => {
    const report = [
      'PRAGYA — Live Evidence Library Summary',
      '',
      `Indexed Documents: ${indexed.length}`,
      `Indexed Pages: ${totalPages}`,
      `Evidence Chunks: ${totalChunks}`,
      `Detected Sections: ${totalSections}`,
      '',
      ...indexed.map(d => `- ${d.title}: ${d.pages ?? 0} pages, ${d.chunks ?? 0} chunks`),
    ].join('\n')
    downloadTextFile('pragya-insights-summary.txt', report)
  }

  return (
    <>
      <GovernmentPageHeader
        title={t('insights.title')}
        description={t('insights.description')}
        headerKey="insights"
        breadcrumbs={[{ label: t('nav.workspace'), to: '/workspace' }, { label: t('insights.title') }]}
        actions={
          <button type="button" className="btn btn-primary btn-sm" onClick={exportSummary} disabled={indexed.length === 0}>
            <Download size={14} /> {t('insights.exportBtn')}
          </button>
        }
      />

      <div className="workspace-content">
        {error && <div style={{ marginBottom: 16 }}><ErrorState message={error} /></div>}

        <section className="stats-row" aria-label={t('insights.title')}>
          <div className="stat-card">
            <span className="stat-icon navy"><FileText size={20} /></span>
            <div><strong>{loading ? '…' : indexed.length}</strong><span>{t('dashboard.indexedDocs')}</span></div>
          </div>
          <div className="stat-card">
            <span className="stat-icon saffron"><BookOpen size={20} /></span>
            <div><strong>{loading ? '…' : totalPages}</strong><span>{t('insights.totalPages')}</span></div>
          </div>
          <div className="stat-card">
            <span className="stat-icon green"><Database size={20} /></span>
            <div><strong>{loading ? '…' : totalChunks}</strong><span>{t('insights.evidenceChunks')}</span></div>
          </div>
          <div className="stat-card">
            <span className="stat-icon sand"><ShieldCheck size={20} /></span>
            <div><strong>{loading ? '…' : totalSections}</strong><span>{t('insights.detectedSections')}</span></div>
          </div>
        </section>

        <div className="dashboard-grid">
          <section className="surface-card">
            <div className="surface-card-header">
              <h2>{t('insights.chunkShareTitle')}</h2>
            </div>
            {loading ? (
              <LoadingState message={t('insights.loading')} />
            ) : indexed.length === 0 ? (
              <EmptyState title={t('insights.noDataTitle')} message={t('insights.noDataMsg')} />
            ) : (
              <div style={{ display: 'grid', gap: 14 }}>
                {indexed.map(doc => {
                  const pct = totalChunks > 0 ? Math.round(((Number(doc.chunks) || 0) / totalChunks) * 100) : 0
                  return (
                    <div key={doc.id || doc.title}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.86rem', marginBottom: 4 }}>
                        <strong style={{ color: 'var(--navy-deep)' }}>{doc.title}</strong>
                        <span style={{ color: 'var(--text-muted)' }}>{doc.chunks ?? 0} ({pct}%)</span>
                      </div>
                      <div style={{ height: 8, background: 'var(--sandstone-soft)', borderRadius: 999, overflow: 'hidden' }}>
                        <div style={{ width: `${pct}%`, height: '100%', background: 'var(--navy-primary)' }} />
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </section>

          <section className="surface-card">
            <div className="surface-card-header">
              <h2>{t('insights.telemetryTitle')}</h2>
            </div>
            <EmptyState title={t('insights.telemetryEmptyTitle')} message={t('insights.telemetryEmptyMsg')} />
          </section>
        </div>
      </div>
    </>
  )
}

export function PolicyWorkspace() {
  const { t } = useI18n()
  const [docs, setDocs] = useState([])
  const [note, setNote] = useState(() => localStorage.getItem('pragya-policy-note') || '')
  const [savedNotice, setSavedNotice] = useState('')

  useEffect(() => {
    let active = true
    getDocuments()
      .then(data => { if (active) setDocs((data.documents || []).filter(d => d.status === 'INDEXED')) })
      .catch(() => {})
    return () => { active = false }
  }, [])

  const saveNote = () => {
    localStorage.setItem('pragya-policy-note', note)
    setSavedNotice(t('policy.notesSaved'))
    setTimeout(() => setSavedNotice(''), 2500)
  }

  return (
    <>
      <GovernmentPageHeader
        title={t('policy.title')}
        description={t('policy.description')}
        headerKey="policy"
        breadcrumbs={[{ label: t('nav.workspace'), to: '/workspace' }, { label: t('policy.title') }]}
      />

      <div className="workspace-content">
        <div className="dashboard-grid">
          <section className="surface-card">
            <div className="surface-card-header">
              <h2>{t('policy.sourceMaterial')}</h2>
              <Link to="/workspace/evidence" style={{ fontSize: '0.84rem', fontWeight: 600 }}>{t('policy.manage')} →</Link>
            </div>
            {docs.length === 0 ? (
              <EmptyState message={t('policy.noDocs')} />
            ) : (
              <div style={{ display: 'grid', gap: 10 }}>
                {docs.slice(0, 6).map(d => (
                  <div key={d.id || d.title} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '10px 12px', borderRadius: 'var(--radius-sm)', background: 'var(--warm-white)', border: '1px solid var(--border-subtle)' }}>
                    <div style={{ display: 'flex', gap: 10, alignItems: 'center', minWidth: 0 }}>
                      <FileText size={16} color="var(--navy-primary)" style={{ flexShrink: 0 }} />
                      <div style={{ minWidth: 0 }}>
                        <strong style={{ display: 'block', fontSize: '0.9rem', color: 'var(--navy-deep)' }}>{d.title}</strong>
                        <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                          {d.pages ?? 0} {t('dashboard.colPages')} · {d.chunks ?? 0} {t('dashboard.colChunks')}
                        </span>
                      </div>
                    </div>
                    <StatusBadge status={d.status} />
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="surface-card">
            <div className="surface-card-header">
              <h2>{t('policy.notesTitle')}</h2>
            </div>
            <label className="field-label" htmlFor="policy-notes">{t('policy.notesLabel')}</label>
            <textarea
              id="policy-notes"
              className="textarea"
              rows={7}
              value={note}
              onChange={e => setNote(e.target.value)}
              placeholder={t('policy.notesPlaceholder')}
            />
            <div style={{ display: 'flex', gap: 10, alignItems: 'center', justifyContent: 'space-between', marginTop: 12, flexWrap: 'wrap' }}>
              <button type="button" className="btn btn-primary btn-sm" onClick={saveNote}>{t('policy.saveNotes')}</button>
              <div style={{ display: 'flex', gap: 8 }}>
                <Link to="/workspace/ask" className="btn btn-secondary btn-sm">{t('nav.askPragya')} <ArrowRight size={13} /></Link>
                <Link to="/workspace/claims" className="btn btn-secondary btn-sm">{t('nav.claimValidation')}</Link>
              </div>
            </div>
            {savedNotice && (
              <div className="state-box" style={{ marginTop: 12 }}>
                <Info size={15} />
                <span>{savedNotice}</span>
              </div>
            )}
          </section>
        </div>
      </div>
    </>
  )
}

export function SettingsPage() {
  const { user } = useAuth()
  const { t } = useI18n()
  const isAdmin = user?.role === 'admin'
  const [runtime, setRuntime] = useState(null)
  const [message, setMessage] = useState('')
  const [reindexing, setReindexing] = useState(false)

  const checkHealth = async () => {
    try {
      const data = await health()
      setRuntime(data.runtime)
      setMessage(t('settings.statusUpdated'))
    } catch (err) {
      setRuntime(null)
      setMessage(err?.message || t('settings.healthFailed'))
    }
  }

  const runReindex = async () => {
    setReindexing(true)
    setMessage(t('settings.syncing'))
    try {
      const data = await triggerReindex()
      const res = data?.result || {}
      setMessage(`Index sync (${res.status || 'OK'}): +${res.added_vectors ?? 0} vectors (${res.total_vectors ?? 0} total).`)
      await checkHealth()
    } catch (err) {
      setMessage(err?.message || t('settings.healthFailed'))
    } finally {
      setReindexing(false)
    }
  }

  useEffect(() => { checkHealth() }, [])

  return (
    <>
      <GovernmentPageHeader
        title={t('settings.title')}
        description={t('settings.description')}
        headerKey="settings"
        breadcrumbs={[{ label: t('nav.workspace'), to: '/workspace' }, { label: t('settings.title') }]}
        actions={
          <button type="button" className="btn btn-secondary btn-sm" onClick={checkHealth}>
            <RefreshCw size={14} /> {t('settings.refreshHealth')}
          </button>
        }
      />

      <div className="workspace-content" style={{ maxWidth: 920 }}>
        <div className="surface-card" style={{ display: 'grid', gap: 14 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingBottom: 12, borderBottom: '1px solid var(--border-subtle)', gap: 12, flexWrap: 'wrap' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}><Database size={18} color="var(--navy-primary)" /> <strong>{t('settings.backendConn')}</strong></span>
            <StatusBadge status={runtime ? 'AVAILABLE' : 'UNAVAILABLE'} />
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingBottom: 12, borderBottom: '1px solid var(--border-subtle)', gap: 12, flexWrap: 'wrap' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}><Sparkles size={18} color="var(--navy-primary)" /> <strong>{t('settings.ollamaRuntime')} ({runtime?.qwen_model || '—'})</strong></span>
            <StatusBadge status={runtime?.ollama || 'UNAVAILABLE'} />
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingBottom: 12, borderBottom: '1px solid var(--border-subtle)', gap: 12, flexWrap: 'wrap' }}>
            <div>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}>
                <ShieldCheck size={18} color="var(--navy-primary)" />
                <strong>{t('settings.faissIndex')} ({runtime?.indexed_vectors ?? 0} vectors · {runtime?.indexed_documents ?? 0} docs)</strong>
              </span>
              {runtime?.evidence_index_detail && (
                <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginTop: 3, paddingLeft: 28 }}>
                  {runtime.evidence_index_detail}
                </div>
              )}
            </div>
            <StatusBadge
              status={runtime?.evidence_index || 'UNAVAILABLE'}
              label={(runtime?.evidence_index_status || runtime?.evidence_index || 'UNAVAILABLE').replace(/_/g, ' ')}
            />
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}><Globe2 size={18} color="var(--navy-primary)" /> <strong>{t('settings.embeddingModel')}</strong></span>
            <strong style={{ color: 'var(--navy-deep)' }}>{runtime?.embedding_model || '—'}</strong>
          </div>

          {isAdmin && (
            <div style={{ paddingTop: 14, borderTop: '1px solid var(--border-subtle)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              <div>
                <strong style={{ display: 'block', color: 'var(--navy-deep)' }}>{t('settings.syncTitle')}</strong>
                <span style={{ fontSize: '0.84rem', color: 'var(--text-muted)' }}>{t('settings.syncDesc')}</span>
              </div>
              <button type="button" className="btn btn-primary btn-sm" onClick={runReindex} disabled={reindexing}>
                <RefreshCw size={14} /> {reindexing ? t('settings.syncing') : t('settings.syncBtn')}
              </button>
            </div>
          )}
        </div>

        {message && (
          <div className="state-box" style={{ marginTop: 16 }}>
            <Info size={16} />
            <span>{message}</span>
          </div>
        )}
      </div>
    </>
  )
}

export function ProfilePage() {
  const { user, logout } = useAuth()
  const { lang, setLang, t } = useI18n()
  const nav = useNavigate()

  const handleLogout = async () => {
    await logout()
    nav('/login')
  }

  return (
    <>
      <GovernmentPageHeader
        title={t('profile.title')}
        description={t('profile.description')}
        headerKey="profile"
        breadcrumbs={[{ label: t('nav.workspace'), to: '/workspace' }, { label: t('nav.profile') }]}
      />

      <div className="workspace-content" style={{ maxWidth: 920 }}>
        <div className="dashboard-grid">
          <section className="surface-card">
            <div className="surface-card-header">
              <h2>{t('profile.accountDetails')}</h2>
              <StatusBadge status="ACTIVE" label={user?.role === 'admin' ? t('profile.roleAdmin') : t('profile.roleUser')} tone="success" />
            </div>
            <div style={{ display: 'grid', gap: 12, fontSize: '0.92rem' }}>
              <div>
                <span className="eyebrow" style={{ display: 'block' }}>{t('profile.name')}</span>
                <strong>{user?.name || '—'}</strong>
              </div>
              <div>
                <span className="eyebrow" style={{ display: 'block' }}>{t('profile.email')}</span>
                <strong>{user?.email || '—'}</strong>
              </div>
              <div>
                <span className="eyebrow" style={{ display: 'block' }}>{t('profile.auth')}</span>
                <span>{t('profile.authDesc')}</span>
              </div>
            </div>
          </section>

          <section className="surface-card">
            <div className="surface-card-header">
              <h2>{t('profile.preferences')}</h2>
            </div>
            <label className="field-label" htmlFor="profile-lang">{t('profile.preferredLang')}</label>
            <select id="profile-lang" className="select" value={lang} onChange={e => setLang(e.target.value)}>
              {SUPPORTED_LANGUAGES.map(([code, label]) => (
                <option key={code} value={code}>{label}</option>
              ))}
            </select>

            <div style={{ marginTop: 20, paddingTop: 16, borderTop: '1px solid var(--border-subtle)' }}>
              <button type="button" className="btn btn-secondary btn-sm" onClick={handleLogout}>
                <LogOut size={14} /> {t('profile.signOut')}
              </button>
            </div>
          </section>
        </div>
      </div>
    </>
  )
}

export function WorkspaceNotFound() {
  const { t } = useI18n()
  return (
    <>
      <GovernmentPageHeader
        title="404"
        description={t('dashboard.noDocsTitle')}
        headerKey="dashboard"
        breadcrumbs={[{ label: t('nav.workspace'), to: '/workspace' }, { label: '404' }]}
      />
      <div className="workspace-content">
        <EmptyState
          title="404"
          message={t('dashboard.title')}
          action={<Link to="/workspace" className="btn btn-primary btn-sm">{t('nav.dashboard')}</Link>}
        />
      </div>
    </>
  )
}

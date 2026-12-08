import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowRight,
  BookOpen,
  ClipboardCheck,
  Database,
  FileText,
  Globe2,
  MessageSquare,
  Settings,
  UploadCloud,
} from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import { useI18n } from '../context/I18nContext'
import { getDocuments, health } from '../services/api'
import GovernmentPageHeader from '../components/common/GovernmentPageHeader'
import StatusBadge from '../components/common/StatusBadge'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StateBlocks'

export default function Dashboard() {
  const { user } = useAuth()
  const { t } = useI18n()
  const isAdmin = user?.role === 'admin'
  const [docs, setDocs] = useState([])
  const [runtime, setRuntime] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    Promise.allSettled([getDocuments(), health()])
      .then(([docRes, healthRes]) => {
        if (!active) return
        if (docRes.status === 'fulfilled') {
          setDocs(docRes.value?.documents || [])
        } else {
          setError(docRes.reason?.message || t('settings.healthFailed'))
        }
        if (healthRes.status === 'fulfilled') {
          setRuntime(healthRes.value?.runtime || null)
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [t])

  const indexedDocs = docs.filter(d => d.status === 'INDEXED')
  const totalPages = indexedDocs.reduce((sum, d) => sum + (Number(d.pages) || 0), 0)
  const totalVectors = runtime?.indexed_vectors ?? indexedDocs.reduce((sum, d) => sum + (Number(d.chunks) || 0), 0)
  const faissStatus = runtime?.evidence_index_status || runtime?.evidence_index || 'UNAVAILABLE'

  return (
    <>
      <GovernmentPageHeader
        title={t('dashboard.title')}
        description={t('dashboard.description', { name: user?.name || 'Analyst' })}
        headerKey="dashboard"
        breadcrumbs={[{ label: t('nav.workspace'), to: '/workspace' }, { label: t('dashboard.title') }]}
        actions={
          <Link to="/workspace/ask" className="btn btn-primary btn-sm">
            {t('nav.askPragya')} <ArrowRight size={14} />
          </Link>
        }
      />

      <div className="workspace-content">
        {error && <div style={{ marginBottom: 18 }}><ErrorState message={error} /></div>}

        {/* Sandstone Welcome & Index Readiness Strip */}
        <section className="welcome-strip jaali-subtle" aria-label="Welcome summary">
          <div>
            <h2>{t('dashboard.description', { name: user?.name || 'Analyst' })}</h2>
            <p>{runtime?.evidence_index_detail || t('dashboard.loadingDocs')}</p>
          </div>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <StatusBadge status={runtime?.evidence_index || 'UNAVAILABLE'} label={faissStatus.replace(/_/g, ' ')} />
            <Link to="/workspace/claims" className="btn btn-secondary btn-sm">
              {t('nav.claimValidation')}
            </Link>
          </div>
        </section>

        {/* Architectural KPI Ribbon */}
        <section className="stats-row" aria-label="Live statistics">
          <div className="kpi-tile accent-saffron">
            <span className="stat-icon saffron"><FileText size={20} /></span>
            <div style={{ minWidth: 0 }}>
              <strong>{loading ? '…' : indexedDocs.length}</strong>
              <span>{t('dashboard.indexedDocs')}</span>
              <small>{t('dashboard.totalTracked', { count: docs.length })}</small>
            </div>
          </div>

          <div className="kpi-tile accent-navy">
            <span className="stat-icon navy"><BookOpen size={20} /></span>
            <div style={{ minWidth: 0 }}>
              <strong>{loading ? '…' : totalPages}</strong>
              <span>{t('dashboard.indexedPages')}</span>
              <small>{t('dashboard.extractedVia')}</small>
            </div>
          </div>

          <div className="kpi-tile accent-green">
            <span className="stat-icon green"><Database size={20} /></span>
            <div style={{ minWidth: 0 }}>
              <strong>{loading ? '…' : (totalVectors ?? 0)}</strong>
              <span>{t('dashboard.faissVectors')}</span>
              <small>{runtime?.index_dimension ? `${runtime.index_dimension}d · Gen ${runtime.index_generation ?? 0}` : faissStatus}</small>
            </div>
          </div>

          <div className="kpi-tile accent-blue">
            <span className="stat-icon sand"><Globe2 size={20} /></span>
            <div style={{ minWidth: 0 }}>
              <strong>4</strong>
              <span>{t('dashboard.languages')}</span>
              <small>EN · हिन्दी · தமிழ் · తెలుగు</small>
            </div>
          </div>
        </section>

        {/* Asymmetric Information Grid */}
        <div className="dashboard-grid">
          <section className="surface-card" aria-labelledby="dash-docs-heading">
            <div className="surface-card-header">
              <h2 id="dash-docs-heading">{t('dashboard.uploadedDocs')}</h2>
              <Link to="/workspace/evidence" style={{ fontSize: '0.85rem', fontWeight: 600 }}>
                {t('dashboard.viewAll')} →
              </Link>
            </div>

            {loading ? (
              <LoadingState message={t('dashboard.loadingDocs')} />
            ) : docs.length === 0 ? (
              <EmptyState
                title={t('dashboard.noDocsTitle')}
                message={isAdmin ? t('dashboard.noDocsAdmin') : t('dashboard.noDocsUser')}
                action={
                  <Link to="/workspace/evidence" className="btn btn-secondary btn-sm">
                    {t('dashboard.openLibrary')}
                  </Link>
                }
              />
            ) : (
              <div className="data-table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>{t('dashboard.colDocument')}</th>
                      <th>{t('dashboard.colPages')}</th>
                      <th>{t('dashboard.colChunks')}</th>
                      <th>{t('dashboard.colStatus')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {docs.slice(0, 6).map(doc => (
                      <tr key={doc.id || doc.title}>
                        <td style={{ fontWeight: 600, color: 'var(--navy-deep)' }}>{doc.title}</td>
                        <td>{doc.pages ?? '—'}</td>
                        <td>{doc.chunks ?? '—'}</td>
                        <td><StatusBadge status={doc.status} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <div style={{ display: 'grid', gap: 20, minWidth: 0, alignContent: 'start' }}>
            <section className="tools-panel" aria-labelledby="quick-actions-heading">
              <h2 id="quick-actions-heading">{t('dashboard.quickActions')}</h2>
              <div className="quick-actions-grid">
                <Link to="/workspace/ask" className="quick-action-tile">
                  <MessageSquare size={17} color="var(--navy-primary)" />
                  <span>{t('nav.askPragya')}</span>
                </Link>
                <Link to="/workspace/claims" className="quick-action-tile">
                  <ClipboardCheck size={17} color="#9A6612" />
                  <span>{t('nav.claimValidation')}</span>
                </Link>
                <Link to="/workspace/evidence" className="quick-action-tile">
                  <UploadCloud size={17} color="var(--forest-green)" />
                  <span>{isAdmin ? t('dashboard.uploadDoc') : t('dashboard.viewDocs')}</span>
                </Link>
                <Link to="/workspace/settings" className="quick-action-tile">
                  <Settings size={17} color="var(--ashoka-blue)" />
                  <span>{t('nav.systemStatus')}</span>
                </Link>
              </div>
            </section>

            <section className="monitor-card" aria-labelledby="runtime-heading">
              <div className="monitor-card-head">
                <h2 id="runtime-heading">{t('dashboard.runtimeHealth')}</h2>
                <Link to="/workspace/settings">{t('dashboard.details')} →</Link>
              </div>
              <div className="monitor-card-body">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                  <span>{t('settings.backendConn')}</span>
                  <StatusBadge status={runtime ? 'AVAILABLE' : 'UNAVAILABLE'} />
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                  <span>{t('dashboard.ollamaService')}</span>
                  <StatusBadge status={runtime?.ollama || 'UNAVAILABLE'} />
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                  <span>{t('dashboard.evidenceIndex')}</span>
                  <StatusBadge status={runtime?.evidence_index || 'UNAVAILABLE'} label={faissStatus.replace(/_/g, ' ')} />
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                  <span>{t('dashboard.activeModel')}</span>
                  <strong style={{ color: 'var(--navy-deep)' }}>{runtime?.qwen_model || '—'}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                  <span>{t('settings.embeddingModel')}</span>
                  <strong style={{ color: 'var(--navy-deep)' }}>{runtime?.embedding_model || '—'}</strong>
                </div>
              </div>
            </section>
          </div>
        </div>
      </div>
    </>
  )
}

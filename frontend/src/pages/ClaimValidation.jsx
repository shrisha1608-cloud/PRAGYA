import React, { useState } from 'react'
import { ArrowRight, ChevronDown, ExternalLink, FileText, Info } from 'lucide-react'
import { SUPPORTED_LANGUAGES, useI18n } from '../context/I18nContext'
import { validateClaim } from '../services/api'
import GovernmentPageHeader from '../components/common/GovernmentPageHeader'
import SourceInspectorModal from '../components/common/SourceInspectorModal'
import StatusBadge from '../components/common/StatusBadge'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StateBlocks'

export default function ClaimValidation() {
  const { lang, setLang, t } = useI18n()
  const [claim, setClaim] = useState('')
  const [submittedClaim, setSubmittedClaim] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const [expandedIdx, setExpandedIdx] = useState(null)
  const [inspectedSource, setInspectedSource] = useState(null)

  const handleValidate = async e => {
    e.preventDefault()
    const text = claim.trim()
    if (!text || loading) return
    setSubmittedClaim(text)
    setLoading(true)
    setError('')
    setExpandedIdx(null)
    try {
      const data = await validateClaim(text)
      setResult(data)
    } catch (err) {
      setResult(null)
      setError(err?.message || t('claims.errorFallback'))
    } finally {
      setLoading(false)
    }
  }

  const noEvidence =
    result &&
    (['NO_INDEX', 'NO_DOCUMENTS', 'NO_RELEVANT_EVIDENCE'].includes(result.retrieval_status) ||
      (result.sources || []).length === 0)

  return (
    <>
      <GovernmentPageHeader
        title={t('claims.title')}
        description={t('claims.description')}
        headerKey="claims"
        breadcrumbs={[{ label: t('nav.workspace'), to: '/workspace' }, { label: t('claims.title') }]}
      />

      <div className="workspace-content">
        <div className="split-workspace">
          <form className="surface-card" onSubmit={handleValidate}>
            <div className="surface-card-header">
              <h2>{t('claims.cardTitle')}</h2>
            </div>

            <label className="field-label" htmlFor="claim-textarea">{t('claims.label')}</label>
            <textarea
              id="claim-textarea"
              className="textarea"
              rows={5}
              value={claim}
              onChange={e => setClaim(e.target.value)}
              placeholder={t('claims.placeholder')}
              required
            />

            <div style={{ display: 'flex', gap: 10, alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', marginTop: 14 }}>
              <select
                className="select"
                style={{ width: 'auto', minWidth: 140 }}
                value={lang}
                onChange={e => setLang(e.target.value)}
                aria-label={t('a11y.selectLanguage')}
              >
                {SUPPORTED_LANGUAGES.map(([code, label]) => (
                  <option key={code} value={code}>{label}</option>
                ))}
              </select>

              <button type="submit" className="btn btn-primary" disabled={loading || !claim.trim()}>
                {loading ? t('claims.validating') : t('claims.submit')} <ArrowRight size={15} />
              </button>
            </div>

            <p style={{ marginTop: 14, marginBottom: 0, fontSize: '0.82rem', color: 'var(--text-muted)', display: 'flex', gap: 6, alignItems: 'flex-start' }}>
              <Info size={14} style={{ flexShrink: 0, marginTop: 2 }} />
              <span>{t('claims.guidance')}</span>
            </p>
          </form>

          <section className="surface-card" aria-labelledby="validation-result-heading">
            <div className="surface-card-header">
              <h2 id="validation-result-heading">{t('claims.resultTitle')}</h2>
              {result && !loading && <StatusBadge status={result.status} />}
            </div>

            {loading && <LoadingState message={t('claims.loading')} />}
            {!loading && error && <ErrorState message={error} />}
            {!loading && !error && !result && (
              <EmptyState title={t('claims.emptyTitle')} message={t('claims.emptyMsg')} />
            )}

            {!loading && !error && result && (
              <div>
                <p style={{ marginTop: 0, fontWeight: 600, color: 'var(--navy-deep)', fontSize: '1rem' }}>
                  “{submittedClaim}”
                </p>

                <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginBottom: 12, flexWrap: 'wrap' }}>
                  <StatusBadge status={result.status} />
                  {result.strength && (
                    <span style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                      {t('claims.strength')}: <strong>{result.strength}</strong>
                    </span>
                  )}
                </div>

                <p style={{ fontSize: '0.92rem', color: 'var(--text-body)' }}>{result.reason}</p>

                {noEvidence ? (
                  <EmptyState
                    message={
                      result.retrieval_status === 'NO_INDEX' || result.retrieval_status === 'NO_DOCUMENTS'
                        ? t('claims.noIndexMsg')
                        : t('claims.noRelevantMsg')
                    }
                  />
                ) : (
                  <div className="verified-section">
                    <h3 style={{ margin: '0 0 10px', fontSize: '0.92rem', color: 'var(--navy-deep)' }}>
                      {t('claims.retrievedEvidence', { count: result.sources.length })}
                    </h3>
                    {result.sources.map((src, idx) => (
                      <div className="evidence-quote-box" key={idx}>
                        <blockquote>“{src.finding}”</blockquote>
                        <div className="evidence-quote-meta" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                            <FileText size={13} /> {src.source} · {t('dashboard.colPages')} {src.page ?? '—'}
                          </span>
                          <div style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
                            {src.source && src.page && (
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                onClick={() => setInspectedSource({ source: src.source, page: src.page, quote: src.finding || '' })}
                              >
                                <ExternalLink size={12} /> Inspect Page
                              </button>
                            )}
                            {src.text && src.text !== src.finding && (
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                onClick={() => setExpandedIdx(v => (v === idx ? null : idx))}
                                aria-expanded={expandedIdx === idx}
                              >
                                {expandedIdx === idx ? t('claims.hidePassage') : t('claims.fullPassage')}
                                <ChevronDown size={13} style={{ transform: expandedIdx === idx ? 'rotate(180deg)' : 'none' }} />
                              </button>
                            )}
                          </div>
                        </div>
                        {expandedIdx === idx && src.text && (
                          <p style={{ marginTop: 8, marginBottom: 0, fontSize: '0.84rem', color: 'var(--text-muted)' }}>
                            {src.text}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </section>
        </div>
      </div>
      {inspectedSource && (
        <SourceInspectorModal
          source={inspectedSource.source}
          page={inspectedSource.page}
          highlightQuote={inspectedSource.quote}
          onClose={() => setInspectedSource(null)}
        />
      )}
    </>
  )
}

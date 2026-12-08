import React, { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { ArrowRight, BookOpen, ExternalLink, Info, Layers, ShieldCheck, Target } from 'lucide-react'
import { SUPPORTED_LANGUAGES, useI18n } from '../context/I18nContext'
import { askPragya } from '../services/api'
import GovernmentPageHeader from '../components/common/GovernmentPageHeader'
import SourceInspectorModal from '../components/common/SourceInspectorModal'
import StatusBadge from '../components/common/StatusBadge'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StateBlocks'

const SAMPLE_QUESTIONS = [
  'What are the key findings on school education access in the indexed reports?',
  'What transportation barriers affect regular school attendance?',
  'What teacher training or infrastructure gaps are documented?',
]

export default function AskPragya() {
  const { lang, setLang, t } = useI18n()
  const location = useLocation()
  const [question, setQuestion] = useState('')
  const [askedQuestion, setAskedQuestion] = useState('')
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [inspectedSource, setInspectedSource] = useState(null)

  const submit = async q => {
    const final = (q ?? question).trim()
    if (!final || loading) return
    setQuestion(final)
    setAskedQuestion(final)
    setLoading(true)
    setError('')
    try {
      const data = await askPragya(final, lang)
      setResult(data.result || data)
    } catch (err) {
      setResult(null)
      setError(err?.message || t('ask.errorFallback'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    const q = new URLSearchParams(location.search).get('q')
    if (q && !askedQuestion) submit(q)
  }, [location.search])

  return (
    <>
      <GovernmentPageHeader
        title={t('ask.title')}
        description={t('ask.description')}
        headerKey="ask"
        breadcrumbs={[{ label: t('nav.workspace'), to: '/workspace' }, { label: t('ask.title') }]}
      />

      <div className="workspace-content" style={{ maxWidth: 1080 }}>
        <section className="surface-card" aria-label={t('ask.label')} style={{ marginBottom: 22 }}>
          <form onSubmit={e => { e.preventDefault(); submit() }}>
            <label className="field-label" htmlFor="ask-question-input">{t('ask.label')}</label>
            <div className="ask-bar">
              <input
                id="ask-question-input"
                className="input"
                value={question}
                onChange={e => setQuestion(e.target.value)}
                placeholder={t('ask.placeholder')}
              />
              <select
                className="select"
                style={{ width: 'auto', minWidth: 130 }}
                value={lang}
                onChange={e => setLang(e.target.value)}
                aria-label={t('a11y.selectLanguage')}
              >
                {SUPPORTED_LANGUAGES.map(([code, label]) => (
                  <option key={code} value={code}>{label}</option>
                ))}
              </select>
              <button type="submit" className="btn btn-primary" disabled={loading || !question.trim()}>
                {loading ? t('ask.analyzing') : t('ask.submit')} <ArrowRight size={15} />
              </button>
            </div>
          </form>

          <div style={{ marginTop: 14 }}>
            <span style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--text-muted)' }}>{t('ask.tryAsking')}</span>
            <div className="chip-row">
              {SAMPLE_QUESTIONS.map(item => (
                <button key={item} type="button" className="chip-btn" onClick={() => submit(item)}>
                  {item}
                </button>
              ))}
            </div>
          </div>
        </section>

        {loading && <LoadingState message={t('ask.loading')} />}
        {!loading && error && <ErrorState message={error} />}
        {!loading && !error && !result && (
          <EmptyState title={t('ask.emptyTitle')} message={t('ask.emptyMsg')} />
        )}

        {!loading && !error && result && result.abstained && (
          <section className="surface-card" aria-label={t('ask.abstainedTitle')}>
            <div className="surface-card-header">
              <h2>{t('ask.abstainedTitle')}</h2>
              <StatusBadge status="UNSUPPORTED" label={t('ask.abstainedBadge')} tone="warning" />
            </div>
            <div className="state-box warning">
              <Info size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>{t('ask.retrievalStatus')}: {result.retrieval_status}</strong>
                <p style={{ margin: '6px 0 0' }}>{result.connection || result.potential_issue}</p>
              </div>
            </div>
            {result.what_to_investigate_next && (
              <p style={{ marginTop: 14, marginBottom: 0, fontSize: '0.9rem', color: 'var(--text-muted)' }}>
                <strong>{t('ask.nextStep')}:</strong> {result.what_to_investigate_next}
              </p>
            )}
          </section>
        )}

        {!loading && !error && result && !result.abstained && (
          <div style={{ display: 'grid', gap: 20 }}>
            <section className="surface-card" aria-labelledby="answer-heading">
              <div className="surface-card-header">
                <div>
                  <span className="eyebrow" style={{ display: 'block', marginBottom: 2 }}>{t('ask.generatedAnalysis')}</span>
                  <h2 id="answer-heading">{askedQuestion}</h2>
                </div>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                  <StatusBadge status={result.overall_status} />
                  {result.confidence && <StatusBadge status={result.confidence} label={t('ask.confidence', { level: result.confidence })} tone="neutral" />}
                  {result.response_language && result.response_language !== 'en' && (
                    <StatusBadge status="LANG" label={`Lang: ${String(result.response_language).toUpperCase()}${result.is_code_mixed ? ' (Mixed)' : ''}`} tone="neutral" />
                  )}
                </div>
              </div>

              {result.potential_issue && <p style={{ marginTop: 0, fontWeight: 600, color: 'var(--navy-deep)' }}>{result.potential_issue}</p>}
              {result.connection && <p style={{ color: 'var(--text-body)' }}>{result.connection}</p>}

              <div className="two-col-panel" style={{ gap: 16, marginTop: 16 }}>
                <div style={{ padding: 14, borderRadius: 'var(--radius-sm)', background: 'var(--warm-white)', border: '1px solid var(--border-subtle)' }}>
                  <span className="eyebrow">{t('ask.historicalSignal')}</span>
                  <p style={{ margin: '4px 0 0', fontSize: '0.88rem' }}>{result.historical_signal || 'NONE'}</p>
                </div>
                <div style={{ padding: 14, borderRadius: 'var(--radius-sm)', background: 'var(--warm-white)', border: '1px solid var(--border-subtle)' }}>
                  <span className="eyebrow">{t('ask.policyGap')}</span>
                  <p style={{ margin: '4px 0 0', fontSize: '0.88rem' }}>{result.potential_policy_gap || 'NONE'}</p>
                </div>
              </div>

              {result.cross_document_analysis?.multi_document && (
                <div style={{ marginTop: 14, padding: 12, borderRadius: 'var(--radius-sm)', background: 'var(--sandstone-soft)', border: '1px solid var(--border-subtle)', fontSize: '0.86rem' }}>
                  <strong style={{ display: 'inline-flex', alignItems: 'center', gap: 6, color: 'var(--navy-deep)' }}>
                    <Layers size={15} /> Cross-Document Synthesis ({result.cross_document_analysis.document_count} documents)
                  </strong>
                  <div style={{ marginTop: 4, color: 'var(--text-body)' }}>
                    Sources compared: {(result.cross_document_analysis.documents_compared || []).join(' · ')}
                  </div>
                  {result.cross_document_analysis.has_conflicts && (
                    <div style={{ marginTop: 6, color: '#991b1b', fontWeight: 600 }}>
                      Conflicting claims detected across retrieved evidence — review claim statuses below.
                    </div>
                  )}
                </div>
              )}

              {result.what_to_investigate_next && (
                <div style={{ marginTop: 16, display: 'flex', gap: 10, alignItems: 'flex-start', padding: 14, background: 'var(--ashoka-soft)', borderRadius: 'var(--radius-sm)' }}>
                  <Target size={17} color="var(--navy-primary)" style={{ marginTop: 2, flexShrink: 0 }} />
                  <div style={{ fontSize: '0.88rem' }}>
                    <strong style={{ color: 'var(--navy-deep)' }}>{t('ask.recommendedInvestigation')}:</strong> {result.what_to_investigate_next}
                  </div>
                </div>
              )}
            </section>

            {Array.isArray(result.claims) && result.claims.length > 0 && (
              <section className="surface-card" aria-labelledby="claims-heading">
                <div className="surface-card-header">
                  <h2 id="claims-heading" style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                    <ShieldCheck size={18} color="var(--forest-green)" /> {t('ask.verifiedClaims')}
                  </h2>
                  <span style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>{t('ask.claimsChecked', { count: result.claims.length })}</span>
                </div>
                {result.claims.map((claim, idx) => (
                  <div className="claim-card" key={idx}>
                    <div className="claim-card-head">
                      <strong style={{ color: 'var(--navy-deep)', fontSize: '0.93rem' }}>{claim.claim}</strong>
                      <StatusBadge status={claim.status} />
                    </div>
                    {claim.reason && <p style={{ margin: '6px 0 0', fontSize: '0.85rem', color: 'var(--text-body)' }}>{claim.reason}</p>}
                    {claim.sources?.length > 0 && (
                      <div style={{ marginTop: 6, fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                        {t('ask.verifiedSources')}: {claim.sources.join(', ')}
                      </div>
                    )}
                  </div>
                ))}
              </section>
            )}

            <section className="surface-card" aria-labelledby="evidence-heading">
              <div className="surface-card-header">
                <h2 id="evidence-heading" style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                  <BookOpen size={18} color="var(--navy-primary)" /> {t('ask.verifiedEvidence')}
                </h2>
                <span style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                  {t('ask.verifiedPassages', { count: result.evidence?.length || 0 })}
                </span>
              </div>
              {(result.evidence || []).map((ev, idx) => (
                <div className="evidence-quote-box" key={idx}>
                  <blockquote>“{ev.quote || ev.finding || ev.text}”</blockquote>
                  <div className="evidence-quote-meta" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                    <span>
                      {t('ask.sourceMeta', { source: ev.source, page: ev.page ?? '—', chunk: ev.chunk_id ?? '—' })}
                      {ev.section ? ` · ${ev.section}` : ''}
                    </span>
                    {ev.source && ev.page && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => setInspectedSource({ source: ev.source, page: ev.page, quote: ev.quote || ev.finding || '' })}
                      >
                        <ExternalLink size={12} /> Inspect Source Page
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </section>
          </div>
        )}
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

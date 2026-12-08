import React, { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { AlertTriangle, ArrowRight, BookOpen, ExternalLink, Info, Layers, ShieldCheck, Target } from 'lucide-react'
import { SUPPORTED_LANGUAGES, useI18n } from '../context/I18nContext'
import { askPragya, translateClaims } from '../services/api'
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
  const [loadingPhase, setLoadingPhase] = useState('')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [inspectedSource, setInspectedSource] = useState(null)
  const [translating, setTranslating] = useState(false)
  const [translatedClaims, setTranslatedClaims] = useState(null)

  const submit = async q => {
    const final = (q ?? question).trim()
    if (!final || loading) return
    setQuestion(final)
    setAskedQuestion(final)
    setLoading(true)
    setLoadingPhase('Retrieving relevant passages…')
    setError('')
    setTranslatedClaims(null)
    setTranslating(false)
    const phaseTimer = window.setTimeout(() => {
      setLoadingPhase('Generating & verifying claims…')
    }, 1500)
    try {
      const data = await askPragya(final, lang)
      const res = data.result || data
      setResult(res)
      if (res?.answer_id && lang && lang !== 'en' && (res.displayed_claims || []).length > 0) {
        setTranslating(true)
        translateClaims(res.answer_id, lang)
          .then(tr => setTranslatedClaims(tr))
          .catch(() => setTranslatedClaims({ translation_status: 'unavailable', claims: [] }))
          .finally(() => setTranslating(false))
      }
    } catch (err) {
      setResult(null)
      setError(err?.message || t('ask.errorFallback'))
    } finally {
      window.clearTimeout(phaseTimer)
      setLoading(false)
      setLoadingPhase('')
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

        {loading && <LoadingState message={loadingPhase || t('ask.loading')} />}
        {!loading && error && <ErrorState message={error} />}
        {!loading && !error && !result && (
          <EmptyState title={t('ask.emptyTitle')} message={t('ask.emptyMsg')} />
        )}

        {!loading && !error && result && result.abstained && (
          <div style={{ display: 'grid', gap: 18 }}>
            <section className="surface-card" aria-label={t('ask.abstainedTitle')}>
              <div className="surface-card-header">
                <h2>
                  {result.overall_status === 'GENERATION_UNAVAILABLE'
                    ? 'Model Generation Unavailable'
                    : result.overall_status === 'ABSTAINED_NO_VERIFIED_CLAIMS'
                      ? 'No Verified Claims Survived'
                      : t('ask.abstainedTitle')}
                </h2>
                <StatusBadge
                  status={result.overall_status || 'UNSUPPORTED'}
                  label={
                    result.overall_status === 'GENERATION_UNAVAILABLE'
                      ? 'GENERATION UNAVAILABLE'
                      : result.overall_status === 'ABSTAINED_NO_VERIFIED_CLAIMS'
                        ? 'ABSTAINED'
                        : t('ask.abstainedBadge')
                  }
                  tone="warning"
                />
              </div>
              <div className="state-box warning">
                <Info size={18} style={{ flexShrink: 0, marginTop: 2 }} />
                <div>
                  <strong>{t('ask.retrievalStatus')}: {result.retrieval_status}</strong>
                  <p style={{ margin: '6px 0 0' }}>
                    {result.overall_status === 'GENERATION_UNAVAILABLE'
                      ? 'The AI model could not generate a response in time. Relevant retrieved sentences are shown below for direct inspection.'
                      : result.overall_status === 'ABSTAINED_NO_VERIFIED_CLAIMS'
                        ? 'None of the model claims passed server-side sentence verification. Retrieved context is shown below.'
                        : (result.connection || result.potential_issue || 'No sufficiently relevant evidence matched your question.')}
                  </p>
                </div>
              </div>
              {result.text_quality?.affected_sources_pages?.length > 0 && (
                <div className="state-box warning" style={{ marginTop: 12 }}>
                  <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>Some matching pages have unreadable text in the PDF extraction; this answer may be incomplete.</span>
                </div>
              )}
              {Array.isArray(result.withheld_claims) && result.withheld_claims.length > 0 && (
                <details style={{ marginTop: 14, fontSize: '0.86rem' }}>
                  <summary style={{ cursor: 'pointer', fontWeight: 600, color: 'var(--navy-deep)' }}>
                    Withheld claims ({result.withheld_claims.length})
                  </summary>
                  <div style={{ display: 'grid', gap: 8, marginTop: 10 }}>
                    {result.withheld_claims.map((wc, idx) => (
                      <div className="claim-card" key={idx}>
                        <div className="claim-card-head">
                          <span>{wc.claim}</span>
                          <StatusBadge status={wc.status} />
                        </div>
                        {wc.reason && <p style={{ margin: '4px 0 0', fontSize: '0.8rem', color: 'var(--text-muted)' }}>{wc.reason}</p>}
                      </div>
                    ))}
                  </div>
                </details>
              )}
            </section>

            {Array.isArray(result.evidence) && result.evidence.length > 0 && (
              <section className="surface-card" aria-label="Retrieved context">
                <div className="surface-card-header">
                  <h2 style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                    <BookOpen size={18} color="var(--navy-primary)" /> Retrieved Context (Not Cited by Model)
                  </h2>
                  <StatusBadge status="UNVERIFIED" label="retrieved context, not cited by the model" tone="neutral" />
                </div>
                {result.evidence.map((ev, idx) => (
                  <div className="evidence-quote-box" key={idx}>
                    <blockquote>“{ev.quote || ev.text}”</blockquote>
                    <div className="evidence-quote-meta" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                      <span>
                        {t('ask.sourceMeta', { source: ev.source, page: ev.page ?? '—', chunk: ev.chunk_id ?? '—' })}
                        {ev.sid ? ` · ${ev.sid}` : ''}
                      </span>
                      {ev.source && ev.page && (
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => setInspectedSource({ source: ev.source, page: ev.page, quote: ev.quote || '' })}
                        >
                          <ExternalLink size={12} /> Inspect Source Page
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </section>
            )}
          </div>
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
                  {result.cached && <StatusBadge status="CACHED" label="Cached" tone="neutral" />}
                  {result.pre_verified_example && <StatusBadge status="EXAMPLE" label="Pre-verified example" tone="neutral" />}
                  {result.confidence && <StatusBadge status={result.confidence} label={t('ask.confidence', { level: result.confidence })} tone="neutral" />}
                </div>
              </div>

              {result.text_quality?.affected_sources_pages?.length > 0 && (
                <div className="state-box warning" style={{ marginBottom: 14 }}>
                  <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>Some matching pages have unreadable text in the PDF extraction; this answer may be incomplete.</span>
                </div>
              )}

              {result.verification_summary && (
                <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: 14 }}>
                  <span>Supported: <strong>{result.verification_summary.supported}</strong></span>
                  <span>Partial: <strong>{result.verification_summary.partial}</strong></span>
                  <span>Withheld: <strong>{result.verification_summary.withheld}</strong></span>
                  <span>Rejected citations: <strong>{result.verification_summary.citations_rejected}</strong></span>
                </div>
              )}

              {translating && (
                <div className="state-box" style={{ marginBottom: 12 }}>
                  <Info size={15} /> <span>Translating verified claims…</span>
                </div>
              )}

              {Array.isArray(result.displayed_claims) && result.displayed_claims.length > 0 ? (
                <div style={{ display: 'grid', gap: 10 }}>
                  {result.displayed_claims.map((c, idx) => {
                    const trItem = translatedClaims?.claims?.[idx]
                    const showTranslated = trItem && trItem.translation_status === 'ok' && trItem.translated_claim !== c.claim
                    return (
                      <div className="claim-card" key={c.sid || idx}>
                        <div className="claim-card-head">
                          <strong style={{ color: 'var(--navy-deep)', fontSize: '0.94rem' }}>
                            {showTranslated ? trItem.translated_claim : c.claim}
                          </strong>
                          <div style={{ display: 'inline-flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                            <StatusBadge status={c.status} />
                            {c.label && <StatusBadge status="PARTIAL_LABEL" label={c.label} tone="warning" />}
                          </div>
                        </div>
                        {showTranslated && (
                          <div style={{ marginTop: 6, fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                            <div style={{ fontStyle: 'italic', marginBottom: 4 }}>
                              Machine translation of the verified English claim
                            </div>
                            <details>
                              <summary style={{ cursor: 'pointer' }}>Verified original</summary>
                              <p style={{ margin: '4px 0 0' }}>{c.claim}</p>
                            </details>
                          </div>
                        )}
                        <div style={{ marginTop: 6, fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                          {c.source} · Page {c.page ?? '—'} · {c.sid}
                        </div>
                      </div>
                    )
                  })}
                </div>
              ) : (
                <>
                  {result.potential_issue && <p style={{ marginTop: 0, fontWeight: 600, color: 'var(--navy-deep)' }}>{result.potential_issue}</p>}
                  {result.connection && <p style={{ color: 'var(--text-body)' }}>{result.connection}</p>}
                </>
              )}

              {(result.historical_signal || result.potential_policy_gap) && (
                <div className="two-col-panel" style={{ gap: 16, marginTop: 16 }}>
                  {result.historical_signal && (
                    <div style={{ padding: 14, borderRadius: 'var(--radius-sm)', background: 'var(--warm-white)', border: '1px solid var(--border-subtle)' }}>
                      <span className="eyebrow">{t('ask.historicalSignal')}</span>
                      <p style={{ margin: '4px 0 0', fontSize: '0.88rem' }}>{result.historical_signal}</p>
                    </div>
                  )}
                  {result.potential_policy_gap && (
                    <div style={{ padding: 14, borderRadius: 'var(--radius-sm)', background: 'var(--warm-white)', border: '1px solid var(--border-subtle)' }}>
                      <span className="eyebrow">{t('ask.policyGap')}</span>
                      <p style={{ margin: '4px 0 0', fontSize: '0.88rem' }}>{result.potential_policy_gap}</p>
                    </div>
                  )}
                </div>
              )}

              {Array.isArray(result.withheld_claims) && result.withheld_claims.length > 0 && (
                <details style={{ marginTop: 14, fontSize: '0.86rem' }}>
                  <summary style={{ cursor: 'pointer', fontWeight: 600, color: 'var(--navy-deep)' }}>
                    Withheld claims ({result.withheld_claims.length})
                  </summary>
                  <div style={{ display: 'grid', gap: 8, marginTop: 10 }}>
                    {result.withheld_claims.map((wc, idx) => (
                      <div className="claim-card" key={idx}>
                        <div className="claim-card-head">
                          <span>{wc.claim}</span>
                          <StatusBadge status={wc.status} />
                        </div>
                        {wc.reason && <p style={{ margin: '4px 0 0', fontSize: '0.8rem', color: 'var(--text-muted)' }}>{wc.reason}</p>}
                      </div>
                    ))}
                  </div>
                </details>
              )}

              {result.cross_document_analysis?.multi_document && (
                <div style={{ marginTop: 14, padding: 12, borderRadius: 'var(--radius-sm)', background: 'var(--sandstone-soft)', border: '1px solid var(--border-subtle)', fontSize: '0.86rem' }}>
                  <strong style={{ display: 'inline-flex', alignItems: 'center', gap: 6, color: 'var(--navy-deep)' }}>
                    <Layers size={15} /> Cross-Document Synthesis ({result.cross_document_analysis.document_count} documents)
                  </strong>
                  <div style={{ marginTop: 4, color: 'var(--text-body)' }}>
                    Sources compared: {(result.cross_document_analysis.documents_compared || []).join(' · ')}
                  </div>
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
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                      {t('ask.sourceMeta', { source: ev.title || ev.source, page: ev.page ?? '—', chunk: ev.chunk_id ?? '—' })}
                      {ev.sid ? ` · ${ev.sid}` : ''}
                      {ev.section ? ` · ${ev.section}` : ''}
                      {ev.doc_type === 'demo' && <StatusBadge status="DEMO" label="Demo document" tone="warning" />}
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

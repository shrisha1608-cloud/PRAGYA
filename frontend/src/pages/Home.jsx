import React, { useEffect } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  ClipboardCheck,
  Database,
  FileSearch,
  FileText,
  Globe2,
  ShieldCheck,
} from 'lucide-react'
import { PAGE_HEADERS } from '../config/pageHeaders'
import { useI18n } from '../context/I18nContext'
import Navbar from '../components/layout/Navbar'
import Footer from '../components/layout/Footer'

export default function Home() {
  const { t } = useI18n()

  useEffect(() => {
    document.title = `${t('brand.name')} — ${t('brand.tagline')}`
  }, [t])

  const heroAsset = PAGE_HEADERS.home

  const pillars = [
    { icon: FileSearch, title: t('home.pillars.answersTitle'), description: t('home.pillars.answersDesc') },
    { icon: ClipboardCheck, title: t('home.pillars.claimsTitle'), description: t('home.pillars.claimsDesc') },
    { icon: Globe2, title: t('home.pillars.langTitle'), description: t('home.pillars.langDesc') },
    { icon: FileText, title: t('home.pillars.docsTitle'), description: t('home.pillars.docsDesc') },
  ]

  const steps = [
    { step: '01', title: t('home.steps.s1Title'), description: t('home.steps.s1Desc') },
    { step: '02', title: t('home.steps.s2Title'), description: t('home.steps.s2Desc') },
    { step: '03', title: t('home.steps.s3Title'), description: t('home.steps.s3Desc') },
    { step: '04', title: t('home.steps.s4Title'), description: t('home.steps.s4Desc') },
  ]

  return (
    <div style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
      <Navbar />

      <main id="main-content" style={{ flex: 1 }}>
        <section className="home-hero jaali-subtle" aria-labelledby="hero-heading">
          <div className="home-hero-bg" aria-hidden="true">
            <img src={heroAsset.image} alt={heroAsset.alt} />
          </div>

          <div className="container">
            <div className="home-hero-inner">
              <div className="hero-kicker">{t('home.kicker')}</div>
              <h1 id="hero-heading">{t('brand.name')}</h1>
              <p className="home-hero-lead">{t('home.lead')}</p>

              <div className="hero-cta-row">
                <Link to="/workspace/ask" className="btn btn-primary btn-pill">
                  {t('home.ctaPrimary')} <ArrowRight size={16} aria-hidden="true" />
                </Link>
                <Link to="/workspace/evidence" className="btn btn-secondary btn-pill">
                  {t('home.ctaSecondary')}
                </Link>
              </div>

              <div className="hero-meta-strip">
                <span><ShieldCheck size={14} aria-hidden="true" /> {t('home.trustCitations')}</span>
                <span><Database size={14} aria-hidden="true" /> {t('home.trustOffline')}</span>
                <span><BookOpen size={14} aria-hidden="true" /> {t('home.trustAcademic')}</span>
              </div>
            </div>
          </div>

          <span className="hero-accent-rule" aria-hidden="true"><i /><i /><i /></span>
        </section>

        <section className="pillars-band" aria-label="Key capabilities">
          <div className="container">
            <div className="pillars-grid">
              {pillars.map(({ icon: Icon, title, description }) => (
                <div className="pillar-item" key={title}>
                  <div className="pillar-icon">
                    <Icon size={20} aria-hidden="true" />
                  </div>
                  <h3>{title}</h3>
                  <p>{description}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="section section-sand" aria-labelledby="how-heading">
          <div className="container">
            <div className="section-header center">
              <div className="eyebrow">{t('home.methodology')}</div>
              <h2 id="how-heading">{t('home.howTitle')}</h2>
              <p>{t('home.howSubtitle')}</p>
            </div>
            <div className="steps-grid">
              {steps.map(item => (
                <article className="step-card" key={item.step}>
                  <span className="step-num">{item.step}</span>
                  <h3>{item.title}</h3>
                  <p>{item.description}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="section section-white" aria-labelledby="grounding-heading">
          <div className="container two-col-panel">
            <div>
              <div className="eyebrow">{t('home.groundingEyebrow')}</div>
              <h2 id="grounding-heading" style={{ margin: '0 0 12px', color: 'var(--navy-deep)' }}>
                {t('home.groundingTitle')}
              </h2>
              <p style={{ margin: 0, color: 'var(--text-muted)' }}>
                {t('home.groundingSubtitle')}
              </p>
              <ul className="info-list">
                <li><CheckCircle2 size={17} aria-hidden="true" /><span>{t('home.groundingPoint1')}</span></li>
                <li><CheckCircle2 size={17} aria-hidden="true" /><span>{t('home.groundingPoint2')}</span></li>
                <li><CheckCircle2 size={17} aria-hidden="true" /><span>{t('home.groundingPoint3')}</span></li>
              </ul>
            </div>

            <div className="surface-card" style={{ background: 'var(--warm-white)' }}>
              <div className="eyebrow">{t('home.formatsEyebrow')}</div>
              <h3 style={{ margin: '0 0 8px', color: 'var(--navy-deep)' }}>{t('home.formatsTitle')}</h3>
              <p style={{ margin: '0 0 14px', fontSize: '0.9rem', color: 'var(--text-muted)' }}>
                {t('home.formatsDesc')}
              </p>
              <div className="lang-badge-row">
                <span className="lang-pill">English</span>
                <span className="lang-pill">हिन्दी</span>
                <span className="lang-pill">தமிழ்</span>
                <span className="lang-pill">తెలుగు</span>
              </div>
              <div style={{ marginTop: 20, paddingTop: 16, borderTop: '1px solid var(--border-subtle)', display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                <Link to="/workspace/claims" className="btn btn-secondary btn-sm">{t('home.tryClaimValidation')}</Link>
                <Link to="/how-it-works" className="btn btn-ghost btn-sm">{t('home.readArchitecture')}</Link>
              </div>
            </div>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  )
}

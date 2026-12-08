import React from 'react'
import { Link } from 'react-router-dom'
import { SUPPORTED_LANGUAGES, useI18n } from '../../context/I18nContext'

function TricolourWaveDivider() {
  return (
    <div className="tricolour-wave-divider" aria-hidden="true">
      <svg viewBox="0 0 1440 68" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">
        {/* Deep navy footer base rising into the wave */}
        <path
          d="M0,40 C240,68 480,14 760,38 C1040,62 1260,22 1440,36 L1440,68 L0,68 Z"
          fill="#102A43"
        />
        {/* Saffron wave ribbon */}
        <path
          d="M0,26 C240,54 480,0 760,24 C1040,48 1260,8 1440,22"
          fill="none"
          stroke="#D89B35"
          strokeWidth="4.5"
          strokeLinecap="round"
        />
        {/* Warm ivory / white wave ribbon */}
        <path
          d="M0,33 C240,61 480,7 760,31 C1040,55 1260,15 1440,29"
          fill="none"
          stroke="#FAFAF7"
          strokeWidth="4.5"
          strokeLinecap="round"
        />
        {/* Forest green wave ribbon */}
        <path
          d="M0,40 C240,68 480,14 760,38 C1040,62 1260,22 1440,36"
          fill="none"
          stroke="#356B50"
          strokeWidth="4.5"
          strokeLinecap="round"
        />
      </svg>
    </div>
  )
}

function GatewayOfIndiaGoldArt() {
  return (
    <svg
      className="footer-gateway-art"
      viewBox="0 0 360 210"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <g stroke="#E2B04A" strokeWidth="1.45" strokeLinecap="round" strokeLinejoin="round">
        {/* Stepped plinth & base */}
        <line x1="16" y1="194" x2="344" y2="194" />
        <line x1="28" y1="186" x2="332" y2="186" />
        <line x1="40" y1="178" x2="320" y2="178" />

        {/* Left & right outer wings with side arches */}
        <rect x="44" y="106" width="52" height="72" />
        <rect x="264" y="106" width="52" height="72" />
        <path d="M56 178 V136 Q70 116 84 136 V178" />
        <path d="M62 178 V140 Q70 126 78 140 V178" opacity="0.7" />
        <path d="M276 178 V136 Q290 116 304 136 V178" />
        <path d="M282 178 V140 Q290 126 298 140 V178" opacity="0.7" />

        {/* Central triumphal monument block */}
        <rect x="96" y="70" width="168" height="108" />
        {/* Upper cornice & decorative frieze */}
        <line x1="90" y1="70" x2="270" y2="70" />
        <line x1="94" y1="78" x2="266" y2="78" />
        <line x1="96" y1="90" x2="264" y2="90" opacity="0.75" />
        {/* Balustrade crenellations */}
        <path d="M104 70 V62 H256 V70" />
        <path d="M116 62 V70 M132 62 V70 M148 62 V70 M164 62 V70 M180 62 V70 M196 62 V70 M212 62 V70 M228 62 V70 M244 62 V70" opacity="0.7" />

        {/* Central Indo-Saracenic grand pointed arch */}
        <path d="M134 178 V126 Q134 94 180 84 Q226 94 226 126 V178" strokeWidth="1.8" />
        <path d="M144 178 V129 Q144 103 180 94 Q216 103 216 129 V178" opacity="0.8" />
        {/* Recessed arch lattice details */}
        <path d="M154 128 Q180 112 206 128" opacity="0.55" />
        <circle cx="180" cy="108" r="4" opacity="0.75" />

        {/* Central raised pavilion / crest */}
        <rect x="150" y="48" width="60" height="14" />
        <path d="M156 48 Q180 30 204 48" />
        <line x1="180" y1="30" x2="180" y2="21" />
        <circle cx="180" cy="19" r="2.2" />

        {/* Four iconic Gateway of India corner turrets with chhatri domes */}
        {/* Far left turret */}
        <rect x="34" y="84" width="16" height="94" />
        <path d="M32 84 H52 M36 84 V72 H48 V84" />
        <path d="M34 72 Q42 58 50 72 Z" />
        <line x1="42" y1="58" x2="42" y2="51" />

        {/* Inner left turret */}
        <rect x="88" y="46" width="18" height="132" />
        <path d="M85 46 H109 M90 46 V34 H104 V46" />
        <path d="M88 34 Q97 16 106 34 Z" />
        <line x1="97" y1="16" x2="97" y2="9" />

        {/* Inner right turret */}
        <rect x="254" y="46" width="18" height="132" />
        <path d="M251 46 H275 M256 46 V34 H270 V46" />
        <path d="M254 34 Q263 16 272 34 Z" />
        <line x1="263" y1="16" x2="263" y2="9" />

        {/* Far right turret */}
        <rect x="310" y="84" width="16" height="94" />
        <path d="M308 84 H328 M312 84 V72 H324 V84" />
        <path d="M310 72 Q318 58 326 72 Z" />
        <line x1="318" y1="58" x2="318" y2="51" />
      </g>
    </svg>
  )
}

export default function Footer() {
  const { lang, setLang, t } = useI18n()
  const year = new Date().getFullYear()

  return (
    <div className="site-footer-wrap">
      <TricolourWaveDivider />
      <footer className="site-footer" role="contentinfo">
        <GatewayOfIndiaGoldArt />

        <div className="container footer-inner">
          <div>
            <Link to="/" className="brand-mark brand-mark-light">
              <span className="brand-emblem">
                <img src="/assets/pragya-logo.svg" alt="PRAGYA" />
              </span>
              <span>
                <span className="brand-title" style={{ display: 'block' }}>{t('brand.name')}</span>
                <span className="brand-subtitle" style={{ display: 'block' }}>
                  {t('brand.tagline')}
                </span>
              </span>
            </Link>
            <p className="footer-desc">{t('brand.footerDesc')}</p>
          </div>

          <nav className="footer-col" aria-label={t('footer.explore')}>
            <h4>{t('footer.explore')}</h4>
            <ul>
              <li><Link to="/">{t('nav.home')}</Link></li>
              <li><Link to="/workspace">{t('nav.dashboard')}</Link></li>
              <li><Link to="/workspace/ask">{t('nav.askPragya')}</Link></li>
              <li><Link to="/workspace/evidence">{t('nav.evidenceLibrary')}</Link></li>
            </ul>
          </nav>

          <nav className="footer-col" aria-label={t('footer.tools')}>
            <h4>{t('footer.tools')}</h4>
            <ul>
              <li><Link to="/workspace/claims">{t('nav.claimValidation')}</Link></li>
              <li><Link to="/workspace/insights">{t('nav.insights')}</Link></li>
              <li><Link to="/workspace/policy">{t('nav.policyWorkspace')}</Link></li>
              <li><Link to="/workspace/settings">{t('nav.systemStatus')}</Link></li>
            </ul>
          </nav>

          <nav className="footer-col" aria-label={t('footer.information')}>
            <h4>{t('footer.information')}</h4>
            <ul>
              <li><Link to="/about">{t('footer.aboutPragya')}</Link></li>
              <li><Link to="/help">{t('footer.help')}</Link></li>
              <li><Link to="/contact">{t('footer.contact')}</Link></li>
              <li><Link to="/accessibility">{t('footer.accessibility')}</Link></li>
            </ul>
          </nav>

          <div className="footer-col">
            <h4>{t('footer.languages')}</h4>
            <div className="footer-lang-pills" role="group" aria-label={t('a11y.selectLanguage')}>
              {SUPPORTED_LANGUAGES.map(([code, label]) => (
                <button
                  key={code}
                  type="button"
                  className={`footer-lang-btn ${lang === code ? 'active' : ''}`}
                  onClick={() => setLang(code)}
                  aria-pressed={lang === code}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="footer-bottom">
          <div className="container">
            <div className="footer-bottom-row">
              <span>{t('footer.copyright', { year })}</span>
              <div className="footer-legal-links">
                <Link to="/privacy">{t('footer.privacy')}</Link>
                <Link to="/terms">{t('footer.terms')}</Link>
                <Link to="/sitemap">{t('footer.sitemap')}</Link>
                <Link to="/resources">{t('footer.credits')}</Link>
              </div>
            </div>
            <p className="footer-disclaimer">{t('footer.disclaimer')}</p>
          </div>
        </div>
      </footer>
    </div>
  )
}

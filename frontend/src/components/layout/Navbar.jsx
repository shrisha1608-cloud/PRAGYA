import React, { useEffect, useRef, useState } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { ExternalLink, FileText, Globe2, Menu, Search, X } from 'lucide-react'
import { SUPPORTED_LANGUAGES, useI18n } from '../../context/I18nContext'
import { useAuth } from '../../auth/AuthProvider'
import { searchPragya } from '../../services/api'
import { EmptyState, ErrorState } from '../common/StateBlocks'

export function BrandMark({ light = false }) {
  const { t } = useI18n()
  return (
    <Link to="/" className={`brand-mark ${light ? 'brand-mark-light' : ''}`}>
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
  )
}

export function LanguageDropdown() {
  const { lang, setLang, t } = useI18n()
  return (
    <label className="lang-select">
      <Globe2 size={14} aria-hidden="true" />
      <span className="sr-only">{t('a11y.selectLanguage')}</span>
      <select value={lang} onChange={e => setLang(e.target.value)} aria-label={t('a11y.selectLanguage')}>
        {SUPPORTED_LANGUAGES.map(([code, label]) => (
          <option key={code} value={code}>{label}</option>
        ))}
      </select>
    </label>
  )
}

export default function Navbar() {
  const { user } = useAuth()
  const { t } = useI18n()
  const location = useLocation()
  const nav = useNavigate()
  const [mobileOpen, setMobileOpen] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [searchState, setSearchState] = useState('idle')
  const [retrievalStatus, setRetrievalStatus] = useState('')
  const [errorMsg, setErrorMsg] = useState('')
  const [results, setResults] = useState([])
  const inputRef = useRef(null)

  useEffect(() => {
    setMobileOpen(false)
    setSearchOpen(false)
  }, [location.pathname])

  useEffect(() => {
    if (searchOpen) setTimeout(() => inputRef.current?.focus(), 30)
  }, [searchOpen])

  const runSearch = async () => {
    const q = query.trim()
    if (!q) return
    setSearchState('loading')
    setErrorMsg('')
    try {
      const data = await searchPragya(q)
      setResults(data.results || [])
      setRetrievalStatus(data.retrieval_status || '')
      setSearchState('done')
    } catch (err) {
      setResults([])
      setErrorMsg(err?.message || t('ask.errorFallback'))
      setSearchState('error')
    }
  }

  return (
    <>
      <a className="skip-link" href="#main-content">{t('a11y.skipToContent')}</a>
      <header className="site-navbar">
        <div className="container site-navbar-inner">
          <BrandMark />

          <nav className={`nav-links ${mobileOpen ? 'open' : ''}`} aria-label="Primary navigation">
            <NavLink to="/" end>{t('nav.home')}</NavLink>
            <NavLink to="/workspace">{t('nav.dashboard')}</NavLink>
            <NavLink to="/workspace/ask">{t('nav.askPragya')}</NavLink>
            <NavLink to="/workspace/evidence">{t('nav.documents')}</NavLink>
            <NavLink to="/platform">{t('nav.tools')}</NavLink>
            <NavLink to="/about">{t('nav.about')}</NavLink>
          </nav>

          <div className="nav-actions">
            <LanguageDropdown />
            <button
              type="button"
              className="icon-btn"
              aria-label={t('a11y.searchDocuments')}
              aria-expanded={searchOpen}
              onClick={() => setSearchOpen(v => !v)}
            >
              <Search size={16} />
            </button>
            {user ? (
              <Link to="/workspace" className="btn btn-primary btn-sm btn-pill">{t('nav.workspace')}</Link>
            ) : (
              <Link to="/login" className="btn btn-primary btn-sm btn-pill">{t('nav.login')}</Link>
            )}
            <button
              type="button"
              className="icon-btn mobile-nav-toggle"
              aria-label={t('a11y.toggleMenu')}
              aria-expanded={mobileOpen}
              onClick={() => setMobileOpen(v => !v)}
            >
              {mobileOpen ? <X size={18} /> : <Menu size={18} />}
            </button>
          </div>
        </div>

        {searchOpen && (
          <div className="search-drawer" role="search">
            <div className="container">
              <div className="search-bar-row">
                <Search size={17} color="var(--text-muted)" aria-hidden="true" />
                <input
                  ref={inputRef}
                  value={query}
                  onChange={e => setQuery(e.target.value)}
                  onKeyDown={e => { if (e.key === 'Enter') runSearch(); if (e.key === 'Escape') setSearchOpen(false) }}
                  placeholder={t('search.placeholder')}
                  aria-label={t('a11y.searchDocuments')}
                />
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={runSearch}
                  disabled={!query.trim() || searchState === 'loading'}
                >
                  {searchState === 'loading' ? t('search.searching') : t('search.btn')}
                </button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setSearchOpen(false)} aria-label={t('a11y.closeSearch')}>
                  <X size={16} />
                </button>
              </div>

              {searchState === 'error' && (
                <div style={{ marginTop: 12 }}>
                  <ErrorState message={errorMsg} />
                </div>
              )}

              {searchState === 'done' && results.length === 0 && (
                <div style={{ marginTop: 12 }}>
                  <EmptyState
                    message={
                      retrievalStatus === 'NO_RELEVANT_EVIDENCE'
                        ? t('search.noRelevant')
                        : t('search.noIndex')
                    }
                  />
                </div>
              )}

              {searchState === 'done' && results.length > 0 && (
                <div className="search-results-list" role="listbox" aria-label="Search results">
                  {results.map((r, idx) => (
                    <button
                      key={idx}
                      type="button"
                      className="search-result-item"
                      role="option"
                      onClick={() => {
                        setSearchOpen(false)
                        nav(`/workspace/ask?q=${encodeURIComponent(query)}`)
                      }}
                    >
                      <FileText size={16} color="var(--navy-primary)" style={{ marginTop: 2, flexShrink: 0 }} />
                      <div style={{ flex: 1 }}>
                        <strong>{r.source}</strong>
                        <span>
                          {r.page ? `${t('dashboard.colPages')} ${r.page}` : 'PDF'}
                          {r.section ? ` · ${r.section}` : ''}
                        </span>
                        <p>{r.passage}</p>
                      </div>
                      <ExternalLink size={14} color="var(--text-muted)" />
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </header>
    </>
  )
}

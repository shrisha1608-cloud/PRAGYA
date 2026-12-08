import React, { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowLeft, ArrowRight, Eye, EyeOff, Info, ShieldCheck } from 'lucide-react'
import { PAGE_HEADERS } from '../config/pageHeaders'
import { useAuth } from '../auth/AuthProvider'
import { useI18n } from '../context/I18nContext'
import { getAuthStatus } from '../services/api'
import { BrandMark, LanguageDropdown } from '../components/layout/Navbar'

function AuthShell({ mode }) {
  const nav = useNavigate()
  const { t } = useI18n()
  const { login, register, sessionMessage, clearSessionMessage } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [role, setRole] = useState('user')
  const [remember, setRemember] = useState(true)
  const [showPassword, setShowPassword] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [hasUsers, setHasUsers] = useState(true)

  const title = mode === 'register' ? t('auth.registerTitle') : t('auth.loginTitle')
  const subtitle = mode === 'register' ? t('auth.registerSubtitle') : t('auth.loginSubtitle')
  const action = mode === 'register' ? t('auth.registerAction') : t('auth.loginAction')

  useEffect(() => {
    document.title = `${action} — ${t('brand.name')}`
    getAuthStatus()
      .then(data => setHasUsers(Boolean(data?.has_users)))
      .catch(() => {})
  }, [action, t])

  const handleSubmit = async e => {
    e.preventDefault()
    setError('')
    clearSessionMessage()
    setSubmitting(true)
    try {
      const user =
        mode === 'register'
          ? await register(email, password, name, role)
          : await login(email, password, remember)
      nav(user?.role === 'admin' ? '/admin' : '/workspace')
    } catch (err) {
      setError(err?.message || 'Authentication failed.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-hero-panel">
        <img src={PAGE_HEADERS.auth.image} alt={PAGE_HEADERS.auth.alt} aria-hidden="true" style={{ opacity: 0.42, filter: 'none' }} />
        <BrandMark light />

        <div style={{ maxWidth: 420 }}>
          <div className="eyebrow" style={{ color: 'var(--sandstone)' }}>{t('auth.eyebrow')}</div>
          <h1 style={{ margin: '0 0 12px', fontFamily: 'var(--font-serif)', fontSize: '2rem', lineHeight: 1.2, color: 'var(--pure-white)', textShadow: '0 2px 6px rgba(10,24,42,0.55)' }}>
            {t('auth.heroTitle')}
          </h1>
          <p style={{ margin: 0, color: 'rgba(255, 255, 255, 0.92)', fontSize: '0.95rem', textShadow: '0 1px 4px rgba(10,24,42,0.55)' }}>
            {t('auth.heroDesc')}
          </p>
        </div>

        <p style={{ margin: 0, fontSize: '0.78rem', color: 'rgba(232, 223, 208, 0.9)' }}>
          {t('auth.heroFoot')}
        </p>
      </div>

      <div className="auth-form-panel">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 32 }}>
          <Link to="/" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: '0.88rem', fontWeight: 600 }}>
            <ArrowLeft size={15} /> {t('auth.backHome')}
          </Link>
          <LanguageDropdown />
        </div>

        <div className="auth-card">
          <div className="eyebrow">{t('auth.accountEyebrow')}</div>
          <h2>{title}</h2>
          <p>{subtitle}</p>

          {mode === 'login' && !hasUsers && (
            <div className="state-box warning" style={{ marginBottom: 16 }}>
              <Info size={16} style={{ flexShrink: 0, marginTop: 2 }} />
              <span>
                {t('auth.noUsersPrompt')}{' '}
                <Link to="/get-started" style={{ fontWeight: 700, textDecoration: 'underline' }}>
                  {t('auth.createFirstAdmin')}
                </Link>.
              </span>
            </div>
          )}

          {sessionMessage && (
            <div className="state-box warning" style={{ marginBottom: 16 }}>
              <Info size={16} />
              <span>{t('auth.sessionExpired')}</span>
            </div>
          )}

          {error && (
            <div className="state-box error" role="alert" style={{ marginBottom: 16 }}>
              <Info size={16} />
              <span>{error}</span>
            </div>
          )}

          <form className="auth-form" onSubmit={handleSubmit}>
            {mode === 'register' && (
              <>
                <div>
                  <label className="field-label" htmlFor="auth-name">{t('auth.fullName')}</label>
                  <input id="auth-name" className="input" value={name} onChange={e => setName(e.target.value)} placeholder={t('auth.fullNamePlaceholder')} required />
                </div>
                {!hasUsers && (
                  <div>
                    <span className="field-label">{t('auth.initialRole')}</span>
                    <div className="role-switch">
                      <button type="button" className={role === 'user' ? 'selected' : ''} onClick={() => setRole('user')}>{t('profile.roleUser')}</button>
                      <button type="button" className={role === 'admin' ? 'selected' : ''} onClick={() => setRole('admin')}>{t('profile.roleAdmin')}</button>
                    </div>
                  </div>
                )}
              </>
            )}

            <div>
              <label className="field-label" htmlFor="auth-email">{t('auth.emailLabel')}</label>
              <input id="auth-email" className="input" type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="analyst@example.org" required />
            </div>

            <div>
              <label className="field-label" htmlFor="auth-password">{t('auth.passwordLabel')}</label>
              <div className="password-wrap">
                <input
                  id="auth-password"
                  className="input"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  placeholder={mode === 'register' ? t('auth.passwordMinPlaceholder') : t('auth.passwordPlaceholder')}
                  minLength={mode === 'register' ? 8 : 1}
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(v => !v)}
                  aria-label="Toggle password visibility"
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            {mode === 'login' && (
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: '0.86rem', color: 'var(--text-muted)' }}>
                <input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)} />
                {t('auth.rememberMe')}
              </label>
            )}

            <button type="submit" className="btn btn-primary" disabled={submitting} style={{ width: '100%', marginTop: 4 }}>
              {submitting ? t('auth.authenticating') : action} <ArrowRight size={15} />
            </button>
          </form>

          <div style={{ marginTop: 20, fontSize: '0.84rem', color: 'var(--text-muted)', display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
            <span>
              {mode === 'register' ? t('auth.alreadyHaveAccount') : t('auth.newToPragya')}{' '}
              <Link to={mode === 'register' ? '/login' : '/get-started'} style={{ fontWeight: 600 }}>
                {mode === 'register' ? t('auth.loginAction') : t('auth.registerAction')}
              </Link>
            </span>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}><ShieldCheck size={14} /> {t('auth.backendVerified')}</span>
          </div>
        </div>
      </div>
    </div>
  )
}

export function Login() {
  return <AuthShell mode="login" />
}

export function GetStarted() {
  return <AuthShell mode="register" />
}

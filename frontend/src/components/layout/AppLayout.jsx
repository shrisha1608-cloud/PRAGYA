import React, { useState } from 'react'
import { Link } from 'react-router-dom'
import { Menu, X } from 'lucide-react'
import { useAuth } from '../../auth/AuthProvider'
import { useI18n } from '../../context/I18nContext'
import Sidebar from './Sidebar'
import Footer from './Footer'
import { BrandMark, LanguageDropdown } from './Navbar'

export default function AppLayout({ children }) {
  const { user } = useAuth()
  const { t } = useI18n()
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [collapsed, setCollapsed] = useState(false)

  return (
    <>
      <a className="skip-link" href="#main-content">{t('a11y.skipToContent')}</a>
      <div className={`app-shell ${collapsed ? 'sidebar-collapsed' : ''}`}>
        <Sidebar
          open={sidebarOpen}
          collapsed={collapsed}
          onToggleCollapse={() => setCollapsed(v => !v)}
          onClose={() => setSidebarOpen(false)}
        />
        <div className="app-main-col">
          <header className="app-topbar">
            <div className="topbar-left">
              <button
                type="button"
                className="icon-btn mobile-nav-toggle"
                aria-label={t('a11y.toggleMenu')}
                aria-expanded={sidebarOpen}
                onClick={() => setSidebarOpen(v => !v)}
              >
                {sidebarOpen ? <X size={18} /> : <Menu size={18} />}
              </button>
              <BrandMark />
            </div>

            <div className="topbar-right">
              <LanguageDropdown />
              <Link to="/workspace/profile" className="user-chip" aria-label={t('nav.profile')}>
                <span className="user-avatar">{(user?.name || 'U')[0].toUpperCase()}</span>
                <span>{user?.name || 'User'}</span>
              </Link>
            </div>
          </header>

          <main id="main-content" className="workspace-main-area">
            {children}
          </main>

          <Footer />
        </div>
      </div>
    </>
  )
}

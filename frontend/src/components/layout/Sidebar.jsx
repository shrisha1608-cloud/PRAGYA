import React from 'react'
import { NavLink, useNavigate } from 'react-router-dom'
import {
  BarChart3,
  BookOpen,
  ClipboardCheck,
  FolderOpen,
  LayoutDashboard,
  LogOut,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  User,
} from 'lucide-react'
import { useAuth } from '../../auth/AuthProvider'
import { useI18n } from '../../context/I18nContext'
import { BrandMark } from './Navbar'

const navItems = [
  { key: 'nav.dashboard', to: '/workspace', icon: LayoutDashboard, end: true },
  { key: 'nav.askPragya', to: '/workspace/ask', icon: MessageSquare },
  { key: 'nav.claimValidation', to: '/workspace/claims', icon: ClipboardCheck },
  { key: 'nav.evidenceLibrary', to: '/workspace/evidence', icon: BookOpen },
  { key: 'nav.insights', to: '/workspace/insights', icon: BarChart3 },
  { key: 'nav.policyWorkspace', to: '/workspace/policy', icon: FolderOpen },
  { key: 'nav.systemStatus', to: '/workspace/settings', icon: Settings },
]

export default function Sidebar({ open = false, collapsed = false, onToggleCollapse, onClose }) {
  const { logout } = useAuth()
  const { t } = useI18n()
  const nav = useNavigate()

  const handleLogout = async () => {
    await logout()
    if (onClose) onClose()
    nav('/login')
  }

  return (
    <aside className={`app-sidebar ${open ? 'open' : ''}`} aria-label="Workspace navigation">
      <div className="sidebar-head">
        <BrandMark light />
        {onToggleCollapse && (
          <button
            type="button"
            className="sidebar-collapse-btn"
            onClick={onToggleCollapse}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? <PanelLeftOpen size={15} /> : <PanelLeftClose size={15} />}
          </button>
        )}
      </div>

      <nav className="sidebar-nav">
        {navItems.map(({ key, to, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            title={t(key)}
            onClick={() => onClose && onClose()}
            className={({ isActive }) => (isActive ? 'active' : '')}
          >
            <Icon size={16} aria-hidden="true" />
            <span>{t(key)}</span>
          </NavLink>
        ))}
      </nav>

      <div className="sidebar-foot">
        <NavLink to="/workspace/profile" title={t('nav.profile')} onClick={() => onClose && onClose()}>
          <User size={16} aria-hidden="true" />
          <span>{t('nav.profile')}</span>
        </NavLink>
        <button type="button" title={t('nav.logout')} onClick={handleLogout}>
          <LogOut size={16} aria-hidden="true" />
          <span>{t('nav.logout')}</span>
        </button>
      </div>
    </aside>
  )
}

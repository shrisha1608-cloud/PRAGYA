import React from 'react'
import { Navigate } from 'react-router-dom'
import { useAuth } from './AuthProvider'

export default function ProtectedRoute({ children, admin = false }) {
  const { user, loading } = useAuth()
  if (loading) {
    return (
      <div className="workspace-page" style={{ padding: '4rem 2rem', textAlign: 'center' }}>
        <p>Verifying session…</p>
      </div>
    )
  }
  if (!user) return <Navigate to="/login" replace />
  if (admin && user.role !== 'admin') return <Navigate to="/workspace" replace />
  return children
}

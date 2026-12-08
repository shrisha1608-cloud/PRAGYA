import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import {
  fetchCurrentUser,
  loginRequest,
  logoutRequest,
  registerRequest,
  setAuthToken,
  setOnUnauthorized,
} from '../services/api'

const AuthContext = createContext({
  user: null,
  loading: true,
  sessionMessage: '',
  clearSessionMessage: () => {},
  login: async () => {},
  register: async () => {},
  logout: async () => {},
})

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)
  const [sessionMessage, setSessionMessage] = useState('')

  const clearSessionMessage = useCallback(() => setSessionMessage(''), [])

  // Validate active HttpOnly session cookie with the backend on boot.
  useEffect(() => {
    let active = true
    setOnUnauthorized(() => {
      setAuthToken(null)
      setUser(null)
      setSessionMessage('Your session has expired. Please sign in again.')
    })

    fetchCurrentUser()
      .then(data => {
        if (active && data?.user) {
          setUser(data.user)
        }
      })
      .catch(() => {
        if (active) {
          setAuthToken(null)
          setUser(null)
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
      setOnUnauthorized(null)
    }
  }, [])

  const login = useCallback(async (email, password, remember = true) => {
    const data = await loginRequest(email, password, remember)
    if (data?.access_token) setAuthToken(data.access_token)
    setUser(data.user)
    setSessionMessage('')
    return data.user
  }, [])

  const register = useCallback(async (email, password, name = '', role = 'user') => {
    const data = await registerRequest(email, password, name, role)
    if (data?.access_token) setAuthToken(data.access_token)
    setUser(data.user)
    setSessionMessage('')
    return data.user
  }, [])

  const logout = useCallback(async () => {
    try {
      await logoutRequest()
    } catch {
      // Clear local state even if backend is unreachable
    } finally {
      setAuthToken(null)
      setUser(null)
    }
  }, [])

  return (
    <AuthContext.Provider value={{ user, loading, sessionMessage, clearSessionMessage, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)

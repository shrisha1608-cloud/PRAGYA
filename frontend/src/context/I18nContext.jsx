import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import en from '../locales/en.json'
import hi from '../locales/hi.json'
import ta from '../locales/ta.json'
import te from '../locales/te.json'

export const SUPPORTED_LANGUAGES = [
  ['en', 'English', 'EN'],
  ['hi', 'हिन्दी', 'हि'],
  ['ta', 'தமிழ்', 'த'],
  ['te', 'తెలుగు', 'తె'],
]

const RESOURCES = { en, hi, ta, te }

function lookup(bundle, key) {
  return key.split('.').reduce((acc, part) => (acc && typeof acc === 'object' ? acc[part] : undefined), bundle)
}

export function translateKey(lang, key, vars = {}) {
  const active = RESOURCES[lang] || en
  let value = lookup(active, key)
  if (typeof value !== 'string') {
    value = lookup(en, key)
  }
  if (typeof value !== 'string') {
    return key
  }
  return value.replace(/\{(\w+)\}/g, (_, k) => (vars[k] !== undefined ? String(vars[k]) : `{${k}}`))
}

const I18nContext = createContext({
  lang: 'en',
  setLang: () => {},
  t: (key, vars) => translateKey('en', key, vars),
})

export function I18nProvider({ children }) {
  const [lang, setLangState] = useState(() => {
    const saved = localStorage.getItem('pragya-language')
    return saved && RESOURCES[saved] ? saved : 'en'
  })

  useEffect(() => {
    document.documentElement.lang = lang
  }, [lang])

  const setLang = useCallback(value => {
    const next = RESOURCES[value] ? value : 'en'
    localStorage.setItem('pragya-language', next)
    document.documentElement.lang = next
    setLangState(next)
  }, [])

  const t = useCallback((key, vars) => translateKey(lang, key, vars), [lang])

  return (
    <I18nContext.Provider value={{ lang, setLang, t }}>
      {children}
    </I18nContext.Provider>
  )
}

export const useI18n = () => useContext(I18nContext)

import React, { useEffect } from 'react'
import { PAGE_HEADERS } from '../../config/pageHeaders'
import Breadcrumbs from './Breadcrumbs'

/**
 * Reusable Indian institutional architectural masthead (260px desktop height).
 * Preserves natural architectural photography via CSS cover positioning and
 * uses only a localized directional scrim for heading legibility.
 */
export default function GovernmentPageHeader({
  title,
  description,
  headerKey = 'dashboard',
  backgroundImage,
  breadcrumbs = [],
  actions = null,
}) {
  const config = PAGE_HEADERS[headerKey] || PAGE_HEADERS.dashboard
  const imgSrc = backgroundImage || config.image

  useEffect(() => {
    if (title) {
      document.title = `${title} — PRAGYA`
    }
  }, [title])

  return (
    <header
      className="gov-page-header"
      role="banner"
      aria-label={config.alt}
      style={{
        backgroundImage: `url("${imgSrc}")`,
        backgroundPosition: config.objectPosition || 'center 40%',
      }}
    >
      <span className="gov-page-header-overlay" aria-hidden="true" />
      {config.landmark && (
        <span className="gov-landmark-pill" aria-hidden="true">{config.landmark}</span>
      )}
      <div className="gov-page-header-inner">
        <div>
          <Breadcrumbs items={breadcrumbs} />
          <h1>{title}</h1>
          {description && <p>{description}</p>}
        </div>
        {actions && <div className="gov-page-header-actions">{actions}</div>}
      </div>
    </header>
  )
}

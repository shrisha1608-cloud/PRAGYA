import React, { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowRight,
  BarChart3,
  BookOpen,
  CheckCircle2,
  ClipboardCheck,
  FolderOpen,
  Info,
  Mail,
  MapPin,
  MessageSquare,
  Search,
  Send,
  ShieldCheck,
} from 'lucide-react'
import Navbar from '../components/layout/Navbar'
import Footer from '../components/layout/Footer'
import GovernmentPageHeader from '../components/common/GovernmentPageHeader'

function PublicShell({ title, description, headerKey = 'dashboard', breadcrumbs = [], children }) {
  return (
    <div style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
      <Navbar />
      <main id="main-content" style={{ flex: 1 }}>
        <GovernmentPageHeader
          title={title}
          description={description}
          headerKey={headerKey}
          breadcrumbs={[{ label: 'Home', to: '/' }, ...breadcrumbs]}
        />
        <div className="container" style={{ paddingTop: 36, paddingBottom: 56 }}>
          {children}
        </div>
      </main>
      <Footer />
    </div>
  )
}

export function Platform() {
  const tools = [
    [MessageSquare, 'Ask PRAGYA', 'Ask questions over indexed government PDFs and receive server-verified citations.', '/workspace/ask'],
    [ClipboardCheck, 'Claim Validation', 'Check factual claims for numerical accuracy, negation flips, and relationship direction.', '/workspace/claims'],
    [BookOpen, 'Evidence Library', 'Search, browse, and (for administrators) upload PDF policy reports.', '/workspace/evidence'],
    [BarChart3, 'Insights', 'Inspect live indexed library metrics, chunk counts, and document coverage.', '/workspace/insights'],
    [FolderOpen, 'Policy Workspace', 'Organize research notes alongside your indexed evidence library.', '/workspace/policy'],
    [ShieldCheck, 'System Status', 'Verify local Ollama runtime health, FAISS vector count, and model configuration.', '/workspace/settings'],
  ]
  return (
    <PublicShell
      title="Platform & Tools"
      description="Integrated tools for transparent document retrieval, answer grounding, and claim verification."
      headerKey="dashboard"
      breadcrumbs={[{ label: 'Tools' }]}
    >
      <div className="steps-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))' }}>
        {tools.map(([Icon, name, copy, to]) => (
          <article className="surface-card" key={name}>
            <div className="pillar-icon" style={{ margin: '0 0 12px' }}><Icon size={20} /></div>
            <h2 style={{ margin: '0 0 8px', fontSize: '1.05rem', color: 'var(--navy-deep)' }}>{name}</h2>
            <p style={{ margin: '0 0 14px', fontSize: '0.9rem', color: 'var(--text-muted)' }}>{copy}</p>
            <Link to={to} style={{ fontWeight: 600, fontSize: '0.88rem', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              Open tool <ArrowRight size={14} />
            </Link>
          </article>
        ))}
      </div>
    </PublicShell>
  )
}

export function HowItWorks() {
  return (
    <PublicShell
      title="How PRAGYA Works"
      description="How local PDF indexing, hybrid retrieval, and server-side verification ensure grounded answers."
      headerKey="ask"
      breadcrumbs={[{ label: 'How It Works' }]}
    >
      <div className="surface-card">
        <h2 style={{ marginTop: 0, color: 'var(--navy-deep)' }}>End-to-End Grounded Pipeline</h2>
        <ol className="info-list">
          <li><CheckCircle2 size={17} /><span><strong>Incremental Atomic Indexing:</strong> Uploaded PDFs are validated, extracted with PyMuPDF, chunked, embedded via local Ollama, and committed atomically to generation-versioned FAISS indexes.</span></li>
          <li><CheckCircle2 size={17} /><span><strong>Relevance-Thresholded Retrieval:</strong> Hybrid cosine + lexical search rejects low-relevance chunks so unrelated queries abstain cleanly.</span></li>
          <li><CheckCircle2 size={17} /><span><strong>Server-Side Citation &amp; Claim Verification:</strong> Every cited chunk ID, page number, quotation, and factual claim is independently verified before returning results.</span></li>
        </ol>
      </div>
    </PublicShell>
  )
}

export function Impact() {
  return (
    <PublicShell
      title="Impact & Design Principles"
      description="Why evidence-linked answers and explicit abstention matter for public policy research."
      headerKey="insights"
      breadcrumbs={[{ label: 'Impact' }]}
    >
      <div className="two-col-panel">
        <div className="surface-card">
          <h2 style={{ marginTop: 0, color: 'var(--navy-deep)' }}>Verifiability Over Speculation</h2>
          <p style={{ color: 'var(--text-body)' }}>
            Policy researchers and citizens need answers they can trace back to the exact page of an official document.
            PRAGYA prioritizes citation integrity, contradiction detection, and honest abstention over speculative generation.
          </p>
        </div>
        <div className="surface-card">
          <h2 style={{ marginTop: 0, color: 'var(--navy-deep)' }}>Local-First Privacy</h2>
          <p style={{ color: 'var(--text-body)' }}>
            Documents, FAISS indexes, and Ollama models operate locally on your infrastructure, keeping sensitive policy
            drafts under local control.
          </p>
        </div>
      </div>
    </PublicShell>
  )
}

export function About() {
  return (
    <PublicShell
      title="About PRAGYA"
      description="An independent academic platform for evidence-grounded access to public policy documents."
      headerKey="home"
      breadcrumbs={[{ label: 'About PRAGYA' }]}
    >
      <div className="surface-card" style={{ maxWidth: 820 }}>
        <h2 style={{ marginTop: 0, color: 'var(--navy-deep)' }}>Intelligent Access to Public Knowledge</h2>
        <p>
          PRAGYA is an independent academic research project exploring how Retrieval-Augmented Generation (RAG) and
          deterministic claim verification can make complex government reports easier to search, understand, and verify.
        </p>
        <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem', marginBottom: 0 }}>
          <strong>Disclaimer:</strong> PRAGYA is an independent academic project. It is not affiliated with, endorsed by,
          or operated by the Government of India or any government ministry or department. Government documents remain
          the property of their respective publishers.
        </p>
      </div>
    </PublicShell>
  )
}

export function Resources() {
  return (
    <PublicShell
      title="Resources & Technology Credits"
      description="Open-source technologies powering PRAGYA's offline-first architecture."
      headerKey="evidence"
      breadcrumbs={[{ label: 'Resources' }]}
    >
      <div className="steps-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))' }}>
        {[
          ['React & Vite', 'Modular, code-split frontend interface with WCAG 2.1 AA accessibility practices.'],
          ['FastAPI & Uvicorn', 'Typed Python API with scrypt + HS256 JWT authentication and rate limiting.'],
          ['FAISS & PyMuPDF', 'Atomic generation-based vector indexing and PDF text extraction.'],
          ['Local Ollama & Qwen', 'Local LLM and embedding inference without mandatory cloud API calls.'],
        ].map(([title, desc]) => (
          <div className="surface-card" key={title}>
            <h3 style={{ margin: '0 0 8px', color: 'var(--navy-deep)' }}>{title}</h3>
            <p style={{ margin: 0, fontSize: '0.88rem', color: 'var(--text-muted)' }}>{desc}</p>
          </div>
        ))}
      </div>
    </PublicShell>
  )
}

export function HelpDesk() {
  const [query, setQuery] = useState('')
  const faqs = [
    ['How do I build the initial FAISS index?', 'Run `python -m rag.pdf_vector_store` from the project root, or sign in as an Administrator and use Settings -> Sync Index.'],
    ['Why did PRAGYA abstain on my question?', 'If no indexed passages pass the configured cosine-similarity and hybrid relevance thresholds, PRAGYA abstains rather than fabricating an answer.'],
    ['Who can upload new PDF documents?', 'Only authenticated Administrator accounts can upload PDFs or trigger reindexing. Standard users have read/query access.'],
    ['Which languages are supported?', 'The interface and claim validator support English, Hindi (Devanagari), Tamil, and Telugu.'],
  ]
  const filtered = faqs.filter(([q, a]) => `${q} ${a}`.toLowerCase().includes(query.toLowerCase()))

  return (
    <PublicShell
      title="Help & Support"
      description="Answers to common questions about document indexing, evidence retrieval, and claim validation."
      headerKey="settings"
      breadcrumbs={[{ label: 'Help' }]}
    >
      <div style={{ maxWidth: 820 }}>
        <div className="search-bar-row" style={{ marginBottom: 20 }}>
          <Search size={17} color="var(--text-muted)" />
          <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Filter help topics…" aria-label="Filter help topics" />
        </div>
        <div style={{ display: 'grid', gap: 14 }}>
          {filtered.map(([q, a]) => (
            <article className="surface-card" key={q}>
              <h3 style={{ margin: '0 0 6px', fontSize: '1rem', color: 'var(--navy-deep)' }}>{q}</h3>
              <p style={{ margin: 0, fontSize: '0.9rem', color: 'var(--text-body)' }}>{a}</p>
            </article>
          ))}
        </div>
      </div>
    </PublicShell>
  )
}

export function Contact() {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [msg, setMsg] = useState('')
  const [submitted, setSubmitted] = useState(false)

  const handleSubmit = e => {
    e.preventDefault()
    setSubmitted(true)
    setName('')
    setEmail('')
    setMsg('')
  }

  return (
    <PublicShell
      title="Contact"
      description="Reach out with academic inquiries, accessibility feedback, or documentation questions."
      headerKey="profile"
      breadcrumbs={[{ label: 'Contact' }]}
    >
      <div className="two-col-panel">
        <div className="surface-card">
          <h2 style={{ marginTop: 0, color: 'var(--navy-deep)' }}>Project Contact</h2>
          <p style={{ display: 'flex', alignItems: 'center', gap: 8 }}><Mail size={16} /> academic-project@pragya.example</p>
          <p style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 0 }}><MapPin size={16} /> India (Independent Academic Project)</p>
        </div>

        <form className="surface-card auth-form" onSubmit={handleSubmit}>
          <div>
            <label className="field-label" htmlFor="c-name">Name</label>
            <input id="c-name" className="input" value={name} onChange={e => setName(e.target.value)} required />
          </div>
          <div>
            <label className="field-label" htmlFor="c-email">Email</label>
            <input id="c-email" className="input" type="email" value={email} onChange={e => setEmail(e.target.value)} required />
          </div>
          <div>
            <label className="field-label" htmlFor="c-msg">Message</label>
            <textarea id="c-msg" className="textarea" value={msg} onChange={e => setMsg(e.target.value)} required />
          </div>
          {submitted && (
            <div className="state-box">
              <Info size={16} />
              <span>Your message has been recorded locally in this academic prototype.</span>
            </div>
          )}
          <button type="submit" className="btn btn-primary">Send Message <Send size={15} /></button>
        </form>
      </div>
    </PublicShell>
  )
}

export function PrivacyPolicy() {
  return (
    <PublicShell title="Privacy Policy" description="How PRAGYA handles local documents and sessions." headerKey="evidence" breadcrumbs={[{ label: 'Privacy Policy' }]}>
      <div className="surface-card" style={{ maxWidth: 820 }}>
        <h2 style={{ marginTop: 0, color: 'var(--navy-deep)' }}>Local-First Processing</h2>
        <p>Uploaded PDFs, FAISS vector indexes, and user queries are processed by your local FastAPI backend and local Ollama runtime.</p>
        <h3 style={{ color: 'var(--navy-deep)' }}>Session Security</h3>
        <p style={{ marginBottom: 0 }}>Authentication uses scrypt password hashes and signed HS256 JWT tokens stored in HttpOnly cookies, revoked server-side upon logout.</p>
      </div>
    </PublicShell>
  )
}

export function TermsOfUse() {
  return (
    <PublicShell title="Terms of Use" description="Guidelines for using the PRAGYA academic platform." headerKey="claims" breadcrumbs={[{ label: 'Terms of Use' }]}>
      <div className="surface-card" style={{ maxWidth: 820 }}>
        <h2 style={{ marginTop: 0, color: 'var(--navy-deep)' }}>Independent Academic Project</h2>
        <p>PRAGYA is an independent academic project and is not affiliated with or operated by the Government of India. Always verify critical policy decisions against original published documents.</p>
      </div>
    </PublicShell>
  )
}

export function Accessibility() {
  return (
    <PublicShell title="Accessibility Statement" description="Usability and accessibility practices informed by WCAG 2.1 AA and GIGW 3.0." headerKey="settings" breadcrumbs={[{ label: 'Accessibility' }]}>
      <div className="surface-card" style={{ maxWidth: 820 }}>
        <h2 style={{ marginTop: 0, color: 'var(--navy-deep)' }}>Accessible Digital Information</h2>
        <ul className="info-list">
          <li><CheckCircle2 size={17} /><span>Semantic HTML landmarks (`header`, `nav`, `main`, `footer`) and Skip-to-content navigation.</span></li>
          <li><CheckCircle2 size={17} /><span>High-contrast navy/white typography and visible keyboard focus outlines.</span></li>
          <li><CheckCircle2 size={17} /><span>Unicode font support via Inter, Noto Sans Devanagari, Noto Sans Tamil, and Noto Sans Telugu.</span></li>
        </ul>
      </div>
    </PublicShell>
  )
}

export function SitemapPage() {
  const groups = [
    ['Public Pages', [['Home', '/'], ['Tools', '/platform'], ['How It Works', '/how-it-works'], ['Impact', '/impact'], ['About', '/about'], ['Resources', '/resources'], ['Help', '/help'], ['Contact', '/contact']]],
    ['Workspace', [['Dashboard', '/workspace'], ['Ask PRAGYA', '/workspace/ask'], ['Claim Validation', '/workspace/claims'], ['Evidence Library', '/workspace/evidence'], ['Insights', '/workspace/insights'], ['Policy Workspace', '/workspace/policy'], ['System Status', '/workspace/settings'], ['Profile', '/workspace/profile']]],
    ['Account & Legal', [['Login', '/login'], ['Create Account', '/get-started'], ['Privacy Policy', '/privacy'], ['Terms of Use', '/terms'], ['Accessibility', '/accessibility']]],
  ]
  return (
    <PublicShell title="Sitemap" description="Complete directory of PRAGYA public and workspace pages." headerKey="dashboard" breadcrumbs={[{ label: 'Sitemap' }]}>
      <div className="steps-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))' }}>
        {groups.map(([heading, links]) => (
          <div className="surface-card" key={heading}>
            <h2 style={{ margin: '0 0 12px', fontSize: '1.02rem', color: 'var(--navy-deep)' }}>{heading}</h2>
            <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
              {links.map(([label, to]) => <li key={to}><Link to={to}>{label}</Link></li>)}
            </ul>
          </div>
        ))}
      </div>
    </PublicShell>
  )
}

export function NotFound() {
  return (
    <PublicShell title="Page Not Found (404)" description="The page you requested could not be located." headerKey="home" breadcrumbs={[{ label: '404' }]}>
      <div className="surface-card" style={{ maxWidth: 560 }}>
        <p style={{ marginTop: 0 }}>The link may be outdated or the route does not exist.</p>
        <div style={{ display: 'flex', gap: 10 }}>
          <Link to="/" className="btn btn-primary">Return Home</Link>
          <Link to="/help" className="btn btn-secondary">Visit Help</Link>
        </div>
      </div>
    </PublicShell>
  )
}

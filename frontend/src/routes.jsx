import React, { Suspense, lazy } from 'react'
import { Route, Routes } from 'react-router-dom'
import ProtectedRoute from './auth/ProtectedRoute'

// Route-level code splitting with React.lazy
const Home = lazy(() => import('./pages/Home'))
const Platform = lazy(() => import('./pages/PublicPages').then(m => ({ default: m.Platform })))
const HowItWorks = lazy(() => import('./pages/PublicPages').then(m => ({ default: m.HowItWorks })))
const Impact = lazy(() => import('./pages/PublicPages').then(m => ({ default: m.Impact })))
const About = lazy(() => import('./pages/PublicPages').then(m => ({ default: m.About })))
const Resources = lazy(() => import('./pages/PublicPages').then(m => ({ default: m.Resources })))
const HelpDesk = lazy(() => import('./pages/PublicPages').then(m => ({ default: m.HelpDesk })))
const Contact = lazy(() => import('./pages/PublicPages').then(m => ({ default: m.Contact })))
const PrivacyPolicy = lazy(() => import('./pages/PublicPages').then(m => ({ default: m.PrivacyPolicy })))
const TermsOfUse = lazy(() => import('./pages/PublicPages').then(m => ({ default: m.TermsOfUse })))
const Accessibility = lazy(() => import('./pages/PublicPages').then(m => ({ default: m.Accessibility })))
const SitemapPage = lazy(() => import('./pages/PublicPages').then(m => ({ default: m.SitemapPage })))
const NotFound = lazy(() => import('./pages/PublicPages').then(m => ({ default: m.NotFound })))

const Login = lazy(() => import('./pages/AuthPages').then(m => ({ default: m.Login })))
const GetStarted = lazy(() => import('./pages/AuthPages').then(m => ({ default: m.GetStarted })))

const AppLayout = lazy(() => import('./components/layout/AppLayout'))
const Dashboard = lazy(() => import('./pages/Dashboard'))
const EvidenceLibrary = lazy(() => import('./pages/EvidenceLibrary'))
const AskPragya = lazy(() => import('./pages/AskPragya'))
const ClaimValidation = lazy(() => import('./pages/ClaimValidation'))
const Insights = lazy(() => import('./pages/WorkspaceSecondary').then(m => ({ default: m.Insights })))
const PolicyWorkspace = lazy(() => import('./pages/WorkspaceSecondary').then(m => ({ default: m.PolicyWorkspace })))
const SettingsPage = lazy(() => import('./pages/WorkspaceSecondary').then(m => ({ default: m.SettingsPage })))
const ProfilePage = lazy(() => import('./pages/WorkspaceSecondary').then(m => ({ default: m.ProfilePage })))
const WorkspaceNotFound = lazy(() => import('./pages/WorkspaceSecondary').then(m => ({ default: m.WorkspaceNotFound })))

function PageFallback() {
  return (
    <div style={{ padding: '4rem 2rem', textAlign: 'center', color: '#102A43' }}>
      Loading…
    </div>
  )
}

function WorkspaceRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Dashboard />} />
      <Route path="/evidence" element={<EvidenceLibrary />} />
      <Route path="/ask" element={<AskPragya />} />
      <Route path="/claims" element={<ClaimValidation />} />
      <Route path="/insights" element={<Insights />} />
      <Route path="/policy" element={<PolicyWorkspace />} />
      <Route path="/settings" element={<SettingsPage />} />
      <Route path="/profile" element={<ProfilePage />} />
      <Route path="*" element={<WorkspaceNotFound />} />
    </Routes>
  )
}

export default function AppRoutes() {
  return (
    <Suspense fallback={<PageFallback />}>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/platform" element={<Platform />} />
        <Route path="/how-it-works" element={<HowItWorks />} />
        <Route path="/impact" element={<Impact />} />
        <Route path="/about" element={<About />} />
        <Route path="/resources" element={<Resources />} />
        <Route path="/help" element={<HelpDesk />} />
        <Route path="/contact" element={<Contact />} />
        <Route path="/privacy" element={<PrivacyPolicy />} />
        <Route path="/terms" element={<TermsOfUse />} />
        <Route path="/accessibility" element={<Accessibility />} />
        <Route path="/sitemap" element={<SitemapPage />} />
        <Route path="/login" element={<Login />} />
        <Route path="/get-started" element={<GetStarted />} />
        <Route
          path="/workspace/*"
          element={
            <ProtectedRoute>
              <AppLayout>
                <WorkspaceRoutes />
              </AppLayout>
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin"
          element={
            <ProtectedRoute admin>
              <AppLayout>
                <WorkspaceRoutes />
              </AppLayout>
            </ProtectedRoute>
          }
        />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Suspense>
  )
}

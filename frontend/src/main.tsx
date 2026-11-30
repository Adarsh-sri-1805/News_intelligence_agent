import { StrictMode, lazy } from "react"
import { createRoot } from "react-dom/client"
import { BrowserRouter, Link, Route, Routes } from "react-router"
import { DashboardShell } from "@/components/dashboard-shell"
import { Button } from "@/components/ui/button"
import { sections } from "@/lib/navigation"
import { ArticleDetailPage } from "@/pages/article-detail"
import { Home } from "@/pages/home"
import { Library } from "@/pages/library"
import { NewsTopic } from "@/pages/news-topic"
import { SettingsPage } from "@/pages/settings"
import { SearchPage } from "@/pages/search"
import "./index.css"

const Admin = lazy(() => import("@/pages/admin").then(module => ({ default: module.Admin })))
const AssistantPage = lazy(() => import("@/pages/assistant").then(module => ({ default: module.AssistantPage })))
const AlertsPage = lazy(() => import("@/pages/alerts").then(module => ({ default: module.AlertsPage })))
const BriefingPage = lazy(() => import("@/pages/briefing").then(module => ({ default: module.BriefingPage })))
const ResearchPage = lazy(() => import("@/pages/research").then(module => ({ default: module.ResearchPage })))

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route element={<DashboardShell />}>
          <Route index element={<Home />} />
          <Route path="/articles/:id" element={<ArticleDetailPage />} />
          <Route path="/search" element={<SearchPage />} />
          <Route path="/ai-assistant" element={<AssistantPage />} />
          <Route path="/research" element={<ResearchPage />} />
          <Route path="/alerts" element={<AlertsPage />} />
          <Route path="/briefing" element={<BriefingPage />} />
          {sections.slice(1, 3).map((section) => (
            <Route key={section.path} path={section.path} element={
              <NewsTopic {...section} category={section.path === "/ai-security" ? "ai-security" : "ai-technology"} />
            } />
          ))}
          <Route path="/library" element={<Library />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/admin" element={<Admin />} />
          <Route path="*" element={
            <>
              <h1>Page not found</h1>
              <Button asChild className="mt-5"><Link to="/">Return home</Link></Button>
            </>
          } />
        </Route>
      </Routes>
    </BrowserRouter>
  </StrictMode>,
)


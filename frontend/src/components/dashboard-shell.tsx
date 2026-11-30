import { Suspense, useEffect, useState, type FormEvent } from "react"
import { Activity, Menu, Moon, PanelLeftClose, PanelLeftOpen, Search, Sun, X } from "lucide-react"
import { Dialog } from "radix-ui"
import { NavLink, Outlet, useLocation, useNavigate, useNavigationType } from "react-router"
import { Button } from "@/components/ui/button"
import { VoiceNavigation } from "@/components/voice"
import { sections } from "@/lib/navigation"
import { useTheme } from "@/lib/theme"

function Sidebar({ collapsed = false, onNavigate }: { collapsed?: boolean; onNavigate?: () => void }) {
  return (
    <>
      <NavLink to="/" className="brand" aria-label="News Intelligence home" onClick={onNavigate}>
        <span className="brand-mark"><Activity size={21} /></span>
        {!collapsed && <span>News Intelligence</span>}
      </NavLink>
      <nav aria-label="Main navigation">
        {["Workspace", "Preferences"].map((group, index) => (
          <div className="nav-group" key={group}>
            {!collapsed && <p>{group}</p>}
            {(index === 0 ? sections.filter(({ path }) => path !== "/settings" && path !== "/admin")
              : sections.filter(({ path }) => path === "/settings" || path === "/admin")).map(({ path, label, icon: Icon }) => (
              <NavLink key={path} to={path} end={path === "/"} className="nav-link"
                title={collapsed ? label : undefined} aria-label={label} onClick={onNavigate}>
                <Icon size={18} aria-hidden="true" />
                {!collapsed && <span>{label}</span>}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
    </>
  )
}

export function DashboardShell() {
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const { theme, toggleTheme } = useTheme()
  const { pathname, search } = useLocation()
  const navigate = useNavigate()
  const navigationType = useNavigationType()
  useEffect(() => {
    if (navigationType !== "POP") window.scrollTo({ top: 0 })
  }, [pathname, navigationType])
  const routeQuery = pathname === "/search" ? (new URLSearchParams(search).get("q") ?? "").slice(0, 160) : ""
  const [searchText, setSearchText] = useState(routeQuery)
  useEffect(() => setSearchText(routeQuery), [pathname, routeQuery])
  const currentPath = pathname.replace(/\/+$/, "").toLowerCase() || "/"
  const title = sections.find((section) => section.path === currentPath)?.label ??
    (currentPath === "/search" ? "Search" : currentPath.startsWith("/articles/") ? "Article" : "Page not found")

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const query = searchText.trim()
    navigate(query ? `/search?${new URLSearchParams({ q: query, sort: "relevance" })}` : "/search")
  }

  useEffect(() => {
    document.title = `${title} | News Intelligence`
  }, [title])

  useEffect(() => {
    const desktop = matchMedia("(min-width: 768px)")
    function closeOnDesktop(event: MediaQueryListEvent) {
      if (event.matches) setMobileOpen(false)
    }
    desktop.addEventListener("change", closeOnDesktop)
    return () => desktop.removeEventListener("change", closeOnDesktop)
  }, [])

  const themeLabel = theme === "dark" ? "Switch to light theme" : "Switch to dark theme"
  const sidebarLabel = collapsed ? "Expand sidebar" : "Collapse sidebar"

  return (
    <div className="dashboard">
      <a href="#main" className="skip-link">Skip to content</a>
      <aside id="desktop-sidebar" className={`sidebar ${collapsed ? "collapsed" : ""}`}>
        <Sidebar collapsed={collapsed} />
      </aside>
      <div className="workspace">
        <header className="topbar">
          <div className="topbar-context topbar-navigation">
            <Dialog.Root open={mobileOpen} onOpenChange={setMobileOpen}>
              <Dialog.Trigger asChild>
                <Button className="mobile-toggle" variant="ghost" size="icon" aria-label="Open navigation">
                  <Menu />
                </Button>
              </Dialog.Trigger>
              <Dialog.Portal>
                <Dialog.Overlay className="drawer-overlay" />
                <Dialog.Content className="drawer" aria-describedby={undefined}>
                  <Dialog.Title className="sr-only">Navigation</Dialog.Title>
                  <Dialog.Close asChild>
                    <Button className="drawer-close" variant="ghost" size="icon" aria-label="Close navigation"><X /></Button>
                  </Dialog.Close>
                  <Sidebar onNavigate={() => setMobileOpen(false)} />
                </Dialog.Content>
              </Dialog.Portal>
            </Dialog.Root>
            <Button className="desktop-toggle" variant="ghost" size="icon" aria-label={sidebarLabel}
              title={sidebarLabel} aria-controls="desktop-sidebar" aria-expanded={!collapsed}
              onClick={() => setCollapsed(!collapsed)}>
              {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
            </Button>
            <span className="topbar-label">{title}</span>
          </div>
          <form className="global-search" role="search" aria-label="Global search" onSubmit={submitSearch}>
            <label className="sr-only" htmlFor="global-search">Search all news</label>
            <input id="global-search" type="search" maxLength={160} value={searchText}
              onChange={(event) => setSearchText(event.target.value)} placeholder="Search AI news…" />
            <button type="submit" aria-label="Search all news"><Search size={19} /></button>
            <VoiceNavigation />
          </form>
          <div className="topbar-context topbar-actions">
            <Button variant="outline" size="icon" aria-label={themeLabel} title={themeLabel} onClick={toggleTheme}>
              {theme === "dark" ? <Sun /> : <Moon />}
            </Button>
          </div>
        </header>
        <main id="main" className="main-content" tabIndex={-1}>
          <Suspense fallback={<p role="status">Loading workspace…</p>}><Outlet /></Suspense>
        </main>
      </div>
    </div>
  )
}


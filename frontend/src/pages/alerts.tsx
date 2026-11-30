import { useEffect, useState, type FormEvent } from "react"
import { Link, useSearchParams } from "react-router"
import { Button } from "@/components/ui/button"
import { StoryList } from "@/components/editorial-stories"
import { ownerData, ownerWrite, type OwnerPreferences, type Article } from "@/lib/api"
import { articlePath } from "@/lib/editorial"

type Alert = { article_id: string; matched_term: string; created_at: string; read_at: string | null
  articles: { title: string; source: string } }
const split = (value: string) => [...new Map(value.split(",").map(value => value.trim()).filter(Boolean)
  .map(value => [value.toLowerCase(), value])).values()]

function FollowCenter({ suggested }: { suggested: string }) {
  const [form, setForm] = useState<{ topics: string; companies: string; enabled: boolean }>()
  const [alerts, setAlerts] = useState<Alert[]>()
  const [personalized, setPersonalized] = useState<Article[]>()
  const [status, setStatus] = useState("")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      try {
        const [preferences, notices, feed] = await Promise.all([
          ownerData<OwnerPreferences>("/owner/preferences", controller.signal),
          ownerData<Alert[]>("/owner/alerts", controller.signal),
          ownerData<Article[]>("/intelligence/personalized", controller.signal).catch(() => undefined),
        ])
        if (controller.signal.aborted) return
        const companies = [...(preferences.companies ?? []), suggested].filter(Boolean)
        setForm({ topics: preferences.topics?.join(", ") ?? "", companies: split(companies.join(", ")).join(", "),
          enabled: preferences.news_alerts ?? false })
        setAlerts(notices)
        setPersonalized(feed)
      } catch {
        if (!controller.signal.aborted) setError("Could not load follows and alerts.")
      }
    })()
    return () => controller.abort()
  }, [suggested, revision])

  async function save(event: FormEvent) {
    event.preventDefault()
    if (!form || busy) return
    const topics = split(form.topics), companies = split(form.companies)
    if ([topics, companies].some(group => group.length > 12 || group.some(term => term.length < 2 || term.length > 48 || !/[\p{L}\p{N}]/u.test(term)))) {
      setError("Use up to 12 comma-separated names in each list, with 2–48 characters per name.")
      return
    }
    setBusy(true); setError(""); setStatus("")
    try {
      await ownerWrite("/owner/preferences", "PATCH", { topics, companies, news_alerts: form.enabled })
      setStatus("Follows saved.")
      setRevision(value => value + 1)
    } catch { setError("Could not save your follows.") } finally { setBusy(false) }
  }

  async function markRead(articleId: string) {
    const timestamp = new Date().toISOString()
    try {
      await ownerWrite(`/owner/alerts/${articleId}`, "PATCH")
      setAlerts(previous => previous?.map(alert => alert.article_id === articleId ? { ...alert, read_at: timestamp } : alert))
    } catch { setError("Could not mark this alert as read.") }
  }

  return <>
    {error && <p role="alert">{error} {!form && <Button variant="ghost" onClick={() => { setError(""); setRevision(value => value + 1) }}>Retry</Button>}</p>}
    {status && <p role="status">{status}</p>}
    <div className="intel-grid">
      <section className="editorial-panel">
        <h2>Follows and notification preferences</h2>
        {!form ? <p role="status">Loading preferences…</p> : <form className="account-form" onSubmit={save}>
          <label>Topics<input value={form.topics} maxLength={500} onChange={e => setForm({ ...form, topics: e.target.value })} placeholder="AI agents, model safety" /></label>
          <label>Companies<input value={form.companies} maxLength={500} onChange={e => setForm({ ...form, companies: e.target.value })} placeholder="OpenAI, Anthropic" /></label>
          <p className="editorial-muted">Separate follows with commas.</p>
          <label className="account-checkbox"><input type="checkbox" checked={form.enabled} onChange={e => setForm({ ...form, enabled: e.target.checked })} /> Notify me in the app</label>
          <Button disabled={busy}>Save follows</Button>
        </form>}
      </section>
      <section className="editorial-panel">
        <h2>In-app notifications</h2>
        {!alerts ? <p role="status">Loading notifications…</p> : !alerts.length ? <p>No new matching developments have been collected.</p> :
          <ul className="editorial-list">{alerts.map(alert => <li key={alert.article_id}>
            <Link to={articlePath(alert.article_id)}>{alert.articles.title}</Link>
            <p>{alert.articles.source} · Matched {alert.matched_term} · {new Date(alert.created_at).toLocaleString()}</p>
            {!alert.read_at && <Button variant="outline" type="button" onClick={() => void markRead(alert.article_id)}>Mark as read</Button>}
          </li>)}</ul>}
      </section>
    </div>
    <section className="editorial-panel dashboard-section">
      <h2>News for you</h2>
      <p className="editorial-muted intel-description">Recent stories matching your followed topics and companies.</p>
      {personalized?.length ? <StoryList articles={personalized} /> : <p>{personalized ? "No articles match your follows yet." : "Personalized news is unavailable."}</p>}
    </section>
  </>
}

export function AlertsPage() {
  const [params] = useSearchParams()
  const suggested = (params.get("company") ?? "").trim().slice(0, 48)
  return <><header className="briefing-header"><h1>Alerts</h1><p>Follow developments and control your notifications.</p></header>
    <FollowCenter key={suggested} suggested={suggested} /></>
}


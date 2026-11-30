import { useState, type FormEvent } from "react"
import { Link } from "react-router"
import { Activity, Cpu, Radar, ShieldAlert } from "lucide-react"
import { Button } from "@/components/ui/button"
import { articlePath, formatPublication } from "@/lib/editorial"
import { usePublicData } from "@/lib/public-data"

export type Story = { id: string; title: string; source: string; published_at: string | null }
type Tracking = { companies: Record<string, Story[]>; models: Record<string, Story[]>; incidents: Story[] }
type CVE = {
  id: string; description: string; published: string | null; url: string; known_exploited: boolean
  rating: { score: number; severity: string | null; source: string | null; version: string | null } | null
  systems: string[]; advisories: string[]; mitigation: string
}
type Vulnerabilities = {
  items: CVE[]; kev: { cve: string; product: string; vendor: string; description: string; action: string; date: string; due: string; url: string }[]
  nvd_status: string; cisa_status: string
}

export function HeadlineList({ items }: { items: Story[] }) {
  return <ul className="editorial-list">{items.map(story => <li key={story.id}>
    <Link to={articlePath(story.id)}>{story.title}</Link>
    <p>{story.source}{story.published_at && <> · {formatPublication(story.published_at)}</>}</p>
  </li>)}</ul>
}

export function Lookup({ label, value, change, submit, maxLength = 80 }: {
  label: string; value: string; change: (value: string) => void; submit: () => void; maxLength?: number
}) {
  function search(event: FormEvent) { event.preventDefault(); submit() }
  return <form className="news-search lookup-form" onSubmit={search}>
    <input aria-label={label} placeholder={label} value={value} maxLength={maxLength} onChange={event => change(event.target.value)} />
    <Button type="submit">Search</Button>
  </form>
}

const sourceStatus: Record<string, string> = {
  available: "Available", stale: "Cached results", unavailable: "Temporarily unavailable", rate_limited: "Request limit reached",
}

export function SecurityDesk() {
  const [draft, setDraft] = useState("AI model")
  const [query, setQuery] = useState("AI model")
  const { data, loading } = usePublicData<Vulnerabilities>(`/intelligence/vulnerabilities?${new URLSearchParams({ q: query })}`)
  const tracking = usePublicData<Tracking>("/intelligence/tracking")
  return <div className="intel-grid">
    <section className="editorial-panel intel-wide">
      <div className="editorial-panel-heading"><Radar size={20} /><h2>AI threat radar</h2></div>
      <Lookup label="CVE ID or vulnerability keywords" value={draft} change={setDraft} submit={() => setQuery(draft.trim() || "AI model")} />
      {loading ? <p role="status">Loading vulnerability records…</p> :
        !data ? <p role="alert">Vulnerability sources could not be reached.</p> : <>
          <div className="intel-counts">
            <div><strong>{data.nvd_status === "available" || data.nvd_status === "stale" ? data.items.length : "—"}</strong><span>NVD results shown</span></div>
            <div><strong>{data.nvd_status === "available" || data.nvd_status === "stale" ? data.items.filter(item => (item.rating?.score ?? 0) >= 9).length : "—"}</strong><span>CVSS 9+ in results</span></div>
            <div><strong>{data.cisa_status === "available" || data.cisa_status === "stale" ? data.kev.length : "—"}</strong><span>Relevant KEV entries shown</span></div>
          </div>
          <p className="editorial-muted">NVD: {sourceStatus[data.nvd_status]} · CISA: {sourceStatus[data.cisa_status]}</p>
          <div className="intel-records">{data.items.map(cve => <details key={cve.id}>
            <summary>{cve.id}{cve.rating && <span className="news-category">{cve.rating.severity ?? "CVSS"} {cve.rating.score}</span>}
              {cve.known_exploited && <span className="news-category ai-security">CISA KEV</span>}</summary>
            <p>{cve.description}</p>
            {cve.rating && <p className="editorial-muted">CVSS {cve.rating.version ?? ""} · {cve.rating.source ?? "Published score"}</p>}
            {cve.systems.length > 0 && <p><strong>Affected systems</strong> {cve.systems.join("; ")}</p>}
            {cve.mitigation && <p><strong>Documented action</strong> {cve.mitigation}</p>}
            <a className="editorial-link" href={cve.url} target="_blank" rel="noopener noreferrer">NVD record</a>
            {cve.advisories.map((url, index) => <a className="editorial-link intel-link" key={url} href={url} target="_blank" rel="noopener noreferrer">Advisory {index + 1}</a>)}
          </details>)}</div>
          {!data.items.length && (data.nvd_status === "available" || data.nvd_status === "stale") && <p>No matching NVD records.</p>}
        </>}
    </section>
    <section className="editorial-panel">
      <div className="editorial-panel-heading"><ShieldAlert size={18} /><h2>CISA known exploited vulnerabilities</h2></div>
      {data?.kev.length ? <div className="intel-records">{data.kev.map(item => <details key={item.cve}>
        <summary>{item.cve} · {item.vendor} {item.product}</summary>
        <p>{item.description}</p>{item.action && <p><strong>Required action</strong> {item.action}</p>}
        {item.due && <p className="editorial-muted">CISA due date {item.due}</p>}
        <a className="editorial-link" href={item.url} target="_blank" rel="noopener noreferrer">CISA catalog</a>
      </details>)}</div> : <p className="editorial-muted">{loading ? "Loading catalog…" :
        data && ["available", "stale"].includes(data.cisa_status) ? "No matching AI entries in the current catalog." : "Catalog is unavailable."}</p>}
    </section>
    <section className="editorial-panel">
      <div className="editorial-panel-heading"><Activity size={18} /><h2>Reported security incidents</h2></div>
      <p className="editorial-muted intel-description">Publisher reports selected from recent security headlines.</p>
      {tracking.data?.incidents.length ? <HeadlineList items={tracking.data.incidents.slice(0, 8)} />
        : <p>{tracking.loading ? "Loading incident reports…" : tracking.data ? "No matching reports in the latest security stories." : "Reports unavailable."}</p>}
    </section>
  </div>
}

export function TechnologyDesk() {
  const { data, loading } = usePublicData<Tracking>("/intelligence/tracking")
  const groups = [["Company tracker", data?.companies, true], ["Model tracker", data?.models, false]] as const
  return <div className="intel-grid">{groups.map(([label, items, company]) => <section className="editorial-panel" key={label}>
    <div className="editorial-panel-heading"><Cpu size={18} /><h2>{label}</h2></div>
    {loading ? <p role="status">Loading recent coverage…</p> : !data ? <p role="alert">Recent coverage unavailable.</p> :
      items && Object.keys(items).length > 0 ? <div className="intel-records">{Object.entries(items)
        .sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0])).slice(0, 12).map(([name, stories]) =>
          <details key={name}><summary>{name} <span className="news-category">{stories.length} recent mentions</span></summary>
            <HeadlineList items={stories.slice(0, 4)} />
            {company && <Link className="editorial-link" to={`/alerts?${new URLSearchParams({ company: name })}`}>Follow {name}</Link>}
          </details>)}</div> : <p>No matching entities in recent technology stories.</p>}
  </section>)}</div>
}


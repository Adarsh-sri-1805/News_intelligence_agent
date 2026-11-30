import { useEffect, useState, type FormEvent } from "react"
import { Link } from "react-router"
import { ReadAloud } from "@/components/voice"
import { Button } from "@/components/ui/button"
import { localFetch, ownerData, ownerWrite, type OwnerPreferences, type Article } from "@/lib/api"
import { articlePath, formatPublication } from "@/lib/editorial"

type Edition = { edition: string; generated_at: string; personalized: boolean; articles: Article[] }

function Briefing() {
  const [data, setData] = useState<Edition>()
  const [length, setLength] = useState(5)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    void Promise.all([
      localFetch("/intelligence/briefing", { method: "POST", signal: controller.signal }).then(response => response.json()),
      ownerData<OwnerPreferences>("/owner/preferences", controller.signal),
    ]).then(([edition, prefs]) => {
      if (controller.signal.aborted) return
      setLength(prefs.briefing_length ?? 5)
      setData(edition)
    }).catch(() => { if (!controller.signal.aborted) setError("Could not load your daily briefing.") })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [revision])

  async function save(event: FormEvent) {
    event.preventDefault()
    if (saving) return
    setSaving(true)
    setError("")
    try {
      await ownerWrite("/owner/preferences", "PATCH", { briefing_length: length })
      setRevision(value => value + 1)
    } catch { setError("Could not save your briefing length.") } finally { setSaving(false) }
  }

  return <div className="editorial-panel">
    <form className="briefing-length" onSubmit={save}>
      <label htmlFor="briefing-length">Briefing length</label>
      <select id="briefing-length" value={length} disabled={loading || saving} onChange={e => setLength(Number(e.target.value))}>
        {[3, 5, 8].map(value => <option value={value} key={value}>Up to {value} stories</option>)}
      </select>
      <Button variant="outline" type="submit" disabled={loading || saving}>Save length</Button>
    </form>
    {error && <p role="alert">{error} <Button variant="ghost" onClick={() => { setError(""); setRevision(value => value + 1) }}>Retry</Button></p>}
    {loading ? <p role="status">Preparing your briefing…</p> : data && <>
      <h2>{formatPublication(data.edition)} edition</h2>
      <p className="editorial-muted">{data.personalized ? "Selected from your followed topics and companies." : "Recent collected stories. Follow topics to personalize future briefings."} <Link className="editorial-link" to="/alerts">Manage follows</Link></p>
      {data.articles.length ? <>
        <ReadAloud key={data.generated_at} excerpt={data.articles.map(article => `${article.title}. Reported by ${article.source}. ${article.description}`).join("\n\n")} />
        <ul className="editorial-list">{data.articles.map(article => <li key={article.id}>
          <Link to={articlePath(article.id)}>{article.title}</Link><p>{article.source}</p>
          {article.description && <div>{article.description}</div>}
        </li>)}</ul>
      </> : <p>No recent stories match this edition.</p>}
    </>}
  </div>
}

export function BriefingPage() {
  return <><header className="briefing-header"><h1>Daily briefing</h1><p>A short edition you can read or listen to.</p></header>
    <Briefing /></>
}


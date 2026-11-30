import { useEffect, useState } from "react"
import { Link } from "react-router"
import { Lookup } from "@/components/intelligence"
import { Button } from "@/components/ui/button"
import { fetchNews, type Article } from "@/lib/api"
import { usePublicData } from "@/lib/public-data"

type Paper = { title: string; url: string; summary: string; published: string | null; authors: string[] }

export function ResearchPage() {
  const [draft, setDraft] = useState("")
  const [q, setQuery] = useState("")
  const [stories, setStories] = useState<Article[]>()
  const [storiesUnavailable, setStoriesUnavailable] = useState(false)
  const [first, setFirst] = useState("")
  const [second, setSecond] = useState("")
  const { data, loading } = usePublicData<{ items: Paper[]; status: string }>(`/intelligence/papers?${new URLSearchParams({ q })}`)
  useEffect(() => {
    const controller = new AbortController()
    fetchNews("page_size=40", controller.signal).then(data => {
      if (!controller.signal.aborted) setStories(data.items)
    }).catch(() => { if (!controller.signal.aborted) setStoriesUnavailable(true) })
    return () => controller.abort()
  }, [])
  const params = new URLSearchParams({ q: "Compare these stories. Where do they agree, differ, and leave open questions?" })
  if (first) params.append("article", first)
  if (second) params.append("article", second)
  return <>
    <header className="briefing-header"><h1>Research</h1><p>Explore AI papers and compare published coverage.</p></header>
    <section className="editorial-panel">
      <h2>Compare news sources</h2>
      {storiesUnavailable ? <p role="alert">Collected stories are unavailable.</p> : !stories ? <p role="status">Loading stories…</p> : stories.length < 2 ? <p>Comparison needs at least two collected stories.</p> : <div className="comparison-fields">
        <label>First story<select value={first} onChange={e => setFirst(e.target.value)}><option value="">Choose a story</option>{stories.map(a => <option key={a.id} value={a.id} disabled={a.id === second}>{a.title} · {a.source}</option>)}</select></label>
        <label>Second story<select value={second} onChange={e => setSecond(e.target.value)}><option value="">Choose a story</option>{stories.map(a => <option key={a.id} value={a.id} disabled={a.id === first}>{a.title} · {a.source}</option>)}</select></label>
        {first && second && <Button asChild><Link to={`/ai-assistant?${params}`}>Compare in AI Assistant</Link></Button>}
      </div>}
    </section>
    <section className="editorial-panel dashboard-section">
      <h2>arXiv paper explorer</h2>
      <Lookup label="Search AI papers" value={draft} change={setDraft} submit={() => setQuery(draft.trim())} maxLength={100} />
      {loading ? <p role="status">Loading papers…</p> : !data || !["available", "stale"].includes(data.status) ? <p role="status">arXiv is unavailable or the request limit has been reached.</p> : <>
        {data.status === "stale" && <p className="editorial-muted">Showing cached arXiv results.</p>}
        {data.items.length ? <div className="intel-records">{data.items.map(paper => <details key={paper.url}>
          <summary>{paper.title}</summary>
          <p className="editorial-muted">{paper.authors.join(", ")}{paper.published && <> · {paper.published.slice(0, 10)}</>}</p>
          <p>{paper.summary}</p><a className="editorial-link" href={paper.url} target="_blank" rel="noopener noreferrer">Read arXiv preprint</a>
        </details>)}</div> : <p>No matching papers.</p>}
      </>}
    </section>
  </>
}


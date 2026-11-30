import { useEffect, useState } from "react"
import { Bookmark, CalendarDays, Cpu, Flame, Shield } from "lucide-react"
import { Link } from "react-router"
import { ApiStatus } from "@/components/api-status"
import { StoryCategory, StoryImage, StoryList } from "@/components/editorial-stories"
import { NewsFeed } from "@/components/news-feed"
import { Button } from "@/components/ui/button"
import { fetchNews, ownerData, type NewsPage } from "@/lib/api"
import { articlePath, formatPublication, trendingTopics } from "@/lib/editorial"
import { bookmarksChanged } from "@/lib/library"

type Saved = { article_id: string; articles: { title: string; source: string } }

function RecentSaves() {
  const [result, setResult] = useState<{ entries?: Saved[] }>()
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const reload = () => setRevision((value) => value + 1)
    window.addEventListener(bookmarksChanged, reload)
    return () => window.removeEventListener(bookmarksChanged, reload)
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      try {
        const data = await ownerData<Saved[]>("/owner/library/bookmarks?limit=3", controller.signal)
        if (!controller.signal.aborted) setResult({ entries: data })
      } catch {
        if (!controller.signal.aborted) setResult({})
      }
    })()
    return () => controller.abort()
  }, [revision])

  return (
    <section className="editorial-panel">
      <div className="editorial-panel-heading"><Bookmark size={17} /><h2>Recently saved</h2></div>
      {!result ? <p role="status">Loading saved stories?</p> :
        !result.entries ? <p role="alert">Could not load saved stories.</p> :
        result.entries.length ? <ul className="editorial-list">{result.entries.map(({ article_id, articles }) => (
          <li key={article_id}><Link to={articlePath(article_id)}>{articles.title}</Link><p>{articles.source}</p></li>
        ))}</ul> : <p className="editorial-muted">Bookmarks you add will appear here.</p>}
      <Link className="editorial-link" to="/library">View library</Link>
    </section>
  )
}

type Briefing = { recent?: NewsPage; technology?: NewsPage; security?: NewsPage; daily?: NewsPage }

export function Home() {
  const [result, setResult] = useState<Briefing>()
  const [revision, setRevision] = useState(0)
  const day = new Date().toISOString().slice(0, 10)

  useEffect(() => {
    const controller = new AbortController()
    const requests = [
      fetchNews("page_size=50", controller.signal),
      fetchNews("category=ai-technology&sort=importance&page_size=3", controller.signal),
      fetchNews("category=ai-security&sort=importance&page_size=3", controller.signal),
      fetchNews(new URLSearchParams({ from_date: day, to_date: day, page_size: "1" }).toString(), controller.signal),
    ]
    void Promise.allSettled(requests).then(([recent, technology, security, daily]) => {
      if (controller.signal.aborted) return
      const value = (entry: PromiseSettledResult<NewsPage>) => entry.status === "fulfilled" ? entry.value : undefined
      setResult({ recent: value(recent), technology: value(technology), security: value(security), daily: value(daily) })
    })
    return () => controller.abort()
  }, [day, revision])

  const recent = result?.recent?.items ?? []
  const rankings = result?.recent?.analyses ?? {}
  const featured = [...recent].sort((a, b) => (rankings[b.id]?.importance ?? -1) - (rankings[a.id]?.importance ?? -1))[0]
  const topics = trendingTopics(recent, rankings)

  return (
    <>
      <header className="briefing-header">
        <p className="briefing-date"><CalendarDays size={15} />{formatPublication(day)}</p>
        <h1>The AI Briefing</h1>
        <p>Follow the stories shaping AI technology and security.</p>
      </header>

      {!result ? (
        <div className="briefing-grid" aria-busy="true">
          <p className="sr-only" role="status">Loading briefing</p>
          <div aria-hidden="true" className="news-card news-skeleton briefing-skeleton"><i /><i /><i /></div>
          <div aria-hidden="true" className="news-card news-skeleton briefing-skeleton"><i /><i /><i /></div>
        </div>
      ) : (
        <>
          <div className="briefing-grid">
            {featured ? (
              <article className="featured-story">
                <StoryImage key={featured.id} article={featured} eager />
                <div className="featured-content">
                  <p className="featured-label">Featured story</p>
                  <StoryCategory article={featured} />
                  <h2><Link to={articlePath(featured.id)}>{featured.title}</Link></h2>
                  {(rankings[featured.id]?.summary || featured.description) && <p className="featured-excerpt">{rankings[featured.id]?.summary || featured.description}</p>}
                  <p className="featured-source">{featured.source}{featured.published_at && <> · <time dateTime={featured.published_at}>{formatPublication(featured.published_at)}</time></>}</p>
                </div>
              </article>
            ) : (
              <section className="editorial-panel featured-empty">
                <h2>Featured story</h2>
                <p>{result.recent ? "A story will appear once news is collected." : "The briefing could not be loaded."}</p>
                {!result.recent && <Button variant="outline" onClick={() => { setResult(undefined); setRevision(revision + 1) }}>Retry briefing</Button>}
              </section>
            )}
            <div className="briefing-rail">
              <section className="editorial-panel">
                <div className="editorial-panel-heading"><CalendarDays size={17} /><h2>Daily overview</h2></div>
                {result.daily ? <>
                  <p className="daily-count">{result.daily.total}</p>
                  <p className="editorial-muted">Collected stories published today (UTC)</p>
                  <Link className="editorial-link" to="/briefing">Open daily briefing</Link>
                  {result.daily.total > 0 && <Link className="editorial-link" to={`/search?from_date=${day}&to_date=${day}`}>Browse today’s stories</Link>}
                </> : <p className="editorial-muted">Today’s total is unavailable.</p>}
              </section>
              <section className="editorial-panel">
                <div className="editorial-panel-heading"><Flame size={17} /><h2>Trending topics</h2></div>
                {topics.length ? <>
                  <ul className="trend-list">{topics.map(({ label, count }) => (
                    <li key={label}><Link to={`/search?${new URLSearchParams({ q: label, sort: "relevance" })}`}>
                      <span>{label}</span><span aria-label={`${count} stories`}>{count}</span>
                    </Link></li>
                  ))}</ul>
                  <p className="editorial-muted">Across the latest {recent.length} collected stories</p>
                </> : <p className="editorial-muted">No recurring topics in the latest stories yet.</p>}
              </section>
            </div>
          </div>

          <div className="briefing-topics">
            <section className="editorial-panel">
              <div className="editorial-panel-heading"><Cpu size={17} /><h2>Top AI Technology</h2></div>
              {result.technology ? <StoryList articles={result.technology.items} /> : <p className="editorial-muted">Technology stories are unavailable.</p>}
              <Link className="editorial-link" to="/ai-technology">All technology stories</Link>
            </section>
            <section className="editorial-panel">
              <div className="editorial-panel-heading security-heading"><Shield size={17} /><h2>Top AI Security</h2></div>
              {result.security ? <StoryList articles={result.security.items} /> : <p className="editorial-muted">Security stories are unavailable.</p>}
              <Link className="editorial-link" to="/ai-security">All security stories</Link>
            </section>
            <RecentSaves />
          </div>
        </>
      )}
      <NewsFeed heading="Latest news" />
      <section className="dashboard-section home-status" aria-labelledby="status-heading">
        <h2 id="status-heading">System status</h2>
        <ApiStatus />
      </section>
    </>
  )
}

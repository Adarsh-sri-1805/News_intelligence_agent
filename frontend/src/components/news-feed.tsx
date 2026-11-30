import { useEffect, useState, type FormEvent } from "react"
import { Newspaper, Search, SlidersHorizontal } from "lucide-react"
import { Link, useSearchParams } from "react-router"
import { Button } from "@/components/ui/button"
import { ArticleAnalysisPanel } from "@/components/article-analysis"
import { BookmarkToggle } from "@/components/bookmark-toggle"
import { StoryCategory, StoryImage } from "@/components/editorial-stories"
import { fetchNews, fetchNewsSources, type Article, type ArticleAnalysis, type Category, type NewsPage, type NewsSource } from "@/lib/api"
import { articlePath, formatPublication } from "@/lib/editorial"
import { bookmarkStatus, recordRead } from "@/lib/library"

function ArticleCard({ article, analysis, saved, onChange }: {
  article: Article
  analysis?: ArticleAnalysis
  saved?: boolean
  onChange: (saved: boolean) => void
}) {
  const [error, setError] = useState("")

  return (
    <article className="news-card">
      <StoryImage article={article} />
      <div className="news-card-body">
        <div className="news-meta">
          <StoryCategory article={article} />
          {article.published_at && <time dateTime={article.published_at}>{formatPublication(article.published_at)}</time>}
        </div>
        <h3><Link to={articlePath(article.id)}>{article.title}</Link></h3>
        {article.description && <p>{article.description}</p>}
        <ArticleAnalysisPanel articleId={article.id} analysis={analysis} />
        <div className="news-card-actions">
          <a className="publisher-link" href={article.original_url} target="_blank" rel="noopener noreferrer"
            onClick={() => { void recordRead(article.id).catch(() => setError("Could not record this visit.")) }}>
            Read at {article.source}
          </a>
          <BookmarkToggle articleId={article.id} saved={saved} onChange={onChange} />
        </div>
        {error && <p role="alert">{error}</p>}
      </div>
    </article>
  )
}

function ArticleResults({ articles, analyses }: {
  articles: Article[]
  analyses?: Record<string, ArticleAnalysis>
}) {
  const [bookmarks, setBookmarks] = useState<Set<string>>()
  const [error, setError] = useState(false)
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      try {
        const data = await bookmarkStatus(articles.map(({ id }) => id), controller.signal)
        if (!controller.signal.aborted) setBookmarks(new Set(data))
      } catch {
        if (!controller.signal.aborted) setError(true)
      }
    })()
    return () => controller.abort()
  }, [articles, retry])

  return (
    <>
      {error && <p role="alert">Could not load bookmarks. <Button variant="outline" onClick={() => {
        setError(false)
        setRetry((value) => value + 1)
      }}>Retry</Button></p>}
      <div className="news-grid">
        {articles.map((article) => (
          <ArticleCard key={article.id} article={article} analysis={analyses?.[article.id]}
            saved={bookmarks?.has(article.id)}
            onChange={(saved) => setBookmarks((current) => {
              const next = new Set(current)
              if (saved) next.add(article.id)
              else next.delete(article.id)
              return next
            })} />
        ))}
      </div>
    </>
  )
}

export function NewsFeed({ fixedCategory, heading = "Collected news", globalResults = false }: {
  fixedCategory?: Category
  heading?: string
  globalResults?: boolean
}) {
  const [params, setParams] = useSearchParams()
  const query = (params.get("q") ?? "").slice(0, 160)
  const [draft, setDraft] = useState(query)
  useEffect(() => setDraft(query), [query])
  const selectedCategory = params.get("category")
  const category = fixedCategory ?? (selectedCategory === "ai-security" || selectedCategory === "ai-technology" ? selectedCategory : "")
  const requestedSort = params.get("sort")
  const sort = requestedSort === "oldest" || requestedSort === "relevance" ? requestedSort : "newest"
  const source = params.get("source") ?? ""
  const from = params.get("from_date") ?? ""
  const to = params.get("to_date") ?? ""
  const importance = params.get("importance") ?? ""
  const invalidDates = Boolean(from && to && from > to)
  const [sources, setSources] = useState<NewsSource[]>()
  const requestedPage = Number(params.get("page"))
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 && requestedPage <= 1_000_000 ? requestedPage : 1
  const [retry, setRetry] = useState(0)
  const requestQuery = new URLSearchParams({ sort, page: String(page) })
  for (const [key, value] of Object.entries({ q: query, category, source, from_date: from, to_date: to, importance })) {
    if (value) requestQuery.set(key, value)
  }
  const request = requestQuery.toString()
  const requestId = `${request}:${retry}`
  const [result, setResult] = useState<{ id: string; data?: NewsPage }>()

  useEffect(() => {
    const controller = new AbortController()
    fetchNewsSources(controller.signal).then((data) => {
      if (!controller.signal.aborted) setSources(data)
    }).catch(() => {
      if (!controller.signal.aborted) setSources([])
    })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (invalidDates) return
    const controller = new AbortController()
    fetchNews(request, controller.signal)
      .then((data) => { if (!controller.signal.aborted) setResult({ id: requestId, data }) })
      .catch(() => { if (!controller.signal.aborted) setResult({ id: requestId }) })
    return () => controller.abort()
  }, [invalidDates, request, requestId])

  function updateFilter(key: string, value: string) {
    setParams((previous) => {
      const next = new URLSearchParams(previous)
      if (value) next.set(key, value)
      else next.delete(key)
      if (key !== "page") next.delete("page")
      return next
    })
  }

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    updateFilter("q", draft.trim())
  }

  const loading = !invalidDates && result?.id !== requestId
  const data = result?.id === requestId ? result.data : undefined
  const feedsUnavailable = data && data.checked_sources > 0 && data.failed_sources === data.checked_sources
  const pageCount = data ? Math.ceil(data.total / data.page_size) : 0

  return (
    <section className="dashboard-section" aria-labelledby="news-heading">
      <div className="feed-heading"><h2 id="news-heading">{heading}</h2><SlidersHorizontal size={17} aria-hidden="true" /></div>
      <div className="news-controls">
        {!globalResults && (
          <form className="news-search" onSubmit={search} role="search" aria-label="Search this feed">
            <label className="sr-only" htmlFor="news-search">Search this feed</label>
            <input id="news-search" type="search" maxLength={160} value={draft}
              placeholder="Search this feed" onChange={(event) => setDraft(event.target.value)} />
            <Button type="submit"><Search />Search</Button>
          </form>
        )}
        {!fixedCategory && (
          <label className="news-filter">
            <span>Category</span>
            <select aria-label="Category" value={category} onChange={(event) => updateFilter("category", event.target.value)}>
              <option value="">All topics</option>
              <option value="ai-technology">AI Technology</option>
              <option value="ai-security">AI Security</option>
            </select>
          </label>
        )}
        <label className="news-filter">
          <span>Source</span>
          <select aria-label="Source" value={source} onChange={(event) => updateFilter("source", event.target.value)}>
            <option value="">All sources</option>
            {source && !sources?.some((entry) => entry.source.id === source) && <option value={source}>{source}</option>}
            {sources?.map(({ source }) => <option key={source.id} value={source.id}>{source.name}</option>)}
          </select>
        </label>
        <label className="news-filter">
          <span>From (UTC)</span>
          <input aria-label="From (UTC)" type="date" value={from} onChange={(event) => updateFilter("from_date", event.target.value)} />
        </label>
        <label className="news-filter">
          <span>Through (UTC)</span>
          <input aria-label="Through (UTC)" type="date" value={to} onChange={(event) => updateFilter("to_date", event.target.value)} />
        </label>
        <label className="news-filter">
          <span>Importance</span>
          <select aria-label="Importance" value={importance} onChange={(event) => updateFilter("importance", event.target.value)}>
            <option value="">Any score</option>
            <option value="60">60 or higher</option>
            <option value="80">80 or higher</option>
            <option value="90">90 or higher</option>
          </select>
        </label>
        <label className="news-filter">
          <span>Sort</span>
          <select aria-label="Sort" value={sort} onChange={(event) => updateFilter("sort", event.target.value)}>
            <option value="newest">Newest first</option>
            <option value="relevance">Most relevant</option>
            <option value="oldest">Oldest first</option>
          </select>
        </label>
        {(source || from || to || importance || (!fixedCategory && category)) && (
          <Button type="button" variant="ghost" onClick={() => setParams(new URLSearchParams(query ? { q: query, sort } : { sort }))}>
            Clear filters
          </Button>
        )}
      </div>
      <div aria-busy={loading}>
        {invalidDates ? <p role="alert">The start date must be on or before the end date.</p> : loading ? (
          <>
            <p className="sr-only" role="status">Loading news</p>
            <div className="news-grid" aria-hidden="true">
              {[0, 1, 2].map((item) => <div key={item} className="news-card news-skeleton"><i /><i /><i /></div>)}
            </div>
          </>
        ) : !data || (feedsUnavailable && data.total === 0) ? (
          <div className="empty-state" role="alert">
            <h3>{data ? "News sources are unavailable" : "Could not load news"}</h3>
            <Button type="button" variant="outline" onClick={() => setRetry((value) => value + 1)}>Retry</Button>
          </div>
        ) : (
          <>
            {data.failed_sources > 0 && <p className="news-notice" role="status">
              {data.failed_sources} of {data.checked_sources} feeds could not be reached or read. Results may include cached articles.
            </p>}
            {data.items.length === 0 ? (
              <div className="empty-state">
                <span className="tile-icon"><Newspaper size={22} /></span>
                <h3>{page > 1 ? "No articles on this page" : "No matching articles"}</h3>
                <p>{page > 1 ? "Return to the first page to browse available results." : "Try a different search or filter."}</p>
                {page > 1 && <Button variant="outline" onClick={() => updateFilter("page", "1")}>First page</Button>}
              </div>
            ) : (
              <>
                <p className="news-count" role="status">{data.total} {data.total === 1 ? "article" : "articles"}</p>
                <ArticleResults key={requestId} articles={data.items} analyses={data.analyses} />
                {pageCount > 1 && (
                  <nav className="news-pagination" aria-label="News pages">
                    <Button variant="outline" disabled={page === 1} onClick={() => updateFilter("page", String(page - 1))}>Previous</Button>
                    <span>Page {page} of {pageCount}</span>
                    <Button variant="outline" disabled={page >= pageCount} onClick={() => updateFilter("page", String(page + 1))}>Next</Button>
                  </nav>
                )}
              </>
            )}
          </>
        )}
      </div>
    </section>
  )
}

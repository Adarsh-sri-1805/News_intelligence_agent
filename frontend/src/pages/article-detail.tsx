import { useEffect, useRef, useState } from "react"
import { ExternalLink, Share2 } from "lucide-react"
import { Link, useParams } from "react-router"
import { ArticleAnalysisPanel } from "@/components/article-analysis"
import { ArticleBookmark } from "@/components/bookmark-toggle"
import { StoryCategory, StoryImage, StoryList } from "@/components/editorial-stories"
import { Button } from "@/components/ui/button"
import { ReadAloud } from "@/components/voice"
import { fetchArticle, fetchNews, type Article, type ArticleDetail } from "@/lib/api"
import { articlePath, categoryLabels, formatPublication, relatedStories } from "@/lib/editorial"
import { recordRead } from "@/lib/library"

function ShareStory({ article }: { article: Article }) {
  const [status, setStatus] = useState("")
  const [manual, setManual] = useState(false)
  const url = new URL(articlePath(article.id), window.location.origin).href

  async function share() {
    setStatus("")
    setManual(false)
    if (navigator.share) {
      try {
        await navigator.share({ title: article.title, url })
        return
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") return
      }
    }
    try {
      if (navigator.clipboard) {
        await navigator.clipboard.writeText(url)
        setStatus("Article link copied.")
        return
      }
      setManual(true)
    } catch {
      setManual(true)
    }
  }

  return (
    <>
      <Button type="button" variant="outline" onClick={() => void share()}><Share2 />Share</Button>
      {status && <span className="editorial-muted" role="status">{status}</span>}
      {manual && <label className="share-field">Copy article link<input readOnly value={url} onFocus={(event) => event.currentTarget.select()} /></label>}
    </>
  )
}

function StoryDetail({ article }: { article: ArticleDetail }) {
  const recorded = useRef(false)
  const heading = useRef<HTMLHeadingElement>(null)
  const [related, setRelated] = useState<{ items?: Article[] }>()
  useEffect(() => {
    heading.current?.focus({ preventScroll: true })
    document.title = `${article.title} | News Intelligence`
  }, [article.title])

  useEffect(() => {
    if (!recorded.current) {
      recorded.current = true
      void recordRead(article.id).catch(() => undefined)
    }
  }, [article.id])

  useEffect(() => {
    const controller = new AbortController()
    fetchNews(`category=${article.category}&page_size=20`, controller.signal).then((result) => {
      if (!controller.signal.aborted) setRelated({ items: relatedStories(article, result.items) })
    }).catch(() => { if (!controller.signal.aborted) setRelated({}) })
    return () => controller.abort()
  }, [article])

  return (
    <div className="detail-page">
      <nav className="story-breadcrumb" aria-label="Breadcrumb">
        <Link to="/">Home</Link><span aria-hidden="true">/</span>
        <Link to={`/${article.category}`}>{categoryLabels[article.category]}</Link>
      </nav>
      <article className="detail-story">
        <header>
          <StoryCategory article={article} />
          <h1 tabIndex={-1} ref={heading}>{article.title}</h1>
          <p className="detail-byline">{article.source}{article.published_at && <> · <time dateTime={article.published_at}>{formatPublication(article.published_at)}</time></>}</p>
          <div className="detail-actions">
            <Button asChild><a href={article.original_url} target="_blank" rel="noopener noreferrer"><ExternalLink />Read at {article.source}</a></Button>
            <ArticleBookmark articleId={article.id} />
            <ShareStory article={article} />
          </div>
        </header>
        {article.image_url && <StoryImage article={article} eager />}
        <div className="detail-body">
          {article.description && <p className="detail-description">{article.description}</p>}
          <ReadAloud excerpt={article.description} summary={article.analysis?.summary ?? undefined} />
          <ArticleAnalysisPanel articleId={article.id} analysis={article.analysis ?? undefined} explanations={article.explanations} />
        </div>
      </article>
      <section className="editorial-panel related-panel">
        <h2>Related articles</h2>
        {!related ? <p className="editorial-muted" role="status">Loading related stories…</p> :
          related.items ? <StoryList articles={related.items} /> : <p className="editorial-muted">Related stories are unavailable.</p>}
      </section>
    </div>
  )
}

export function ArticleDetailPage() {
  const { id = "" } = useParams()
  const [revision, setRevision] = useState(0)
  const [result, setResult] = useState<{ key: string; article?: ArticleDetail | null }>()
  const requestKey = `${id}:${revision}`

  useEffect(() => {
    const controller = new AbortController()
    if (!/^[a-f0-9]{32}$/.test(id)) {
      setResult({ key: requestKey, article: null })
      return
    }
    fetchArticle(id, controller.signal)
      .then((article) => { if (!controller.signal.aborted) setResult({ key: requestKey, article }) })
      .catch(() => { if (!controller.signal.aborted) setResult({ key: requestKey }) })
    return () => controller.abort()
  }, [id, requestKey])

  if (result?.key !== requestKey) return <div aria-busy="true" className="detail-page">
    <p className="sr-only" role="status">Loading article</p>
    <div className="news-card news-skeleton briefing-skeleton" aria-hidden="true"><i /><i /><i /></div>
  </div>
  if (!result.article) return <section className="empty-state">
    <h1>{result.article === null ? "Article not found" : "Could not load this article"}</h1>
    {result.article === undefined && <Button variant="outline" onClick={() => setRevision(revision + 1)}>Retry</Button>}
    <Button asChild><Link to="/">Return home</Link></Button>
  </section>
  return <StoryDetail key={id} article={result.article} />
}


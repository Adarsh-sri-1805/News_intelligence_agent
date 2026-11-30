import { useEffect, useState } from "react"
import { Button } from "@/components/ui/button"
import { ownerData, ownerWrite } from "@/lib/api"
import { recordRead, setBookmark } from "@/lib/library"

type Kind = "bookmarks" | "reading_history"
type Entry = {
  article_id: string
  articles: { title: string; original_url: string; source: string }
}
const pageSize = 20

function LibraryList({ kind }: { kind: Kind }) {
  const [page, setPage] = useState(0)
  const [revision, setRevision] = useState(0)
  const [result, setResult] = useState<{ page: number; revision: number; entries?: Entry[] }>()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState("")
  const isBookmarks = kind === "bookmarks"

  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      try {
        const data = await ownerData<Entry[]>(`/owner/library/${kind}?offset=${page * pageSize}&limit=${pageSize + 1}`, controller.signal)
        if (!controller.signal.aborted) setResult({ page, revision, entries: data })
      } catch {
        if (!controller.signal.aborted) setResult({ page, revision })
      }
    })()
    return () => controller.abort()
  }, [kind, page, revision])

  async function remove(articleId: string) {
    if (pending) return
    setPending(true)
    setError("")
    try {
      if (isBookmarks) await setBookmark(articleId, false)
      else await ownerWrite(`/owner/library/${kind}/${articleId}`, "DELETE")
      setRevision((value) => value + 1)
    } catch {
      setError("Could not remove this article.")
    } finally {
      setPending(false)
    }
  }

  const loading = result?.page !== page || result.revision !== revision
  const entries = loading ? undefined : result.entries

  return (
    <section className="account-panel">
      <h2>{isBookmarks ? "Bookmarks" : "Reading history"}</h2>
      {error && <p role="alert">{error}</p>}
      {loading ? <p role="status">Loading articles…</p> : !entries ? (
        <p role="alert">Could not load articles. <Button variant="outline" onClick={() => setRevision(revision + 1)}>Retry</Button></p>
      ) : entries.length === 0 ? <p>{page > 0 ? "No articles on this page." : isBookmarks ? "You have no bookmarks." : "You have no reading history."}</p> : (
        <ul className="library-list">
          {entries.slice(0, pageSize).map(({ article_id, articles }) => (
            <li key={article_id}>
              <div>
                <a className="publisher-link" href={articles.original_url} target="_blank" rel="noopener noreferrer"
                  onClick={() => void recordRead(article_id).catch(() => setError("Could not record this visit."))}>{articles.title}</a>
                <p>{articles.source}</p>
              </div>
              <Button variant="outline" disabled={pending} onClick={() => void remove(article_id)}
                aria-label={`Remove ${articles.title}`}>Remove</Button>
            </li>
          ))}
        </ul>
      )}
      {(page > 0 || (entries && entries.length > pageSize)) && (
        <nav className="news-pagination" aria-label={isBookmarks ? "Bookmark pages" : "History pages"}>
          <Button variant="outline" disabled={page === 0 || pending} onClick={() => setPage(page - 1)}>Previous</Button>
          <span>Page {page + 1}</span>
          <Button variant="outline" disabled={!entries || entries.length <= pageSize || pending} onClick={() => setPage(page + 1)}>Next</Button>
        </nav>
      )}
    </section>
  )
}

export function Library() {
  return (
    <>
      <h1>Library</h1>
      <div className="library-grid">
        <LibraryList kind="bookmarks" />
        <LibraryList kind="reading_history" />
      </div>
    </>
  )
}


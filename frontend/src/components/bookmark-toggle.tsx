import { useEffect, useState } from "react"
import { Bookmark } from "lucide-react"
import { Button } from "@/components/ui/button"
import { bookmarkStatus, setBookmark } from "@/lib/library"

export function BookmarkToggle({ articleId, saved, onChange }: {
  articleId: string
  saved?: boolean
  onChange: (saved: boolean) => void
}) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(false)
  const label = saved ? "Remove bookmark" : "Bookmark article"

  async function toggle() {
    if (saved === undefined || pending) return
    setPending(true)
    setError(false)
    try {
      await setBookmark(articleId, !saved)
      onChange(!saved)
    } catch {
      setError(true)
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="bookmark-action">
      <Button variant="outline" size="icon" type="button" disabled={pending || saved === undefined}
        aria-pressed={saved} aria-label={label} title={label} onClick={() => void toggle()}>
        <Bookmark fill={saved ? "currentColor" : "none"} />
      </Button>
      {error && <span className="bookmark-error" role="alert">Could not change bookmark.</span>}
    </div>
  )
}

export function ArticleBookmark({ articleId }: { articleId: string }) {
  const [state, setState] = useState<{ articleId: string; saved?: boolean }>()
  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      try {
        const data = await bookmarkStatus([articleId], controller.signal)
        if (!controller.signal.aborted) setState({ articleId, saved: data.includes(articleId) })
      } catch {
        if (!controller.signal.aborted) setState({ articleId })
      }
    })()
    return () => controller.abort()
  }, [articleId])

  const current = state?.articleId === articleId ? state : undefined
  return (
    <>
      <BookmarkToggle articleId={articleId} saved={current?.saved}
        onChange={(saved) => setState({ articleId, saved })} />
      {current && current.saved === undefined && <span role="alert">Could not load bookmark.</span>}
    </>
  )
}


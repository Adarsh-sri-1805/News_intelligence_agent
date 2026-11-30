import { localFetch, ownerWrite } from "@/lib/api"

export const bookmarksChanged = "news-intelligence:bookmarks-changed"

export async function recordRead(articleId: string) {
  await ownerWrite(`/owner/history/${articleId}`, "POST")
}

export async function bookmarkStatus(ids: string[], signal?: AbortSignal): Promise<string[]> {
  const response = await localFetch("/owner/bookmarks/status", {
    method: "POST", signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids }),
  })
  return response.json()
}

export async function setBookmark(articleId: string, saved: boolean) {
  await ownerWrite(saved ? `/owner/bookmarks/${articleId}` : `/owner/library/bookmarks/${articleId}`, saved ? "PUT" : "DELETE")
  window.dispatchEvent(new Event(bookmarksChanged))
}


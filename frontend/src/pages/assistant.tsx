import { useEffect, useRef, useState, type FormEvent } from "react"
import { Send, Sparkles } from "lucide-react"
import { useSearchParams } from "react-router"
import { Button } from "@/components/ui/button"
import { localFetch } from "@/lib/api"

type Source = { title: string; url: string; index?: number }
type Answer = { answer: string; generated: boolean; citations: Source[] }
type Turn = Answer & { id: string; thread_id: string; question: string; created_at?: string }
type StreamEvent = { event: "progress" | "notice"; message: string } |
  { event: "answer"; result: Answer; saved: boolean; question: string } |
  { event: "error"; message: string; retry_after?: number | null }
const suggestions = ["Compare recent AI model releases", "What are the latest developments in AI security?", "Explain AI coding agents in simple terms"]

function validUrl(value: string) {
  try { return ["http:", "https:"].includes(new URL(value).protocol) } catch { return false }
}

function Chat({ initialQuestion, articleIds }: { initialQuestion: string; articleIds: string[] }) {
  const [turns, setTurns] = useState<Turn[]>([])
  const [thread, setThread] = useState<string>(() => crypto.randomUUID())
  const [question, setQuestion] = useState(initialQuestion)
  const [selectedArticles, setSelectedArticles] = useState<string[] | undefined>(articleIds.length ? articleIds : undefined)
  const [web, setWeb] = useState(false)
  const [searchQuery, setSearchQuery] = useState("")
  const [working, setWorking] = useState("")
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [loaded, setLoaded] = useState(false)
  const [historyUnavailable, setHistoryUnavailable] = useState(false)
  const [historyRevision, setHistoryRevision] = useState(0)
  const activeRequest = useRef<AbortController | null>(null)
  useEffect(() => () => activeRequest.current?.abort(), [])

  useEffect(() => {
    const controller = new AbortController()
    setLoaded(false)
    setHistoryUnavailable(false)
    localFetch("/assistant/history", { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(4000)]) })
      .then(response => response.json())
      .then((rows: Turn[]) => {
        if (!controller.signal.aborted) {
          setTurns(rows.reverse())
          setThread(initialQuestion ? crypto.randomUUID() : rows.at(-1)?.thread_id ?? crypto.randomUUID())
          setLoaded(true)
        }
      }).catch(() => {
        if (!controller.signal.aborted) {
          setHistoryUnavailable(true)
          setLoaded(true)
        }
      })
    return () => controller.abort()
  }, [historyRevision, initialQuestion])

  async function send(event: FormEvent) {
    event.preventDefault()
    const text = question.trim()
    if (!text || working || !loaded || (web && !searchQuery.trim())) return
    setError("")
    setNotice("")
    setWorking("Sending question…")
    const controller = new AbortController()
    activeRequest.current = controller
    try {
      const response = await localFetch("/assistant/ask", {
        method: "POST", headers: { "Content-Type": "application/json" }, signal: controller.signal,
        body: JSON.stringify({ question: text, web, approved_query: web ? searchQuery : undefined,
          thread_id: thread, article_ids: selectedArticles }),
      })
      if (!response.body) throw new Error("Streaming is unavailable in this browser.")
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
      let buffer = ""
      let completed = false
      function handle(line: string) {
        const update: StreamEvent = JSON.parse(line)
        if (update.event === "error") {
          const retry = update.retry_after
          const wait = retry ? ` Try again in about ${retry < 60 ? `${retry} seconds` : `${Math.ceil(retry / 60)} minutes`}.` : ""
          throw new Error(update.message + wait)
        }
        if (update.event === "progress") setWorking(update.message)
        if (update.event === "notice") setNotice(update.message)
        if (update.event === "answer") {
          completed = true
          setTurns(previous => [...previous, { ...update.result, id: crypto.randomUUID(), thread_id: thread, question: update.question }])
          setQuestion("")
          setWeb(false)
          setSearchQuery("")
          if (!update.saved) setError("This answer could not be saved to history.")
        }
      }
      try {
        while (true) {
          const { value, done } = await reader.read()
          if (done) break
          buffer += value
          const lines = buffer.split("\n")
          buffer = lines.pop() ?? ""
          for (const line of lines) if (line.trim()) handle(line)
        }
        if (buffer.trim()) handle(buffer)
      } finally {
        await reader.cancel().catch(() => undefined)
      }
      if (!completed) throw new Error("The response ended early.")
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "The assistant is unavailable.")
    } finally {
      activeRequest.current = null
      if (!controller.signal.aborted) setWorking("")
    }
  }

  const messages = turns.filter(turn => turn.thread_id === thread)
  const threads = [...new Map(turns.map(turn => [turn.thread_id, turns.find(item => item.thread_id === turn.thread_id)?.question ?? turn.question]))].reverse()

  return <div className="assistant-layout">
    <aside className="editorial-panel">
      <div className="editorial-panel-heading"><h2>Conversations</h2></div>
      <Button variant="outline" disabled={!!working || !loaded} onClick={() => { setThread(crypto.randomUUID()); setSelectedArticles([]); setQuestion(""); setError("") }}>New conversation</Button>
      {threads.length > 0 && <ul className="editorial-list assistant-threads">{threads.map(([id, name]) =>
        <li key={id}><button disabled={!!working} aria-current={id === thread ? "true" : undefined} onClick={() => { setThread(id); setSelectedArticles(undefined) }}>{name}</button></li>)}</ul>}
      {!loaded && <p role="status">Loading history…</p>}
      {historyUnavailable && <div><p role="status">Saved history is unavailable. You can still send a question.</p>
        <Button variant="ghost" disabled={!!working} onClick={() => setHistoryRevision(value => value + 1)}>Retry history</Button></div>}
    </aside>
    <section className="editorial-panel assistant-chat" aria-label="Conversation">
      {messages.length === 0 && <div className="assistant-welcome">
        <span className="tile-icon"><Sparkles /></span><h2>Ask about AI news</h2>
        <div className="analysis-actions">{suggestions.map(suggestion =>
          <Button key={suggestion} variant="outline" disabled={!!working || !loaded} className="suggestion-button" onClick={() => setQuestion(suggestion)}>{suggestion}</Button>)}</div>
      </div>}
      <div role="log" aria-label="Conversation messages">{messages.map(turn => <div className="assistant-turn" key={turn.id}>
        <p className="assistant-question">{turn.question}</p>
        <div className="assistant-answer"><small>{turn.generated ? "AI-generated analysis" : "Source lookup"}</small><p>{turn.answer}</p>
          {turn.citations?.length > 0 && <ol>{turn.citations.filter(citation => validUrl(citation.url)).map(citation =>
            <li key={citation.url}><a className="editorial-link" href={citation.url} target="_blank" rel="noopener noreferrer">
              {citation.index ? `[${citation.index}] ` : ""}{citation.title}</a></li>)}</ol>}
        </div>
      </div>)}</div>
      <form className="assistant-compose" onSubmit={send}>
        {!!selectedArticles?.length && <p className="editorial-muted">{selectedArticles.length} selected articles · <button type="button" onClick={() => setSelectedArticles([])}>Clear selection</button></p>}
        <label className="sr-only" htmlFor="assistant-question">Question</label>
        <textarea id="assistant-question" rows={3} maxLength={800} value={question} onChange={event => setQuestion(event.target.value)} placeholder="Ask a question about AI news…" />
        <div className="assistant-toolbar">
          <label><input type="checkbox" disabled={!!working} checked={web} onChange={event => setWeb(event.target.checked)} /> Allow web research</label>
          <Button type="submit" disabled={!question.trim() || !!working || !loaded || (web && !searchQuery.trim())}>
            <Send />{web ? "Approve query and send" : "Send"}
          </Button>
        </div>
        {web && <label>
          Exact query to send to Tavily if collected sources are insufficient
          <input className="w-full rounded-md border border-input bg-background p-2" value={searchQuery}
            maxLength={180} disabled={!!working} onChange={event => setSearchQuery(event.target.value)} />
        </label>}
        {working && <p role="status">{working}</p>}
        {notice && <p role="status">{notice}</p>}
        {error && <p role="alert">{error}</p>}
      </form>
    </section>
  </div>
}

export function AssistantPage() {
  const [params] = useSearchParams()
  const ids = params.getAll("article").filter(id => /^[a-f0-9]{32}$/.test(id)).slice(0, 4)
  return <><header className="briefing-header"><h1>AI Assistant</h1><p>Ask questions about collected news and follow the sources behind each answer.</p></header>
    <Chat key={params.toString()} initialQuestion={(params.get("q") ?? "").slice(0, 800)} articleIds={ids} /></>
}


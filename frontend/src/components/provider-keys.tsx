import { useEffect, useState, type FormEvent } from "react"
import { localFetch, ownerWrite } from "@/lib/api"
import { Button } from "@/components/ui/button"

const providers = { gemini: "Google Gemini", groq: "Groq", tavily: "Tavily", nvd: "NVD (optional)" } as const
type Provider = keyof typeof providers
type KeyStatus = Record<Provider, boolean>
const names = Object.keys(providers) as Provider[]

export function ProviderKeys({ onSaved }: { onSaved: () => void }) {
  const [status, setStatus] = useState<KeyStatus>()
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState("")
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    localFetch("/admin/provider-keys", { signal: controller.signal })
      .then(response => response.json())
      .then((data: KeyStatus) => { if (!controller.signal.aborted) setStatus(data) })
      .catch(() => undefined)
    return () => controller.abort()
  }, [])

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const form = event.currentTarget
    const data = new FormData(form)
    const changes = Object.fromEntries(names.map(name => [name, String(data.get(name) ?? "").trim()]).filter(([, key]) => key))
    setFailed(false)
    if (!Object.keys(changes).length) {
      setMessage("Enter at least one key to save.")
      return
    }
    setBusy(true)
    setMessage("")
    try {
      const response = await ownerWrite("/admin/provider-keys", "PUT", changes)
      setStatus(await response.json())
      form.reset()
      setMessage("Keys saved. New requests will use them.")
      onSaved()
    } catch {
      setFailed(true)
      setMessage("Could not save provider keys. Check that FastAPI is running and the backend directory is writable.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="account-panel">
      <h2>Provider API keys</h2>
      <p className="editorial-muted">Gemini answers questions, Groq processes articles, and Tavily adds optional web search. Leave a field blank to keep its current key.</p>
      <form className="account-form" autoComplete="off" onSubmit={save}>
        {names.map(name => (
          <label key={name}>{providers[name]} API key
            <input type="password" name={name} autoComplete="new-password" disabled={busy} maxLength={2048}
              placeholder={status?.[name] ? "Configured" : "Enter API key"} />
          </label>
        ))}
        <Button type="submit" disabled={busy}>{busy ? "Saving…" : "Save provider keys"}</Button>
        {message && <p role={failed ? "alert" : "status"}>{message}</p>}
      </form>
    </section>
  )
}


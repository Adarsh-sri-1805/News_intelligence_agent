import { useEffect, useState, type FormEvent } from "react"
import { Link } from "react-router"
import { ownerData, ownerWrite, type OwnerPreferences } from "@/lib/api"
import { Button } from "@/components/ui/button"

function Preferences() {
  const [profile, setProfile] = useState<{ name: string; track: boolean }>()
  const [error, setError] = useState("")
  const [status, setStatus] = useState("")
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      try {
        const data = await ownerData<OwnerPreferences>("/owner/preferences", controller.signal)
        if (!controller.signal.aborted) setProfile({ name: data.display_name, track: data.track_reading_history })
      } catch {
        if (!controller.signal.aborted) setError("Could not load your settings.")
      }
    })()
    return () => controller.abort()
  }, [])

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!profile || busy) return
    setBusy(true)
    setError("")
    setStatus("")
    try {
      await ownerWrite("/owner/profile", "PUT", { display_name: profile.name.trim(), track_reading_history: profile.track })
      setStatus("Settings saved.")
    } catch {
      setError("Could not save your settings. Try again.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="account-panel account-form" onSubmit={save}>
      <h2>Profile and preferences</h2>
      {profile && (
        <>
          <label>Display name<input value={profile.name} maxLength={80} disabled={busy}
            onChange={(event) => setProfile({ ...profile, name: event.target.value })} /></label>
          <label className="account-checkbox"><input type="checkbox" checked={profile.track} disabled={busy}
            onChange={(event) => setProfile({ ...profile, track: event.target.checked })} /> Record articles I open</label>
          <Button type="submit" disabled={busy}>Save settings</Button>
        </>
      )}
      {!profile && !error && <p role="status">Loading settings…</p>}
      {status && <p role="status">{status}</p>}
      {error && <p role="alert">{error}</p>}
    </form>
  )
}

export function SettingsPage() {
  return (
    <>
      <h1>Settings</h1>
      <Preferences />
          <div className="analysis-actions">
            <Button variant="outline" asChild><Link to="/alerts">Follows and notifications</Link></Button>
            <Button variant="outline" asChild><Link to="/briefing">Briefing length</Link></Button>
          </div>

    </>
  )
}


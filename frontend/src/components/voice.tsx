import { useEffect, useRef, useState } from "react"
import { Mic, Pause, Play, Square, Volume2 } from "lucide-react"
import { useNavigate } from "react-router"
import { Button } from "@/components/ui/button"

const speeds = [0.75, 1, 1.25, 1.5, 2]
type Playback = "idle" | "playing" | "paused"

export function ReadAloud({ excerpt, summary }: { excerpt: string; summary?: string }) {
  const [rate, setRate] = useState(1)
  const [useSummary, setUseSummary] = useState(Boolean(summary))
  const [state, setState] = useState<Playback>("idle")
  const [error, setError] = useState("")
  const active = useRef<SpeechSynthesisUtterance | null>(null)
  const synthesis = typeof window !== "undefined" ? window.speechSynthesis : undefined
  const text = useSummary && summary ? summary : excerpt

  useEffect(() => () => {
    if (active.current && synthesis) {
      active.current = null
      synthesis.cancel()
    }
  }, [synthesis])

  function stop() {
    active.current = null
    synthesis?.cancel()
    setState("idle")
  }

  function play() {
    if (!synthesis || !text) return
    if (state === "paused") {
      synthesis.resume()
      setState("playing")
      return
    }
    stop()
    setError("")
    const speech = new SpeechSynthesisUtterance(text.slice(0, 9000))
    speech.rate = rate
    speech.onend = () => {
      if (active.current === speech) { active.current = null; setState("idle") }
    }
    speech.onerror = () => {
      if (active.current === speech) { active.current = null; setState("idle"); setError("Audio playback is unavailable.") }
    }
    active.current = speech
    setState("playing")
    synthesis.speak(speech)
  }

  if (!text && !summary) return null
  if (!synthesis || typeof SpeechSynthesisUtterance === "undefined") return (
    <p className="editorial-muted">Read-aloud playback is unavailable in this browser.</p>
  )
  return <div className="voice-playback" aria-label="Audio playback">
    {summary && excerpt && <label>Text to read <select value={useSummary ? "summary" : "excerpt"} disabled={state !== "idle"} onChange={event => setUseSummary(event.target.value === "summary")}>
      <option value="summary">AI summary</option><option value="excerpt">Publisher excerpt</option>
    </select></label>}
    <label>Playback speed <select value={rate} disabled={state !== "idle"} onChange={e => setRate(Number(e.target.value))}>
      {speeds.map(speed => <option value={speed} key={speed}>{speed}×</option>)}
    </select></label>
    {state === "playing" ?
      <Button variant="outline" type="button" onClick={() => { synthesis.pause(); setState("paused") }}><Pause />Pause</Button> :
      <Button variant="outline" type="button" onClick={play}>{state === "paused" ? <><Play />Resume</> : <><Volume2 />Read aloud</>}</Button>}
    <Button variant="ghost" type="button" disabled={state === "idle"} onClick={stop}><Square />Stop</Button>
    {error && <p role="alert">{error}</p>}
  </div>
}

type Recognition = {
  start: () => void; abort: () => void; lang: string; continuous: boolean; interimResults: boolean
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onerror: (() => void) | null; onend: (() => void) | null
}
type RecognitionWindow = Window & {
  SpeechRecognition?: new () => Recognition
  webkitSpeechRecognition?: new () => Recognition
}

export function VoiceNavigation() {
  const navigate = useNavigate()
  const [listening, setListening] = useState(false)
  const [status, setStatus] = useState("")
  const current = useRef<Recognition | null>(null)
  useEffect(() => () => { current.current?.abort() }, [])
  const browser = window as RecognitionWindow
  const Voice = browser.SpeechRecognition ?? browser.webkitSpeechRecognition

  function start() {
    if (!Voice) return
    if (current.current) { current.current.abort(); return }
    setStatus("")
    const recognition = new Voice()
    recognition.lang = navigator.language || "en"
    recognition.continuous = false
    recognition.interimResults = false
    recognition.onresult = event => {
      const phrase = event.results[0]?.[0]?.transcript.trim() ?? ""
      const normalized = phrase.toLowerCase().replace(/[.?!]+$/, "")
      const destinations: Record<string, string> = { home: "/", "ai security": "/ai-security", "ai technology": "/ai-technology", research: "/research", library: "/library", alerts: "/alerts", briefing: "/briefing", assistant: "/ai-assistant" }
      const destination = destinations[normalized.replace(/^(?:open|go to) /, "")]
      if (destination) navigate(destination)
      else if (/^search (?:for )?\S/i.test(phrase)) {
        const q = phrase.replace(/^search (?:for )?/i, "").slice(0, 160)
        navigate(`/search?${new URLSearchParams({ q, sort: "relevance" })}`)
      } else setStatus("Say “open research” or “search for” followed by a topic.")
    }
    recognition.onerror = () => setStatus("Voice command unavailable. You can type in search.")
    recognition.onend = () => { current.current = null; setListening(false) }
    current.current = recognition
    try { recognition.start(); setListening(true) }
    catch { current.current = null; setStatus("Could not start the microphone.") }
  }

  return <div className="voice-navigation">
    <Button variant="ghost" size="icon" type="button" disabled={!Voice} aria-pressed={listening}
      title={Voice ? "Say “open research” or “search for” followed by a topic" : "Voice commands are unavailable in this browser"}
      aria-label={listening ? "Stop listening" : "Voice commands"} onClick={start}><Mic /></Button>
    {status && <span role="status" className="voice-message">{status}</span>}
    {listening && <span className="sr-only" role="status">Listening for a voice command</span>}
  </div>
}


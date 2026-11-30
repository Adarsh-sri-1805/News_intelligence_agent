import { spawn, execFileSync } from "node:child_process"
import { fileURLToPath } from "node:url"
import { chromium } from "playwright"

const frontend = fileURLToPath(new URL("..", import.meta.url))
execFileSync(process.execPath, ["node_modules/vite/bin/vite.js", "build"], {
  cwd: frontend, stdio: "inherit",
})

const port = process.env.E2E_PORT || "4183"
const origin = "http://127.0.0.1:" + port
const server = spawn(process.execPath, ["node_modules/vite/bin/vite.js", "preview", "--host", "127.0.0.1", "--port", port, "--strictPort"], { cwd: frontend, stdio: "ignore", windowsHide: true })
let browser
const expect = (condition, message) => { if (!condition) throw new Error(message) }
const now = new Date().toISOString()
const day = now.slice(0, 10)
const makeArticle = (id, title, category, source, description) => ({
  id: id.repeat(32), title, description, source, original_url: "https://story.example/" + id,
  image_url: null, published_at: now, category, collected_at: now
})
const featured = makeArticle("a", "A new era for AI agents", "ai-technology", "Publisher One", "Coding agents adopt open-source language models.")
const related = makeArticle("b", "Researchers compare AI agents", "ai-technology", "Publisher One", "Language models and AI agents were evaluated.")
const security = makeArticle("c", "AI safety teams review guardrails", "ai-security", "Publisher Two", "Benchmarks for AI safety and documented mitigations.")
const stories = [featured, related, security]
const citation = { source: featured.source, url: featured.original_url }
const analysis = {
  status: "analyzed", summary: "A stored AI summary.", updated_at: now, tags: ["AI agents"],
  takeaways: ["A stored takeaway."], importance: 95, risks: [], mitigations: ["Documented protection."],
  why_it_matters: "An explanation of why this matters.", citations: [citation]
}
let saved = false, readCount = 0, explanationCalls = 0
const queries = []
async function mock(context) {
  await context.route(origin + "/api/**", async route => {
    const url = new URL(route.request().url())
    const p = url.searchParams
    const request = route.request()
    const headers = request.headers()
    expect(!headers.authorization, "Browser sent an authentication token")
    if (/^\/api\/(?:owner|assistant|llm|analysis)\//.test(url.pathname)) {
      expect(headers["x-local-client"] === "1", "Missing local request marker")
    }
    if (url.pathname === "/api/owner/preferences") {
      return request.method() === "PATCH" ? route.fulfill({ status: 204 }) :
        route.fulfill({ json: { briefing_length: 5, topics: ["AI agents"], companies: [], news_alerts: true,
          display_name: "Local owner", track_reading_history: true } })
    }
    if (url.pathname === "/api/owner/profile") return route.fulfill({ status: 204 })
    if (url.pathname === "/api/owner/alerts") return route.fulfill({ json: [
      { article_id: featured.id, matched_term: "AI agents", created_at: now, read_at: null, articles: featured },
    ] })
    if (url.pathname.startsWith("/api/owner/alerts/")) return route.fulfill({ status: 204 })
    if (url.pathname === "/api/owner/bookmarks/status") return route.fulfill({
      json: saved && request.postDataJSON().ids.includes(featured.id) ? [featured.id] : [],
    })
    if (url.pathname.startsWith("/api/owner/bookmarks/")) {
      saved = true
      return route.fulfill({ status: 204 })
    }
    if (url.pathname === "/api/owner/library/bookmarks") return route.fulfill({
      json: saved ? [{ article_id: featured.id, articles: featured }] : [],
    })
    if (url.pathname === "/api/owner/library/reading_history") return route.fulfill({
      json: readCount ? [{ article_id: featured.id, articles: featured }] : [],
    })
    if (url.pathname.startsWith("/api/owner/history/")) {
      readCount++
      return route.fulfill({ status: 204 })
    }
    if (url.pathname === "/api/llm/metrics") return route.fulfill({ json: [] })
    if (url.pathname === "/api/assistant/history") return route.fulfill({ status: 503 })
    if (url.pathname === "/api/admin/provider-keys") {
      if (request.method() === "PUT") expect(request.postDataJSON().gemini === "mock-local-key", "Key form did not submit")
      return route.fulfill({ json: { gemini: request.method() === "PUT", groq: false, tavily: false, nvd: false } })
    }
    if (url.pathname === "/api/assistant/ask") {
      const request = route.request().postDataJSON()
      expect(request.article_ids.length === 2 && request.web === false, "Comparison did not carry its two selected sources")
      return route.fulfill({ contentType: "application/x-ndjson", body: [
        JSON.stringify({ event: "progress", message: "Searching collected articles" }),
        JSON.stringify({ event: "answer", result: { answer: "A cited comparison [1].", generated: true,
          citations: [{ title: featured.title, url: featured.original_url, index: 1 }] }, saved: true }),
      ].join("\n") + "\n" })
    }
    if (url.pathname === "/api/intelligence/papers") return route.fulfill({ json: { status: "available", items: [
      { title: "Collected preprint fixture", url: "https://arxiv.org/abs/1234.5678", summary: "An abstract.", authors: ["Example Author"] },
    ] } })
    if (url.pathname === "/api/intelligence/personalized") return route.fulfill({ json: [featured] })
    if (url.pathname === "/api/intelligence/vulnerabilities") return route.fulfill({ json: {items:[], kev:[], nvd_status:"available", cisa_status:"available"} })
    if (url.pathname === "/api/intelligence/tracking") return route.fulfill({ json: {companies:{}, models:{}, incidents:[]} })
    if (url.pathname === "/api/intelligence/briefing") return route.fulfill({ json: {
      edition: day, generated_at: now, personalized: true, articles: [featured]
    } })
    if (url.pathname === "/api/health") return route.fulfill({ json: { status: "ok" } })
    if (url.pathname === "/api/news/sources") return route.fulfill({ json: [
      { source: { id: "publisher-one", name: "Publisher One", category: "ai-technology" } },
      { source: { id: "publisher-two", name: "Publisher Two", category: "ai-security" } },
    ] })
    if (url.pathname.startsWith("/api/news/")) {
      const article = stories.find(a => url.pathname.endsWith(a.id))
      return article ? route.fulfill({ json: { ...article, analysis: article === featured ? analysis : null, explanations: article === featured ? { simplified: { explanation: "Saved plain-language mode.", citations: [citation], updated_at: now } } : undefined } })
        : route.fulfill({ status: 404, json: { detail: "Missing" } })
    }
    if (url.pathname === "/api/news") {
      queries.push(Object.fromEntries(p))
      const q = p.get("q")?.toLowerCase()
      const items = stories.filter(article => (!p.get("category") || article.category === p.get("category"))
        && (!p.get("source") || article.source.toLowerCase().replace(" ", "-") === p.get("source"))
        && (!q || (article.title + " " + article.description).toLowerCase().includes(q))
        && (!p.get("importance") || (article === featured && analysis.importance >= Number(p.get("importance")))))
      const size = Number(p.get("page_size") || 12)
      return route.fulfill({ json: {
        items: items.slice(0, size), total: items.length, page: 1, page_size: size,
        analyses: { [featured.id]: analysis }, failed_sources: 0, checked_sources: 2,
      } })
    }
    if (url.pathname.endsWith("/explanation")) {
      explanationCalls++
      return route.fulfill({ json: { explanation: p.get("depth") === "technical" ? "Technical mode output." : "Simple mode output.", citations: [citation], updated_at: now } })
    }
    throw new Error("Unexpected API path " + url.pathname)
  })
}
async function layout(page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "Horizontal overflow at " + page.url())
}
try {
  for (let i = 0; i < 30; i++) {
    if (server.exitCode !== null) throw new Error("Vite preview exited before tests started")
    try { if ((await fetch(origin)).ok) break } catch {}
    await new Promise(resolve => setTimeout(resolve, 200))
  }
  browser = await chromium.launch({ ...(process.env.BROWSER_EXECUTABLE ? { executablePath: process.env.BROWSER_EXECUTABLE } : {}), headless: true })
  const desktop = await browser.newContext({ viewport: { width: 1440, height: 1000 }, permissions: ["clipboard-read", "clipboard-write"] })
  await desktop.addInitScript(() => Object.defineProperty(navigator, "share", { configurable: true, value: undefined }))
  await desktop.addInitScript(() => {
    window.speechTest = []
    Object.defineProperty(window, "speechSynthesis", { configurable: true, value: {
      cancel: () => window.speechTest.push("cancel"), speak: speech => window.speechTest.push(speech.rate),
      pause: () => window.speechTest.push("pause"), resume: () => window.speechTest.push("resume"),
    } })
    window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text } }
    window.SpeechRecognition = class {
      start() { setTimeout(() => { this.onresult({ results: [[{ transcript: "search for AI agents" }]] }); this.onend() }, 0) }
      abort() { this.onend() }
    }
  })
  await mock(desktop)
  const page = await desktop.newPage()
  page.setDefaultTimeout(7000)
  const pageErrors = []
  page.on("pageerror", error => pageErrors.push(String(error)))
  await page.goto(origin)
  await page.getByRole("heading", { name: "The AI Briefing" }).waitFor()
  await page.getByRole("heading", { name: "Trending topics" }).waitFor()
  expect(await page.locator(".daily-count").innerText() === "3", "Daily count did not use API total")
  await page.getByRole("link", { name: /AI agents.*2 stories/ }).waitFor()
  await page.getByRole("heading", { name: "Top AI Security" }).waitFor()
  await page.getByRole("heading", { name: "Recently saved" }).waitFor()
  await layout(page)
  await page.getByRole("button", { name: "Switch to dark theme" }).click()
  expect(await page.locator("html").evaluate(el => el.classList.contains("dark")), "Theme did not change")
  await page.getByRole("button", { name: "Collapse sidebar" }).click()
  await page.getByRole("button", { name: "Expand sidebar" }).waitFor()
  await page.locator("#global-search").fill("AI agents")
  await page.locator("#global-search").press("Enter")
  await page.getByRole("heading", { name: "Search news" }).waitFor()
  await page.getByLabel("Source", { exact: true }).selectOption("publisher-one")
  await page.getByLabel("Category", { exact: true }).selectOption("ai-technology")
  await page.getByLabel("From (UTC)", { exact: true }).fill(day)
  await page.getByLabel("Through (UTC)", { exact: true }).fill(day)
  await page.getByLabel("Importance", { exact: true }).selectOption("80")
  await page.getByLabel("Sort", { exact: true }).selectOption("relevance")
  await page.waitForFunction(() => new URLSearchParams(location.search).get("importance") === "80")
  await page.getByRole("link", { name: featured.title, exact: true }).waitFor()
  expect(queries.some(q => q.source === "publisher-one" && q.importance === "80" && q.from_date === day && q.to_date === day && q.sort === "relevance"), "Search filters did not reach API")
  await page.getByRole("link", { name: featured.title, exact: true }).click()
  await page.getByRole("heading", { name: featured.title, exact: true, level: 1 }).waitFor()
  await page.getByText("A stored AI summary.", { exact: true }).waitFor()
  await page.getByRole("heading", { name: "Key takeaways" }).waitFor()
  await page.getByText("Why it matters", { exact: true }).click()
  await page.getByText("Documented protection.", { exact: true }).waitFor()
  await page.getByRole("link", { name: related.title }).waitFor()
  expect(await page.getByRole("link", { name: "Read at Publisher One" }).getAttribute("href") === featured.original_url, "Publisher link is incorrect")
  await page.getByRole("button", { name: "Share", exact: true }).click()
  await page.getByText("Article link copied.", { exact: true }).waitFor()
  expect((await page.evaluate(() => navigator.clipboard.readText())).endsWith(featured.id), "Share did not copy detail URL")
  await page.getByRole("button", { name: "Plain-language explanation" }).click()
  await page.getByText("Saved plain-language mode.", { exact: true }).waitFor()
  expect(explanationCalls === 0, "Reading stored analysis called an LLM endpoint")
  expect(await page.getByRole("link", { name: /sign in|register/i }).count() === 0, "Authentication UI is still present")
  await page.getByRole("button", { name: "Bookmark article", exact: true }).click()
  await page.getByRole("button", { name: "Remove bookmark" }).waitFor()
  if (!await page.getByRole("button", { name: "Technical explanation" }).isVisible()) {
    await page.getByText("Why it matters", { exact: true }).click()
  }
  await page.getByRole("button", { name: "Technical explanation" }).click()
  await page.getByText("Technical mode output.", { exact: true }).waitFor()
  await page.getByRole("button", { name: "Plain-language explanation" }).click()
  await page.getByText("Saved plain-language mode.", { exact: true }).waitFor()
  expect(explanationCalls === 1 && readCount > 0, "Missing on-demand or reading-history calls")
  await page.getByRole("link", { name: "News Intelligence home" }).click()
  await page.getByRole("heading", { name: "Recently saved" }).locator("xpath=ancestor::section").getByText(featured.title, { exact: true }).waitFor()
  await page.getByRole("link", { name: "Daily briefing", exact: true }).click()
  await page.getByRole("heading", { name: "Daily briefing", level: 1 }).waitFor()
  await page.getByLabel("Briefing length", { exact: true }).selectOption("3")
  await page.getByRole("button", { name: "Save length" }).click()
  await page.getByRole("heading", { name: /edition/ }).waitFor()
  await page.getByRole("button", { name: "Read aloud", exact: true }).click()
  await page.getByRole("button", { name: "Pause", exact: true }).click()
  await page.getByRole("button", { name: "Resume", exact: true }).click()
  await page.getByRole("button", { name: "Stop", exact: true }).click()
  expect(await page.evaluate(() => window.speechTest.includes("pause") && window.speechTest.includes("resume")), "Missing audio control calls")
  await page.getByRole("button", { name: "Voice commands", exact: true }).click()
  await page.getByRole("heading", { name: "Search news", level: 1 }).waitFor()
  expect(page.url().includes("q=AI+agents"), "Voice command did not navigate to searched terms")
  await page.getByRole("link", { name: "Research", exact: true }).click()
  await page.getByText("Collected preprint fixture", { exact: true }).waitFor()
  const choices = page.locator(".comparison-fields select")
  await choices.nth(0).selectOption(featured.id)
  await choices.nth(1).selectOption(related.id)
  await page.getByRole("link", { name: "Compare in AI Assistant" }).click()
  await page.getByRole("button", { name: "Send", exact: true }).click()
  await page.getByText("A cited comparison [1].", { exact: true }).waitFor()
  await page.getByRole("link", { name: "Alerts", exact: true }).click()
  await page.getByRole("heading", { name: "In-app notifications" }).waitFor()
  await page.getByRole("button", { name: "Mark as read" }).click()
  await page.getByRole("button", { name: "Mark as read" }).waitFor({ state: "hidden" })
  await page.getByRole("heading", { name: "News for you" }).waitFor()
  await page.getByRole("link", { name: "Admin", exact: true }).click()
  await page.getByRole("heading", { name: "AI providers" }).waitFor()
  await page.getByLabel("Google Gemini API key").fill("mock-local-key")
  await page.getByRole("button", { name: "Save provider keys" }).click()
  await page.getByText("Keys saved. New requests will use them.").waitFor()
  await page.getByRole("link", { name: "Settings", exact: true }).click()
  await page.getByLabel("Display name").fill("Local workspace")
  await page.getByRole("button", { name: "Save settings" }).click()
  await page.getByText("Settings saved.", { exact: true }).waitFor()
  await page.getByRole("link", { name: "Library", exact: true }).click()
  await page.getByRole("heading", { name: "Reading history" }).waitFor()
  expect(pageErrors.length === 0, "Desktop page errors: " + pageErrors.join(", "))

  const mobile = await browser.newContext({ viewport: { width: 360, height: 800 }, isMobile: true, hasTouch: true, colorScheme: "dark" })
  await mobile.addInitScript(() => {
    Object.defineProperty(navigator, "share", { configurable: true, value: async ({ url }) => { window.sharedTestUrl = url } })
    for (const api of ["speechSynthesis", "SpeechRecognition", "webkitSpeechRecognition"]) {
      Object.defineProperty(window, api, { configurable: true, value: undefined })
    }
  })
  await mock(mobile)
  const phone = await mobile.newPage()
  const mobileErrors = []
  phone.on("pageerror", error => mobileErrors.push(String(error)))
  await phone.goto(origin)
  await phone.locator(".featured-story").waitFor()
  expect(await phone.getByRole("button", { name: "Voice commands", exact: true }).isDisabled(), "Unsupported voice recognition was not disabled")
  await layout(phone)
  await phone.getByRole("button", { name: "Open navigation" }).click()
  await phone.getByRole("dialog", { name: "Navigation" }).waitFor()
  await phone.keyboard.press("Escape")
  await phone.getByRole("dialog", { name: "Navigation" }).waitFor({ state: "hidden" })
  await phone.getByRole("button", { name: "Open navigation" }).click()
  await phone.getByRole("dialog").getByRole("link", { name: "AI Security", exact: true }).click()
  await phone.getByRole("heading", { name: "AI Security", exact: true, level: 1 }).waitFor()
  await layout(phone)
  await phone.locator("#global-search").fill("AI agents")
  await phone.getByRole("button", { name: "Search all news", exact: true }).click()
  await phone.getByRole("heading", { name: "Search news", level: 1 }).waitFor()
  await layout(phone)
  await phone.getByRole("link", { name: featured.title, exact: true }).click()
  await phone.getByRole("heading", { name: featured.title, exact: true, level: 1 }).waitFor()
  await phone.getByText("Read-aloud playback is unavailable in this browser.", { exact: true }).waitFor()
  await layout(phone)
  await phone.getByRole("button", { name: "Share", exact: true }).click()
  expect((await phone.evaluate(() => window.sharedTestUrl)).endsWith(featured.id), "Native share did not receive the article URL")
  await phone.setViewportSize({ width: 768, height: 900 })
  await layout(phone)
  expect(mobileErrors.length === 0, "Mobile page errors: " + mobileErrors.join(", "))
  console.log("Desktop/mobile news, assistant, research, alerts, voice and daily briefing smoke passed")
} finally {
  await browser?.close()
  server.kill()
}


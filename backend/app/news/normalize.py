import re
from datetime import UTC, datetime
from difflib import SequenceMatcher
from hashlib import sha256
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from app.news.models import Article, Source

AI_TERMS = re.compile(
    r"\b(?:ai|genai|agentic|artificial intelligence|machine learning|deep learning|"
    r"neural network\w*|language model\w*|foundation model\w*|"
    r"llms?|multimodal|chatgpt|gpt(?:-\w+)?|gemini|claude|copilot|openai|deepmind|"
    r"hugging face|deepseek|ollama|diffusion models?|model context protocol|prompt injection)\b",
    re.IGNORECASE,
)
SECURITY_TERMS = re.compile(
    r"\b(?:security|secure|vulnerabilit\w*|malware|threat\w*|attack\w*|"
    r"prompt injection|jailbreak\w*|red team\w*|cyber\w*|phishing|safety|"
    r"responsible ai|guardrails?|data leak\w*)\b",
    re.IGNORECASE,
)


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = []
        self.parts = []
        self.image = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "iframe", "template"}:
            self.hidden.append(tag)
        if not self.hidden:
            if tag == "img" and self.image is None:
                self.image = dict(attrs).get("src")
            if tag in {"p", "br", "div", "li"}:
                self.parts.append(" ")

    def handle_endtag(self, tag):
        if self.hidden and tag == self.hidden[-1]:
            self.hidden.pop()
        if not self.hidden and tag in {"p", "div", "li"}:
            self.parts.append(" ")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)

    @property
    def text(self):
        return " ".join("".join(self.parts).split())


def parse_text(value):
    parser = TextParser()
    parser.feed(value[:50_000])
    parser.close()
    return parser


def safe_url(base, value):
    if not isinstance(value, str) or not value or len(value) > 4096:
        return None
    if any(ord(char) <= 32 or ord(char) == 127 or char == "\\" for char in value):
        return None
    try:
        parts = urlsplit(urljoin(base, value))
        if parts.scheme in {"http", "https"} and parts.hostname and parts.username is None:
            parts.port  # Reject malformed ports.
            return parts.geturl()
    except ValueError:
        pass
    return None


def canonical_url(url):
    parts = urlsplit(url)
    query = [
        (key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in {"fbclid", "gclid", "guccounter", "mc_cid", "mc_eid"}
    ]
    host = parts.hostname.lower().removeprefix("www.")
    port = parts.port
    if port is not None and (parts.scheme, port) not in {("http", 80), ("https", 443)}:
        host = f"{host}:{port}"
    return urlunsplit(("", host, parts.path.rstrip("/") or "/", urlencode(sorted(query)), ""))


def normalize(entry, source: Source, now: datetime) -> Article | None:
    base = str(source.feed_url)
    url = safe_url(base, entry.get("feedburner_origlink") or entry.get("link"))
    title = parse_text(entry.get("title", "")).text[:300]
    summary = parse_text(entry.get("summary", ""))
    description = summary.text[:1000]
    content = f"{title} {description}"
    if not url or not title or not AI_TERMS.search(content):
        return None
    security = bool(SECURITY_TERMS.search(content))
    if source.category == "ai-security" and not security:
        return None

    image_candidates = [
        media.get("url") for media in entry.get("media_thumbnail", [])
    ] + [
        media.get("url") for media in entry.get("media_content", [])
        if media.get("medium") == "image" or media.get("type", "").startswith("image/")
    ] + [
        enclosure.get("href") for enclosure in entry.get("enclosures", [])
        if enclosure.get("type", "").startswith("image/")
    ] + [summary.image]
    image_url = next((image for candidate in image_candidates if (image := safe_url(base, candidate))), None)
    parsed_date = entry.get("published_parsed")
    published_at = None
    if parsed_date:
        try:
            published_at = datetime(*parsed_date[:6], tzinfo=UTC)
        except (ValueError, TypeError):
            pass
    return Article(
        id=sha256(canonical_url(url).encode()).hexdigest()[:32],
        title=title,
        description=description,
        source=source.name,
        original_url=url,
        image_url=image_url,
        published_at=published_at,
        category="ai-security" if security else source.category,
        collected_at=now,
    )


def deduplicate(articles):
    unique = []
    seen_ids = set()
    seen_titles = set()
    for article in articles:
        title = " ".join(re.findall(r"\w+", article.title.casefold()))
        if article.id in seen_ids or title in seen_titles:
            continue
        if len(title) >= 28 and any(
            min(len(title), len(previous)) / max(len(title), len(previous)) >= 0.88
            and SequenceMatcher(None, previous, title).ratio() >= 0.93
            for previous in seen_titles if len(previous) >= 28
        ):
            continue
        seen_ids.add(article.id)
        seen_titles.add(title)
        unique.append(article)
    return unique


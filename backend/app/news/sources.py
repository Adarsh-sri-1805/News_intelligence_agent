from app.news.models import Source

DEFAULT_SOURCES = [
    Source(id=id, name=name, feed_url=feed, website_url=website, category=category)
    for id, name, feed, website, category in (
        ("openai", "OpenAI", "https://openai.com/news/rss.xml", "https://openai.com/news/", "ai-technology"),
        ("deepmind", "Google DeepMind", "https://deepmind.google/blog/rss.xml", "https://deepmind.google/blog/", "ai-technology"),
        ("hugging-face", "Hugging Face", "https://huggingface.co/blog/feed.xml", "https://huggingface.co/blog", "ai-technology"),
        ("microsoft-security", "Microsoft Security", "https://www.microsoft.com/en-us/security/blog/feed/", "https://www.microsoft.com/en-us/security/blog/", "ai-security"),
        ("the-hacker-news", "The Hacker News", "https://feeds.feedburner.com/TheHackersNews", "https://thehackernews.com/", "ai-security"),
        ("bleeping-computer", "BleepingComputer", "https://www.bleepingcomputer.com/feed/", "https://www.bleepingcomputer.com/", "ai-security"),
    )
]


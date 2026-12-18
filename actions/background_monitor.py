"""
BackgroundMonitor — user-configured topic watching.
Checks DDG news once per day per topic; alerts JARVIS when a new headline appears.
No crypto, no finance, no uninvited tracking.
"""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree


# ── Blocked categories (never monitor regardless of what user says) ────────────

_BLOCKED = {
    # Brand / asset names — spelled the same in every language
    "bitcoin", "ethereum", "dogecoin", "solana", "binance",
    "nft", "blockchain", "defi", "altcoin", "memecoin", "coin", "token",
    # spellings of the "crypto" root across different languages
    "crypto", "kripto", "cripto", "krypto", "крипто", "仮想通貨", "暗号資産",
    "cryptocurrency",
}

def _is_blocked(topic: str) -> bool:
    t = topic.lower()
    return any(word in t for word in _BLOCKED)


# ── Slug / hash helpers ────────────────────────────────────────────────────────

def _slug(topic: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", topic.lower().strip())[:40].strip("_")

def _title_hash(title: str) -> str:
    return hashlib.md5(title.encode("utf-8", errors="ignore")).hexdigest()[:12]


# ── Memory I/O ─────────────────────────────────────────────────────────────────

def _load() -> dict:
    from memory.memory_manager import load_memory
    data = load_memory().get("monitors", {})
    return data if isinstance(data, dict) else {}

def _save(monitors: dict) -> None:
    from memory.memory_manager import load_memory, MEMORY_PATH, _lock
    memory = load_memory()
    memory["monitors"] = monitors
    with _lock:
        MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        MEMORY_PATH.write_text(
            json.dumps(memory, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )


# ── Public API ─────────────────────────────────────────────────────────────────

def add_monitor(topic: str) -> str:
    topic = topic.strip()
    if not topic:
        return "Please specify a topic to monitor."
    if _is_blocked(topic):
        return "I don't monitor crypto or financial topics."
    monitors = _load()
    slug = _slug(topic)
    if slug in monitors:
        return f"Already monitoring: {monitors[slug]['topic']}"
    monitors[slug] = {
        "topic":      topic,
        "kind":       "youtube" if _is_youtube_channel(topic) else "topic",
        "added":      datetime.now().strftime("%Y-%m-%d"),
        "last_check": "",
        "last_hash":  "",
    }
    _save(monitors)
    print(f"[Monitor] ➕ Added: {topic}")
    return f"Now monitoring: {topic}"


def remove_monitor(topic: str) -> str:
    topic = topic.strip().lower()
    monitors = _load()
    # exact slug match first
    slug = _slug(topic)
    if slug in monitors:
        label = monitors.pop(slug)["topic"]
        _save(monitors)
        return f"Stopped monitoring: {label}"
    # partial match fallback
    for key, val in list(monitors.items()):
        if topic in val.get("topic", "").lower():
            label = monitors.pop(key)["topic"]
            _save(monitors)
            return f"Stopped monitoring: {label}"
    return f"Not found in monitored topics: {topic}"


def list_monitors() -> list[str]:
    return [v.get("topic", k) for k, v in _load().items()]


def list_monitor_updates() -> list[dict]:
    """Small display-safe summaries for the Holo Desk Focus & Updates panel."""
    return [{"topic": str(v.get("topic", k)),
             "title": str(v.get("last_title", "")),
             "url": str(v.get("last_url", "")),
             "checked": str(v.get("last_check", ""))}
            for k, v in _load().items()]


def check_all() -> list[str]:
    """
    Run all pending topic checks (once per day per topic).
    Returns a list of [MONITOR_ALERT] strings — empty if nothing new.
    """
    from actions.web_search import _ddg_news

    monitors = _load()
    if not monitors:
        return []

    today   = datetime.now().strftime("%Y-%m-%d")
    alerts  = []
    changed = False

    for slug, data in monitors.items():
        if data.get("last_check") == today:
            continue                     # already checked today

        topic = data.get("topic", slug)
        try:
            if data.get("kind") == "youtube" or _is_youtube_channel(topic):
                top = _youtube_latest_video(topic)
                if not top:
                    raise RuntimeError("could not read this channel's public uploads feed")
            else:
                results = _ddg_news(topic, max_results=5)
                top = results[0] if results else None
            if not top:
                monitors[slug]["last_check"] = today
                monitors[slug]["last_title"] = "No new public update found today"
                monitors[slug]["last_url"] = ""
                changed = True
                alerts.append(f"[MONITOR_ALERT] {topic}\nDaily check: no new public update was found today.")
                continue

            title = str(top.get("title") or "").strip()
            if not title:
                continue
            monitors[slug]["last_title"] = title[:240]
            monitors[slug]["last_url"] = str(top.get("url") or "")[:500]

            h = str(top.get("id") or _title_hash(title))
            monitors[slug]["last_check"] = today
            changed = True

            if h == data.get("last_hash"):
                source = top.get("source", "")
                link = top.get("url", "")
                parts = [f"[MONITOR_ALERT] {topic}",
                         f"Daily update: no newer item today. Latest: {title}"]
                if source:
                    parts.append(f"Source: {source}")
                if link:
                    parts.append(f"Link: {link}")
                alerts.append("\n".join(parts))
                continue

            monitors[slug]["last_hash"] = h

            snippet = str(top.get("snippet", ""))[:150]
            source  = top.get("source", "")
            parts   = [f"[MONITOR_ALERT] {topic}", f"Headline: {title}"]
            if snippet:
                parts.append(snippet)
            if source:
                parts.append(f"Source: {source}")
            if top.get("url"):
                parts.append(f"Link: {str(top['url'])[:500]}")
            alerts.append("\n".join(parts))
            print(f"[Monitor] 🔔 New headline for '{topic}': {title[:60]}")

        except Exception as e:
            print(f"[Monitor] ⚠️ Check failed for '{topic}': {e}")

    if changed:
        _save(monitors)

    return alerts


def _is_youtube_channel(value: str) -> bool:
    try:
        parsed = urlsplit(value.strip())
        host = (parsed.hostname or "").lower()
        return host in {"youtube.com", "www.youtube.com", "m.youtube.com"} and (
            parsed.path.startswith("/@") or parsed.path.startswith("/channel/")
        )
    except ValueError:
        return False


def _youtube_latest_video(channel_url: str) -> dict | None:
    """Read a public channel's newest upload using YouTube's public Atom feed."""
    parsed = urlsplit(channel_url.strip())
    host = (parsed.hostname or "").lower()
    if host not in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        raise ValueError("only youtube.com channel links are supported")
    channel_id = ""
    match = re.match(r"^/channel/(UC[\w-]+)", parsed.path)
    if match:
        channel_id = match.group(1)
    elif parsed.path.startswith("/@"):
        page = Request(f"https://www.youtube.com{parsed.path}",
                       headers={"User-Agent": "Mozilla/5.0 (compatible; RyzenUpdates/1.0)"})
        with urlopen(page, timeout=8) as response:
            html = response.read(400_000).decode("utf-8", errors="ignore")
        found = re.search(r'"channelId"\s*:\s*"(UC[\w-]+)"', html)
        if not found:
            found = re.search(r'"externalId"\s*:\s*"(UC[\w-]+)"', html)
        if found:
            channel_id = found.group(1)
    if not channel_id:
        raise ValueError("the channel link needs a public /channel/UC… or @handle URL")

    feed_url = "https://www.youtube.com/feeds/videos.xml?" + urlencode({"channel_id": channel_id})
    request = Request(feed_url, headers={"User-Agent": "Mozilla/5.0 (compatible; RyzenUpdates/1.0)"})
    with urlopen(request, timeout=8) as response:
        payload = response.read(256_000)
    root = ElementTree.fromstring(payload)
    entry = next((node for node in root.iter() if node.tag.endswith("}entry")), None)
    if entry is None:
        return None
    fields = {node.tag.split("}")[-1]: (node.text or "").strip() for node in entry}
    video_id = fields.get("videoId", "")
    title = fields.get("title", "")
    if not video_id or not title:
        return None
    return {"id": video_id, "title": title, "url": f"https://www.youtube.com/watch?v={video_id}",
            "source": "YouTube", "snippet": fields.get("published", "")}

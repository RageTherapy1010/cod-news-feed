
import calendar
import datetime
import email.utils
import re
import urllib.request
import xml.etree.ElementTree as ET
from html import unescape
from urllib.parse import urlencode, urlparse

import feedparser
from googlenewsdecoder import gnewsdecoder


DAYS_BACK = 14
MAX_ARTICLES = 50
OUTPUT_FILE = "cod-rumours.xml"

USER_AGENT = "Mozilla/5.0 (compatible: RageTherapyMW4RSS/1.0)"

# Exclude this article ONLY from the rumours and leaks feed.
# It remains eligible for the separate normal COD News feed.
EXCLUDED_URLS = {
    "https://fenixbazaar.com/2026/11/18/mw4-season-1-reloaded-release-date/",
}

GOOGLE_NEWS_SEARCHES = [
    '"Modern Warfare 4" (leak OR leaked OR leaker OR datamine OR rumour OR rumor OR insider OR unconfirmed)',
    '"MW4" (leak OR leaked OR leaker OR datamine OR rumour OR rumor OR insider OR unconfirmed)',
    '"Modern Warfare IV" (leak OR leaked OR datamine OR rumour OR rumor OR insider)',
    'site:x.com/ForwardLeaks ("MW4" OR "Modern Warfare 4") (leak OR leaked OR datamine OR rumour OR rumor)',
    'site:x.com/GoingDarkCOD ("MW4" OR "Modern Warfare 4") (leak OR leaked OR datamine OR rumour OR rumor)',
    'site:x.com/fraxxing ("MW4" OR "Modern Warfare 4") (leak OR leaked OR datamine OR rumour OR rumor)',
]

RSS_SOURCES = {
    "GameRiv COD": "https://gameriv.com/call-of-duty/feed/",
    "WhosImmortal YouTube": (
        "https://www.youtube.com/feeds/videos.xml?"
        "channel_id=UCLEsipUKnZpQnGDJ1Dpk6wg"
    ),
    "Espresso YouTube": (
        "https://www.youtube.com/feeds/videos.xml?"
        "channel_id=UCnYuPwWC1WB3uasxSXoARXg"
    ),
}

MW4_TERMS = [
    "modern warfare 4",
    "modern warfare iv",
    "mw4",
]

OUTDATED_CONTEXT_TERMS = [
    "call of duty 2019",
    "modern warfare 2019",
    "modern warfare 2019 leaks",
    "modern warfare 2019 rumors",
    "modern warfare 2019 rumours",
    "e3 2019",
    "everything we know so far",
]

ORDINARY_NEWS_TERMS = [
    "known issues",
    "patch notes",
    "patch note",
    "patch update",
    "title update",
    "update notes",
    "hotfix",
    "bug fixes",
    "bug fix",
    "how to",
    "guide:",
    "guide -",
    "walkthrough",
    "best loadout",
    "best weapon build",
    "weapon build",
    "all rewards",
    "all locations",
    "where to find",
    "how to get",
    "how to unlock",
    "review:",
    "review -",
    "sales",
    "player count",
    "campaign review",
    "official trailer",
    "official reveal",
    "official announcement",
    "officially announced",
    "officially confirmed",
    "developer confirmed",
    "developers confirmed",
    "activision confirmed",
    "infinity ward confirmed",
    "treyarch confirmed",
    "sledgehammer confirmed",
    "developer reveals",
    "developers reveal",
    "activision reveals",
    "infinity ward reveals",
    "treyarch reveals",
    "sledgehammer reveals",
    "announces",
    "announced",
    "revealed",
    "release date announced",
    "released and detailed",
    "season arrives",
    "season is live",
    "now available",
]

CONFIRMED_TERMS = [
    "officially confirmed",
    "official confirmation",
    "confirmed by activision",
    "confirmed by infinity ward",
    "confirmed by treyarch",
    "confirmed by sledgehammer",
    "developer confirmed",
    "developers confirmed",
    "activision confirmed",
    "infinity ward confirmed",
    "treyarch confirmed",
    "sledgehammer confirmed",
    "officially announced",
    "official announcement",
    "official reveal",
    "officially revealed",
]

RUMOUR_TITLE_TERMS = [
    "rumour",
    "rumours",
    "rumor",
    "rumors",
    "leak",
    "leaked",
    "leaker",
    "leaks",
    "datamine",
    "datamined",
    "unconfirmed",
    "unverified",
    "allegedly",
    "speculation",
    "speculative",
]

LEAK_TERMS = [
    "leak",
    "leaked",
    "leaker",
    "leaks",
    "datamine",
    "datamined",
]

REPORT_TITLE_TERMS = [
    "report",
    "reports",
    "reportedly",
    "according to sources",
    "according to an insider",
    "sources claim",
    "sources say",
    "insider claims",
    "insiders claim",
    "insider reveals",
    "insiders reveal",
]

REPORT_SUBJECTS = [
    "release date",
    "season",
    "map",
    "maps",
    "weapon",
    "weapons",
    "operator",
    "operators",
    "perk",
    "perks",
    "game mode",
    "game modes",
    "mode",
    "modes",
    "dmz",
    "ranked",
    "multiplayer",
    "warzone",
    "sbmm",
]

REJECTION_TERMS = [
    "debunked",
    "fake leak",
    "fake rumour",
    "fake rumor",
    "false leak",
    "disproven leak",
    "debunk",
]


def clean_text(value):
    value = unescape(str(value or ""))
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def normalise(value):
    return clean_text(value).lower()


def contains_any(text, terms):
    return any(term in text for term in terms)


def get_entry_date(entry):
    parsed = (
        entry.get("published_parsed")
        or entry.get("updated_parsed")
    )

    if parsed:
        return datetime.datetime.fromtimestamp(
            calendar.timegm(parsed),
            tz=datetime.timezone.utc,
        )

    for field in ("published", "updated"):
        value = entry.get(field)

        if value:
            try:
                parsed_date = email.utils.parsedate_to_datetime(value)

                if parsed_date.tzinfo is None:
                    parsed_date = parsed_date.replace(
                        tzinfo=datetime.timezone.utc
                    )

                return parsed_date.astimezone(datetime.timezone.utc)

            except (TypeError, ValueError):
                pass

    return None


def get_rss_sources():
    sources = dict(RSS_SOURCES)

    for number, search in enumerate(GOOGLE_NEWS_SEARCHES, start=1):
        params = {
            "q": f"{search} when:{DAYS_BACK}d",
            "hl": "en-US",
            "gl": "US",
            "ceid": "US:en",
        }

        url = (
            "https://news.google.com/rss/search?"
            + urlencode(params)
        )

        sources[f"Google News MW4 Search {number}"] = url

    return sources


def fetch_feed(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT},
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        return feedparser.parse(response.read())


def resolve_article_link(url):
    if not url:
        return url

    host = urlparse(url).netloc.lower()

    if "news.google.com" not in host:
        return url

    try:
        print("DECODING GOOGLE NEWS LINK...")

        result = gnewsdecoder(url, interval=1)

        if result and result.get("success"):
            decoded_url = result.get("decoded_url", "")

            if decoded_url:
                decoded_host = urlparse(decoded_url).netloc.lower()

                if (
                    urlparse(decoded_url).scheme in ("http", "https")
                    and decoded_host
                    and "news.google.com" not in decoded_host
                ):
                    print("DIRECT PUBLISHER LINK:", decoded_url)
                    return decoded_url

        if result:
            print(
                "DECODING UNSUCCESSFUL:",
                result.get("message", "No publisher URL returned"),
            )

    except Exception as error:
        print("DECODING ERROR:", error)

    print("KEEPING ORIGINAL GOOGLE NEWS LINK:", url)
    return url


def is_mw4_article(searchable):
    return contains_any(searchable, MW4_TERMS)


def is_outdated_article(title, searchable):
    title_text = normalise(title)

    if contains_any(title_text, OUTDATED_CONTEXT_TERMS):
        return True

    if re.search(r"\b2019\b", title_text):
        return True

    if (
        "modern warfare" in searchable
        and re.search(r"\b2019\b", searchable)
        and "modern warfare 4" in title_text
    ):
        return True

    return False


def is_ordinary_news(title, searchable):
    title_text = normalise(title)

    if contains_any(searchable, CONFIRMED_TERMS):
        return True

    if contains_any(title_text, ORDINARY_NEWS_TERMS):
        return True

    ordinary_patterns = [
        r"\bpatch notes?\b",
        r"\bknown issues?\b",
        r"\bhow to\b",
        r"\bwhere to find\b",
        r"\ball rewards\b",
        r"\ball locations\b",
        r"\bguide\b",
        r"\bwalkthrough\b",
        r"\breview\b",
        r"\bnow available\b",
        r"\breleased and detailed\b",
        r"\bupdate adds\b",
        r"\bupdate released\b",
    ]

    if any(re.search(pattern, title_text) for pattern in ordinary_patterns):
        return True

    return False


def identify_rumour(title, searchable):
    title_text = normalise(title)

    if contains_any(title_text, LEAK_TERMS):
        return "LEAK"

    if contains_any(title_text, RUMOUR_TITLE_TERMS):
        return "RUMOUR"

    if (
        contains_any(title_text, REPORT_TITLE_TERMS)
        and contains_any(title_text, REPORT_SUBJECTS)
    ):
        return "RUMOUR"

    return None


def read_sources():
    articles = []

    now = datetime.datetime.now(datetime.timezone.utc)
    cutoff = now - datetime.timedelta(days=DAYS_BACK)

    for source_name, feed_url in get_rss_sources().items():
        print()
        print("=" * 60)
        print("SOURCE:", source_name)

        try:
            feed = fetch_feed(feed_url)

        except Exception as error:
            print("SOURCE ERROR:", error)
            continue

        entries = feed.entries
        print("Articles received:", len(entries))

        stats = {
            "recent": 0,
            "mw4": 0,
            "rumour": 0,
            "accepted": 0,
            "rejected": 0,
        }

        for entry in entries:
            title = clean_text(entry.get("title", ""))

            description = clean_text(
                entry.get("summary", "")
                or entry.get("description", "")
                or entry.get("media_description", "")
            )

            url = entry.get("link", "")
            searchable = normalise(title + " " + description)
            published = get_entry_date(entry)

            if not published:
                print("REJECTED: publication date unavailable")
                stats["rejected"] += 1
                continue

            if published < cutoff or published > now:
                print("REJECTED: outside the last 14 days")
                stats["rejected"] += 1
                continue

            stats["recent"] += 1

            if not is_mw4_article(searchable):
                stats["rejected"] += 1
                continue

            stats["mw4"] += 1

            print()
            print("MW4 ARTICLE:", title)

            if is_outdated_article(title, searchable):
                print("REJECTED: historical or outdated MW4 article")
                stats["rejected"] += 1
                continue

            if contains_any(searchable, REJECTION_TERMS):
                print("REJECTED: debunked or fake report")
                stats["rejected"] += 1
                continue

            if is_ordinary_news(title, searchable):
                print("REJECTED: confirmed news, guide or update")
                stats["rejected"] += 1
                continue

            category = identify_rumour(title, searchable)

            if not category:
                print(
                    "REJECTED: no clear rumour, leak or report "
                    "wording in the title"
                )
                stats["rejected"] += 1
                continue

            original_source = source_name

            if entry.get("source", {}).get("title"):
                original_source = clean_text(
                    entry.get("source", {}).get("title")
                )

            resolved_url = resolve_article_link(url)

            # Exclude the Season 1 Reloaded article from this feed only.
            if resolved_url.rstrip("/") in {
                excluded.rstrip("/") for excluded in EXCLUDED_URLS
            }:
                print("REJECTED: Season 1 Reloaded article excluded")
                stats["rejected"] += 1
                continue

            article = {
                "title": title,
                "description": description,
                "link": resolved_url,
                "published": published,
                "source": original_source,
                "category": category,
            }

            articles.append(article)
            stats["rumour"] += 1
            stats["accepted"] += 1

            print("ACCEPTED:", category)
            print("SOURCE:", original_source)
            print("LINK:", resolved_url)

        print()
        print("SOURCE RESULTS:")
        print("RECENT:", stats["recent"])
        print("MW4:", stats["mw4"])
        print("RUMOUR:", stats["rumour"])
        print("ACCEPTED:", stats["accepted"])
        print("REJECTED:", stats["rejected"])

    unique_articles = {}

    for article in articles:
        unique_articles[article["link"]] = article

    articles = list(unique_articles.values())

    articles.sort(
        key=lambda article: article["published"],
        reverse=True,
    )

    return articles[:MAX_ARTICLES]


def create_rss(articles):
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")

    ET.SubElement(channel, "title").text = (
        "Rage Therapy - MW4 Rumours & Leaks"
    )

    ET.SubElement(channel, "link").text = (
        "https://github.com/RageTherapy1010/cod-news-feed"
    )

    ET.SubElement(channel, "description").text = (
        "Modern Warfare 4 rumours and leaks. "
        "All unverified claims are clearly labelled."
    )

    ET.SubElement(channel, "language").text = "en"

    for article in articles:
        item = ET.SubElement(channel, "item")

        title = (
            f"[{article['category']}] "
            f"[MW4] {article['title']}"
        )

        ET.SubElement(item, "title").text = title
        ET.SubElement(item, "link").text = article["link"]
        ET.SubElement(item, "guid").text = article["link"]

        description = (
            "UNCONFIRMED - This report has not been independently "
            "verified. Treat it as a rumour or leak.\n\n"
            f"Source: {article['source']}\n\n"
            f"{article['description']}"
        )

        ET.SubElement(item, "description").text = description

        ET.SubElement(item, "pubDate").text = (
            email.utils.format_datetime(article["published"])
        )

    tree = ET.ElementTree(rss)
    ET.indent(tree, space="  ")

    tree.write(
        OUTPUT_FILE,
        encoding="utf-8",
        xml_declaration=True,
    )

    print()
    print("=" * 60)
    print("TOTAL MW4 RUMOURS & LEAKS:", len(articles))
    print("RSS FEED GENERATED:", OUTPUT_FILE)

    if not articles:
        print("No articles passed the MW4 filters.")


def main():
    print("Starting MW4 Rumours & Leaks collector...")
    print("Game filter: MODERN WARFARE 4 ONLY")
    print("Period: Last", DAYS_BACK, "days")
    print("Excluded article: Fenix Bazaar Season 1 Reloaded")
    print("Sources: GameRiv, WhosImmortal, Espresso and Google News")
    print("Google News also searches for selected public X posts.")
    print("Only clear leaks and title-attributed reports are accepted.")
    print("Confirmed news, guides and ordinary updates are excluded.")
    print("Historical 2019 articles are excluded.")
    print("Items without a verifiable publication date are excluded.")
    print("Unverified claims will be labelled.")
    print("Google News links will be decoded when possible.")

    articles = read_sources()
    create_rss(articles)


if __name__ == "__main__":
    main()

"""One private channel per book, as a static site under a secret path.

python -m bookpod.feed DATA RELEASES OUT BASE_URL
"""
import email.utils
import hashlib
import html
import secrets
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from .store import Book, read_json, write_json, write_text

LIMIT = 950_000_000  # GitHub Pages sites stop at 1 GB
BYTES_PER_SECOND = 4000  # 32 kbit/s
START = datetime(2026, 1, 1, tzinfo=timezone.utc)  # episodes are dated a minute apart, in order
CREDIT = "قراءة آلية بصوت Fasih-TTS-V1 (NightPrince)، والآيات بصوت آخر. للاستعمال الشخصي."
RECITED = "والآيات بتلاوة الشيخ سعود الشريم من everyayah.com، وتوقيت كلماتها من quran-align. للاستعمال الشخصي."
CREDITS = {"": CREDIT, "gemini": f"قراءة آلية بصوت من Google Gemini، {RECITED}",
           "voxcpm": f"قراءة آلية بصوت VoxCPM2 (OpenBMB)، {RECITED}"}
NEW_BYTES_PER_SECOND = 8000  # 64 kbit/s


def token(data: Path) -> str:
    """The part of every address that keeps it unlisted; made once and kept with the books."""
    f = Path(data) / "feed_token"
    if not f.exists():
        write_text(f, secrets.token_urlsafe(24))
    return f.read_text(encoding="utf-8").strip()


def read_token(data: Path) -> str:
    """Publishing never makes a secret of its own: the link was already given out."""
    if not (Path(data) / "feed_token").exists():
        raise SystemExit("feed_token is not on the books branch")
    return token(data)


def recorded(book: Book, audio: Path) -> list[tuple[dict, Path]]:
    found = []
    for n in book.episode_numbers():
        # until the new voice has read an episode, its old recording stays in the channel
        for name in dict.fromkeys((book.audio_name(n), book.first_audio_name(n))):
            if (Path(audio) / name).exists():
                found.append((read_json(book.episode_file(n), {}), Path(audio) / name))
                break
    return found


def cover_name(book: Book) -> str:
    """The book's own cover.jpg when it has one. Podcast apps keep artwork by address, so a new picture gets a new name."""
    own = book.dir / "cover.jpg"
    return f"cover-{hashlib.sha256(own.read_bytes()).hexdigest()[:8]}.jpg" if own.exists() else "cover.png"


def build_feed(book: Book, audio: Path, base_url: str) -> str:
    items = []
    for episode, mp3 in recorded(book, audio):
        size, n = mp3.stat().st_size, episode["n"]
        rate = NEW_BYTES_PER_SECOND if mp3.name != book.first_audio_name(n) else BYTES_PER_SECOND
        items.append(f"""    <item>
      <title>{escape(episode["title"])}</title>
      <guid isPermaLink="false">{book.slug}-{n}</guid>
      <pubDate>{email.utils.format_datetime(START + timedelta(minutes=n))}</pubDate>
      <itunes:episode>{n}</itunes:episode>
      <itunes:episodeType>full</itunes:episodeType>
      <enclosure url={quoteattr(f"{base_url}/{book.slug}/{mp3.name}")} length="{size}" type="audio/mpeg"/>
      <itunes:duration>{size // rate}</itunes:duration>
      <description>{escape(episode["title"])}</description>
    </item>""")
    body = "\n".join(items)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
  <channel>
    <title>{escape(book.title)}</title>
    <link>{escape(base_url)}/</link>
    <language>ar</language>
    <description>{escape(f"{book.title}، {book.author}. {CREDITS[book.voice]}")}</description>
    <itunes:author>{escape(book.author)}</itunes:author>
    <itunes:image href={quoteattr(f"{base_url}/{book.slug}/{cover_name(book)}")}/>
    <itunes:category text="Education"/>
    <itunes:explicit>false</itunes:explicit>
    <itunes:block>Yes</itunes:block>
    <itunes:type>serial</itunes:type>
{body}
  </channel>
</rss>
"""


def published(book: Book) -> list[str]:
    return read_json(book.dir / "published.json", [])


def draw_cover(title: str, out: Path) -> None:
    from . import covers

    covers.make_cover(title, out)


def build_site(data: Path, releases: Path, out: Path, secret: str, site_url: str, cover=draw_cover,
               limit: int = LIMIT) -> None:
    """`releases` holds one folder of MP3s per book; `out` becomes the whole site."""
    out, releases = Path(out), Path(releases)
    home = out / secret
    home.mkdir(parents=True)
    write_text(out / "index.html", f"<!doctype html><meta charset=utf-8><title>{html.escape('خاص')}</title>")
    write_text(out / "robots.txt", "User-agent: *\nDisallow: /\n")
    total = 0
    for info in sorted(Path(data).glob("books/*/book.json")):
        if read_json(info, {}).get("unlisted"):  # recorded here, published in another channel
            continue
        book = Book.open(data, info.parent.name)
        episodes = recorded(book, releases / book.slug)
        if not episodes:
            continue
        total += sum(mp3.stat().st_size for _, mp3 in episodes)
        if total > limit:
            raise SystemExit(f"the site would pass {limit // 1_000_000} MB; nothing was published")
        (home / book.slug).mkdir()
        for _, mp3 in episodes:
            shutil.copyfile(mp3, home / book.slug / mp3.name)
        kept = releases / book.slug / "cover.png"
        own = book.dir / "cover.jpg"
        if own.exists():
            kept = own
        target = home / book.slug / cover_name(book)
        try:
            if not kept.exists():
                cover(book.title, kept)
            shutil.copyfile(kept, target)
        except Exception as exc:  # noqa: BLE001 - a channel without artwork still plays
            print(f"no cover: {type(exc).__name__}")
        write_text(home / f"{book.slug}.xml", build_feed(book, releases / book.slug, f"{site_url}/{secret}"))
        write_json(book.dir / "published.json", [mp3.name for _, mp3 in episodes])


if __name__ == "__main__":
    data, releases, out, site_url = sys.argv[1:]
    build_site(Path(data), Path(releases), Path(out), read_token(Path(data)), site_url.rstrip("/"))

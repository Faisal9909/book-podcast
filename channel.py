"""The one channel of the whole abridged tafsir.

python channel.py FEED.xml AUDIO_DIR AUDIO_URL COVER_URL BOOK [BOOK ...]

AUDIO_DIR holds SSS-NN.mp3, sura and lesson. Lessons are listed in the order of the books, and the list stops at
the first one with no audio, so that none is published before the ones it follows. An episode keeps the date it
was first published with."""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

TITLE = "مختصر أيسر التفاسير"
ABOUT = ("اختصار آلي لكتاب أيسر التفاسير لأبي بكر الجزائري بترتيب المصحف، وليس نص الكتاب كاملًا. حُذف منه المكرر وأُضيفت "
         "جمل رابطة. قراءة آلية براوي VoxCPM2، والآيات بتلاوة الشيخ سعود الشريم. للاستعمال الشخصي.")


def dates(feed):
    """The date each episode of the feed was first published with."""
    if not Path(feed).exists():
        return {}
    return dict(re.findall(r'<guid[^>]*>([^<]+)</guid><pubDate>([^<]+)</pubDate>', Path(feed).read_text(encoding="utf-8")))


def ready(books, audio):
    """(episode, its file) in order, up to the first with no audio."""
    for book in books:
        for f in sorted((Path(book) / "episodes").glob("ep*.json")):
            episode = json.loads(f.read_text(encoding="utf-8"))
            file = Path(audio) / f"{episode['sura']:03d}-{episode['n']:02d}.mp3"
            if not file.exists():
                return
            yield episode, file


def write(feed, audio, url, cover, books, seconds, now=None):
    now, known, items, new = now or datetime.now(timezone.utc), dates(feed), "", 0
    listed = list(ready(books, audio))
    fresh = sum(f"aysar-{file.stem}" not in known for _, file in listed)
    for e, file in listed:
        name = f"aysar-{file.stem}"
        if name not in known:
            known[name] = format_datetime(now - timedelta(minutes=fresh - new))
            new += 1
        title = escape(e["title"])
        items += f"""<item><title>{title}</title><description>{title}: التلاوة، ثم المعنى المختصر، ثم هداية الآيات.</description>
<enclosure url="{url}/{file.name}" length="{file.stat().st_size}" type="audio/mpeg"/>
<guid isPermaLink="false">{name}</guid><pubDate>{known[name]}</pubDate>
<itunes:season>{e["sura"]}</itunes:season><itunes:episode>{e["n"]}</itunes:episode><itunes:episodeType>full</itunes:episodeType>
<itunes:duration>{seconds(file)}</itunes:duration></item>
"""
    Path(feed).write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
<channel><title>{TITLE}</title><link>https://shamela.ws/book/10088</link><language>ar</language>
<description>{ABOUT}</description>
<itunes:author>أبو بكر الجزائري (مختصر)</itunes:author><itunes:type>serial</itunes:type>
<itunes:image href="{cover}"/>
<itunes:category text="Religion &amp; Spirituality"><itunes:category text="Islam"/></itunes:category>
<itunes:explicit>false</itunes:explicit><itunes:block>Yes</itunes:block>
{items}</channel></rss>
""", encoding="utf-8")
    return len(listed), new


if __name__ == "__main__":
    from mutagen.mp3 import MP3

    feed, audio, url, cover, *books = sys.argv[1:]
    print("episodes %d, new %d" % write(feed, audio, url, cover, books, lambda f: round(MP3(f).info.length)))

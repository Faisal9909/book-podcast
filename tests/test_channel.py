import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from channel import dates, write


class Channel(unittest.TestCase):
    def test_lessons_follow_in_order_and_keep_their_dates(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for sura, count in ((1, 1), (2, 3)):
                (d / str(sura) / "episodes").mkdir(parents=True)
                for n in range(1, count + 1):
                    (d / str(sura) / f"episodes/ep{n:03d}.json").write_text(json.dumps({"n": n, "sura": sura, "title": f"{sura} & {n}"}))
            audio, feed = d / "audio", d / "feed.xml"
            audio.mkdir()
            for name in ("001-01", "002-01", "002-03"):
                (audio / f"{name}.mp3").write_bytes(b"x")
            args = (feed, audio, "https://a", "https://c", [d / "1", d / "2"], lambda f: 9)
            self.assertEqual(write(*args, now=datetime(2027, 1, 1, tzinfo=timezone.utc)), (2, 2))  # 2.3 waits for 2.2
            first = dates(feed)
            (audio / "002-02.mp3").write_bytes(b"x")
            self.assertEqual(write(*args, now=datetime(2027, 1, 2, tzinfo=timezone.utc)), (4, 2))
            self.assertEqual({k: v for k, v in dates(feed).items() if k in first}, first)
            self.assertEqual([i.find("title").text for i in ET.parse(feed).iter("item")], ["1 & 1", "2 & 1", "2 & 2", "2 & 3"])

import gzip
import tempfile
import unittest
from pathlib import Path

from scraper import fetch

FIXTURE = Path(__file__).parent / "fixtures" / "coolpc-2026-12-15.html.gz"


class VisitorIpTest(unittest.TestCase):
    """原價屋把訪客的 IP 印在頁尾，repo 是公開的，存檔前要遮掉。"""

    def saved(self, raw):
        with tempfile.TemporaryDirectory() as folder:
            return gzip.decompress(fetch.save_snapshot(raw, Path(folder), "2026-12-15").read_bytes())

    def test_saved_snapshot_hides_only_the_ip(self):
        page = "WD 4TB, $3990 ◆ ★<br>\nIP：%s \u3000您是第 289 位來賓 \u3000估價時間：2026/12/15 15:33:05"
        for encoding in ("cp950", "utf-8"):
            for ip in ("203.0.113.7", "2001:db8::7f"):
                with self.subTest(encoding=encoding, ip=ip):
                    self.assertEqual(self.saved((page % ip).encode(encoding)), (page % "0.0.0.0").encode(encoding))

    def test_page_without_ip_is_saved_as_is(self):
        raw = "防水 IP68 外接硬碟 1.2.3.4 版".encode("cp950")
        self.assertEqual(self.saved(raw), raw)

    def test_fixture_has_no_real_ip(self):
        raw = gzip.decompress(FIXTURE.read_bytes())
        self.assertIn("IP：0.0.0.0 ".encode("cp950"), raw)


if __name__ == "__main__":
    unittest.main()

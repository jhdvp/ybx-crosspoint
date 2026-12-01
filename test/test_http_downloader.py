from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class HttpDownloaderAuthOutputTest(unittest.TestCase):
  def test_www_authenticate_output_is_cleared_before_clock_gate(self):
    source = (ROOT / "src/network/HttpDownloader.cpp").read_text()
    start = source.index(
        "bool HttpDownloader::fetchUrl(const std::string& url, const DataCallback& onData, const FetchOptions& options)"
    )
    fetch = source[start:source.index("bool HttpDownloader::postForm", start)]
    clear = "if (options.wwwAuthenticateOut) options.wwwAuthenticateOut->clear();"
    self.assertEqual(fetch.count(clear), 1)
    self.assertLess(fetch.index(clear), fetch.index("WifiPowerSaveGuard psGuard;"))
    self.assertLess(fetch.index(clear), fetch.index("tlspolicy::ensureClockFor"))


if __name__ == "__main__":
  unittest.main()

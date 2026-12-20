from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock

from engine import BROWSERS, Cancelled, Job, choose, install, selector, validate


class Quality(unittest.TestCase):
    def test_quality(self):
        self.assertEqual(selector(2160), "bv*[height<=2160]+ba/b[height<=2160]")
        self.assertEqual(selector(1440, True), "bv*[height=1440]+ba/b[height=1440]")
        probe = Mock(side_effect=[{"height": 1080}, {"height": 2160}])
        self.assertEqual(choose("https://youtu.be/example", 2160, probe)["height"], 2160)
        self.assertEqual(probe.call_count, 2)

    def test_no_silent_fallback(self):
        job = Job(Path("."), print)
        job.run = Mock(return_value='{"height":720}')
        with self.assertRaises(Cancelled):
            job.download("https://youtube.com/watch?v=test", 2160, "Firefox", Path("."), lambda *_: None)
        self.assertEqual(job.run.call_count, 2)
        for call in job.run.call_args_list:
            self.assertIn("firefox", call.args[0])
            self.assertIn("-J", call.args[0])

    def test_recheck(self):
        job = Job(Path("."), print)
        job.run = Mock(side_effect=['{"height":720}', '{"height":2160}', ""])
        job.download("https://example.org/a", 2160, BROWSERS[0], Path("."), lambda *_: False)
        self.assertIn(selector(2160, True), job.run.call_args.args[0])

    def test_invalid_inputs(self):
        for url in ["--exec", "file:///test", "http://"]:
            with self.assertRaises(ValueError):
                validate(url)
        with self.assertRaises(ValueError):
            choose("https://example.org/a", 2160, lambda _: {})

    @unittest.skipUnless(os.getenv("YTL_SMOKE"), "requires yt-dlp and ffmpeg")
    def test_hls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            if os.name == "nt":
                tools = root / "tools"
                install(tools, print)
                ff = str(tools / "ffmpeg.exe")
            else:
                tools = root / "tools"
                tools.mkdir()
                for name in ("yt-dlp", "ffmpeg", "deno"):
                    if shutil.which(name):
                        (tools / (name+".exe")).symlink_to(shutil.which(name))
                        (tools / name).symlink_to(shutil.which(name))
                ff = "ffmpeg"
            for name, src, codec in [("v", "color=size=3840x2160:rate=1", ["-c:v","libx264","-preset","ultrafast"]),
                                     ("a", "anullsrc", ["-c:a","aac"])]:
                subprocess.run([ff, "-loglevel", "error", "-f", "lavfi", "-i", src, "-t", "2",
                                *codec, "-f", "hls", name+".m3u8"], cwd=root, check=True)
            (root/"test.m3u8").write_text(
                '#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="audio",DEFAULT=YES,URI="a.m3u8"\n'
                '#EXT-X-STREAM-INF:BANDWIDTH=4000000,RESOLUTION=3840x2160,CODECS="avc1.640033,mp4a.40.2",AUDIO="aud"\nv.m3u8\n')
            with ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=tmp)) as http:
                threading.Thread(target=http.serve_forever, daemon=True).start()
                try:
                    url = f"http://127.0.0.1:{http.server_port}/test.m3u8"
                    Job(tools, print).download(url, 2160, BROWSERS[0], root/"out", self.fail)
                finally:
                    http.shutdown()
            video, = (root/"out").glob("*.mkv")
            result = subprocess.run([ff, "-i", str(video)], capture_output=True)
            self.assertIn(b"3840x2160", result.stderr)
            self.assertIn(b"Audio:", result.stderr)

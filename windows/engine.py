"""Windows x64 downloader. Keep all tool downloads local to the current user."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit
from urllib.request import urlopen
import zipfile

TOOLS = [
    ("yt-dlp.exe", "https://github.com/yt-dlp/yt-dlp/releases/download/2026.12.12/yt-dlp.exe",
     "4ecf269cf8d492df9a1e5c8b52658a2b531bb18cb7739045229707fa3d8c76b6"),
    ("deno.exe", "https://github.com/denoland/deno/releases/download/v2.9.9/deno-x86_64-pc-windows-msvc.zip",
     "efdeb5d780faba02b4af2dddaaae6b360c188f97f0e43774df56e0240b7aeade"),
    ("ffmpeg.exe", "https://files.pythonhosted.org/packages/d9/07/73b19acba7237928a8199c5526d9370b842bf51db457c4cbe835d7d2b9cd/imageio_ffmpeg-0.8.2-py3-none-win_amd64.whl",
     "c5d528e1daa9c17c71d7a600c31e1a0983ca739a20dd014159b2b7431b0b1ea7"),
]
BROWSERS = ("Без cookies", "Firefox", "Chrome", "Edge", "Brave", "Opera")


def install(folder, report):
    folder.mkdir(parents=True, exist_ok=True)
    for name, url, digest in TOOLS:
        target = folder / name
        stamp = folder / (name + ".version")
        if target.is_file() and stamp.exists() and stamp.read_text() == digest:
            continue
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            archive = Path(temp) / "download"
            report("Подготовка " + name)
            with urlopen(url, timeout=60) as response, archive.open("wb") as out:
                shutil.copyfileobj(response, out)
            with archive.open("rb") as src:
                if hashlib.file_digest(src, "sha256").hexdigest() != digest:
                    raise RuntimeError("Не совпала контрольная сумма " + name)
            source = archive
            if not url.endswith(".exe"):
                with zipfile.ZipFile(archive) as z:
                    member, = [p for p in z.namelist() if Path(p).name.startswith(name[:-4])
                               and p.endswith(".exe")]
                    source = Path(temp) / name
                    with z.open(member) as src, source.open("wb") as out:
                        shutil.copyfileobj(src, out)
            source.replace(target)
            stamp.write_text(digest)


def validate(url):
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username is not None:
        raise ValueError("Нужна ссылка HTTP или HTTPS")
    return u.hostname.lower()


def selector(height, exact=False):
    limit = "[height%s%d]" % ("=" if exact else "<=", height)
    return "bv*" + limit + "+ba/b" + limit


def choose(url, wanted, probe):
    host = validate(url)
    youtube = host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")
    info = probe(False)
    if youtube and (info.get("height") or 0) < wanted:
        try:
            other = probe(True)
        except RuntimeError as error:
            if "cookie" in str(error).lower():
                raise
        else:
            if (other.get("height") or 0) > (info.get("height") or 0):
                info = other
    height = info.get("height")
    if not isinstance(height, int) or not 0 < height <= wanted:
        raise ValueError("Не удалось подтвердить разрешение видео")
    return info


class Cancelled(Exception):
    pass


class Job:
    def __init__(self, tools, report):
        self.tools = tools
        self.report = report
        self.stop = threading.Event()
        self.process = None

    def cancel(self):
        self.stop.set()
        p = self.process
        if p and p.poll() is None:
            subprocess.Popen(["taskkill.exe", "/T", "/F", "/PID", str(p.pid)],
                             creationflags=subprocess.CREATE_NO_WINDOW)

    def run(self, args, progress=False):
        if self.stop.is_set():
            raise Cancelled()
        cmd = [str(self.tools / "yt-dlp.exe"), "--ignore-config", "--no-playlist",
               "--no-plugin-dirs", "--encoding", "utf-8", "--ffmpeg-location", str(self.tools),
               "--js-runtimes", "deno:" + str(self.tools / "deno.exe"), *args]
        with tempfile.TemporaryFile() as err:
            with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, stdin=subprocess.DEVNULL,
                                  encoding="utf-8", errors="replace",
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as p:
                self.process = p
                if self.stop.is_set():
                    self.cancel()
                result = ""
                for line in p.stdout:
                    if progress:
                        self.report(line.strip())
                    else:
                        result += line
                p.wait()
                self.process = None
                if self.stop.is_set():
                    raise Cancelled()
                if p.returncode:
                    err.seek(0)
                    error = err.read().decode("utf-8", "replace")
                    if "cookie" in error.lower():
                        raise RuntimeError("Ошибка cookies. Закройте браузер или выберите Firefox.\n" + error[-500:])
                    raise RuntimeError(error[-700:] or "Ошибка yt-dlp")
                return result

    def download(self, url, wanted, browser, dest, confirm):
        validate(url)
        cookies = [] if browser == BROWSERS[0] else ["--cookies-from-browser", browser.lower()]

        def probe(retry):
            self.report("Повторная проверка YouTube…" if retry else "Проверка качества…")
            extra = ["--extractor-args", "youtube:player_client=default,web_embedded"] if retry else []
            raw = self.run([*cookies, *extra, "-J", "-f", selector(wanted), "--", url])
            return json.loads(raw)

        while True:
            info = choose(url, wanted, probe)
            height = info["height"]
            if height == wanted:
                break
            answer = confirm(info.get("title", url), wanted, height)
            if answer is None:
                raise Cancelled()
            if answer:
                break
        dest.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory() as temp:
            metadata = Path(temp) / "info.json"
            metadata.write_text(json.dumps(info), encoding="utf-8")
            self.report("Загрузка %dp…" % height)
            self.run([*cookies, "--load-info-json", str(metadata), "-f", selector(height, True),
                      "--windows-filenames", "--no-overwrites", "--newline", "--progress",
                      "--progress-delta", "0.5", "--progress-template", "%(progress._percent_str)s  %(progress._speed_str)s",
                      "--merge-output-format", "mkv", "-P", str(dest),
                      "-o", "%(title).110B [%(id)s] [%(height)sp].%(ext)s"], True)
        return height

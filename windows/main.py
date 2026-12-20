import os
from pathlib import Path
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from engine import BROWSERS, Cancelled, Job, install, validate


class App:
    def __init__(self, root):
        self.root = root
        root.title("YTLoader  •  Windows")
        root.geometry("860x560")
        root.minsize(740, 460)
        root.configure(bg="#f5f7fb")
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background="#f5f7fb", foreground="#17273c")
        style.configure("Treeview", rowheight=34, fieldbackground="white")
        style.configure("TButton", padding=(12, 7))
        style.configure("Blue.TButton", background="#0767d8", foreground="white")
        style.map("Blue.TButton", background=[("active", "#0055b4")])
        panel = ttk.Frame(root, padding=22)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="YTLoader", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        ttk.Label(panel, text="Вставьте ссылки на видео, каждую с новой строки").pack(anchor="w", pady=(12, 5))
        self.links = tk.Text(panel, height=3, relief="flat", padx=10, pady=8, font=("Segoe UI", 11))
        self.links.pack(fill="x")
        self.links.focus_set()
        row = ttk.Frame(panel)
        row.pack(fill="x", pady=12)
        self.quality = ttk.Combobox(row, state="readonly", width=13,
                                   values=("2160p (4K)", "1440p", "1080p", "720p", "480p"))
        self.quality.current(0)
        self.quality.pack(side="left")
        ttk.Label(row, text="Cookies").pack(side="left", padx=(18, 6))
        self.browser = ttk.Combobox(row, state="readonly", width=14, values=BROWSERS)
        self.browser.current(0)
        self.browser.pack(side="left")
        ttk.Button(row, text="+  Добавить в очередь", style="Blue.TButton", command=self.add).pack(side="right")
        self.path = tk.StringVar(value=str(Path.home() / "Downloads" / "YTLoader"))
        row = ttk.Frame(panel)
        row.pack(fill="x", pady=(0, 12))
        ttk.Entry(row, textvariable=self.path, state="readonly").pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Выбрать папку", command=self.folder).pack(side="left", padx=6)
        ttk.Button(row, text="Открыть", command=self.open_folder).pack(side="left")
        self.list = ttk.Treeview(panel, columns=("url", "quality", "state"), show="headings", selectmode="browse")
        for key, title, size in [("url", "Видео", 340), ("quality", "Выбрано", 90), ("state", "Состояние", 285)]:
            self.list.heading(key, text=title, anchor="w")
            self.list.column(key, width=size)
        self.list.pack(fill="both", expand=True)
        row = ttk.Frame(panel)
        row.pack(fill="x", pady=(12, 0))
        ttk.Button(row, text="Отменить выбранное", command=self.cancel).pack(side="left")
        ttk.Button(row, text="Повторить с текущими настройками", command=self.retry).pack(side="right")
        self.pending = {}
        self.urls = {}
        self.active = None
        self.job = None
        self.tools = Path(os.environ["LOCALAPPDATA"]) / "YTLoader" / "bin"
        root.protocol("WM_DELETE_WINDOW", self.close)

    def folder(self):
        path = filedialog.askdirectory()
        if path:
            self.path.set(path)

    def open_folder(self):
        path = Path(self.path.get())
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(path)

    def add(self):
        urls = [u.strip() for u in self.links.get("1.0", "end").splitlines() if u.strip()]
        try:
            for url in urls:
                validate(url)
        except ValueError as exc:
            return messagebox.showerror("Ссылка", str(exc))
        for url in urls:
            self.enqueue(url)
        self.links.delete("1.0", "end")

    def enqueue(self, url):
        quality = self.quality.get()
        key = self.list.insert("", "end", values=(url, quality, "В очереди"))
        self.urls[key] = url
        self.pending[key] = (url, int(quality.split("p")[0]), self.browser.get(), Path(self.path.get()))
        self.start()

    def cancel(self):
        for key in self.list.selection():
            if key == self.active:
                self.job.cancel()
            elif self.pending.pop(key, None):
                self.list.set(key, "state", "Отменено")

    def retry(self):
        for key in self.list.selection():
            if key != self.active and key not in self.pending:
                self.enqueue(self.urls[key])

    def close(self):
        if self.active:
            if not messagebox.askokcancel("Закрыть YTLoader?", "Текущая загрузка и очередь будут остановлены."):
                return
            self.job.cancel()
        self.root.destroy()

    def start(self):
        if self.active or not self.pending:
            return
        key = self.active = next(iter(self.pending))
        args = self.pending.pop(key)

        def report(text):
            self.root.after(0, self.list.set, key, "state", text)

        def confirm(title, wanted, found):
            ready = threading.Event()
            result = []
            def ask():
                result.append(messagebox.askyesnocancel(
                    "Скачать в меньшем разрешении?",
                    f"{title}\n\nВыбрано {wanted}p, найдено {found}p.\n\nДа — скачать {found}p.\n"
                    "Нет — проверить ещё раз.\nОтмена — пропустить видео."))
                ready.set()
            self.root.after(0, ask)
            ready.wait()
            return result[0]

        def work():
            try:
                install(self.tools, report)
                height = self.job.download(*args, confirm)
                report(f"Готово  ·  {height}p")
            except Cancelled:
                report("Отменено")
            except Exception as exc:
                report("Ошибка")
                self.root.after(0, messagebox.showerror, "YTLoader", str(exc))
            finally:
                self.root.after(0, self.finish)

        self.job = Job(self.tools, report)
        threading.Thread(target=work, daemon=True).start()

    def finish(self):
        self.active = None
        self.start()


if __name__ == "__main__":
    import ctypes
    ctypes.windll.user32.SetProcessDPIAware()
    if getattr(sys, "frozen", False):
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    root = tk.Tk()
    App(root)
    if "--smoke" in sys.argv:
        root.after(300, root.destroy)
    root.mainloop()

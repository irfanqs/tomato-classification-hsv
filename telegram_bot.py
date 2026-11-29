"""Bot Telegram untuk Tomato Sorter.

Perintah:
  /start   daftarkan chat ini untuk menerima notifikasi
  /status  status sistem (kamera, servo, LCD, uptime)
  /hasil   rekap jumlah sortir + pie chart
  /grafik  grafik batang hasil sortir
  /rekap   rekap lengkap sesi ini
  /help    daftar perintah

Bot memakai HTTP Bot API langsung (long polling) di thread terpisah,
jadi tidak menahan loop kamera. Token dibaca dari bot_config.py
atau env TELEGRAM_BOT_TOKEN.
Chat yang menerima notifikasi: env TELEGRAM_CHAT_ID (opsional, pisahkan
dengan koma) ditambah setiap chat yang mengirim /start.
"""

import io
import os
import threading
import time
from datetime import datetime

import requests

import matplotlib
matplotlib.use("Agg")  # tanpa display
import matplotlib.pyplot as plt

LABEL_KEYS = [
    ("UNRIPE (HIJAU)",            "Tomat Mentah",           "🟢", "#4CAF50"),
    ("SEMI-RIPE (KUNING/ORANYE)", "Tomat Setengah Matang",  "🟠", "#FF9800"),
    ("RIPE (MERAH)",              "Tomat Matang",           "🔴", "#E53935"),
]
SHORT_NAME = {"UNRIPE (HIJAU)": "Mentah",
              "SEMI-RIPE (KUNING/ORANYE)": "Setengah Matang",
              "RIPE (MERAH)": "Matang"}


def _fmt_duration(sec):
    sec = int(sec)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def _now_str():
    return datetime.now().strftime("%d/%m/%Y %H:%M:%S")


class SortStats:
    """Penghitung hasil sortir. Aman dipakai dari banyak thread."""

    def __init__(self):
        self._lock = threading.Lock()
        self.start_time = time.time()
        self.counts = {key: 0 for key, *_ in LABEL_KEYS}
        self.success = 0
        self.failed = 0
        self.response_times = []

    def record(self, label, ok, response_sec):
        with self._lock:
            self.counts[label] = self.counts.get(label, 0) + 1
            if ok:
                self.success += 1
            else:
                self.failed += 1
            self.response_times.append(response_sec)

    def snapshot(self):
        with self._lock:
            total = sum(self.counts.values())
            avg = (sum(self.response_times) / len(self.response_times)
                   if self.response_times else 0.0)
            return {
                "counts": dict(self.counts),
                "total": total,
                "success": self.success,
                "failed": self.failed,
                "avg_response": avg,
                "start_time": self.start_time,
            }


class TomatoBot:
    def __init__(self, token, stats, status_provider, chat_ids=None):
        """
        status_provider: fungsi tanpa argumen yang mengembalikan dict
        {"Kamera": bool, "Servo": bool, "LCD": bool}.
        """
        self.api = f"https://api.telegram.org/bot{token}"
        self.stats = stats
        self.status_provider = status_provider
        self.chat_ids = set(chat_ids or [])
        self._offset = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)

    # ---------- lifecycle ----------

    def start(self):
        self._thread.start()
        print(f"[BOT] Telegram bot aktif, {len(self.chat_ids)} chat terdaftar")

    def stop(self):
        self._stop.set()

    # ---------- HTTP ----------

    def _call(self, method, timeout=10, **kwargs):
        try:
            r = requests.post(f"{self.api}/{method}", timeout=timeout, **kwargs)
            return r.json()
        except Exception as e:
            print(f"[BOT] {method} gagal: {e}")
            return None

    def send_text(self, chat_id, text):
        self._call("sendMessage", data={"chat_id": chat_id, "text": text,
                                        "parse_mode": "HTML"})

    def send_photo(self, chat_id, png_bytes, caption=""):
        self._call("sendPhoto", timeout=30,
                   data={"chat_id": chat_id, "caption": caption,
                         "parse_mode": "HTML"},
                   files={"photo": ("chart.png", png_bytes, "image/png")})

    def broadcast(self, text):
        """Kirim ke semua chat terdaftar tanpa menahan pemanggil."""
        def _run():
            for cid in list(self.chat_ids):
                self.send_text(cid, text)
        threading.Thread(target=_run, daemon=True).start()

    # ---------- polling ----------

    def _poll_loop(self):
        while not self._stop.is_set():
            res = self._call("getUpdates", timeout=35,
                             data={"offset": self._offset, "timeout": 30})
            if not res or not res.get("ok"):
                time.sleep(3)
                continue
            for upd in res["result"]:
                self._offset = upd["update_id"] + 1
                msg = upd.get("message") or {}
                text = (msg.get("text") or "").strip()
                chat_id = msg.get("chat", {}).get("id")
                if chat_id and text.startswith("/"):
                    cmd = text.split()[0].split("@")[0].lower()
                    try:
                        self._handle(chat_id, cmd)
                    except Exception as e:
                        print(f"[BOT] Error perintah {cmd}: {e}")
                        self.send_text(chat_id, f"❌ Error: {e}")

    def _handle(self, chat_id, cmd):
        if cmd == "/start":
            self.chat_ids.add(chat_id)
            self.send_text(chat_id, "🍅 <b>TomatoSort Bot</b>\n"
                           "Chat ini terdaftar untuk notifikasi sortir.\n\n"
                           + self._help_text())
        elif cmd == "/help":
            self.send_text(chat_id, self._help_text())
        elif cmd == "/status":
            self.send_text(chat_id, self.status_text())
        elif cmd == "/hasil":
            self.send_photo(chat_id, self._pie_chart(), self.hasil_text())
        elif cmd == "/grafik":
            self.send_photo(chat_id, self._bar_chart(), self.grafik_text())
        elif cmd == "/rekap":
            self.send_text(chat_id, self.rekap_text("📋 <b>REKAP PENYORTIRAN</b>"))
        else:
            self.send_text(chat_id, "Perintah tidak dikenal.\n\n" + self._help_text())

    # ---------- teks ----------

    @staticmethod
    def _help_text():
        return ("<b>Perintah:</b>\n"
                "/status - status sistem\n"
                "/hasil - rekap hasil sortir\n"
                "/grafik - grafik hasil sortir\n"
                "/rekap - rekap lengkap sesi")

    def status_text(self):
        st = self.status_provider()
        snap = self.stats.snapshot()
        icons = {"Kamera": "📷", "Servo": "⚙️", "LCD": "🖥"}
        lines = ["✅ <b>SISTEM SORTIR TOMAT</b>", "🟢 Status : <b>ONLINE</b>", ""]
        for name, ok in st.items():
            lines.append(f"{icons.get(name, '•')} {name:<7}: "
                         f"{'Normal' if ok else 'ERROR'}")
        lines += ["────────────────",
                  f"⏱ Uptime : {_fmt_duration(time.time() - snap['start_time'])}",
                  f"📅 Waktu  : {_now_str()}"]
        return "\n".join(lines)

    def _count_lines(self, snap, with_pct):
        total = snap["total"]
        out = []
        for key, name, icon, _ in LABEL_KEYS:
            n = snap["counts"].get(key, 0)
            pct = f" ({n / total * 100:.0f}%)" if with_pct and total else ""
            out.append(f"{icon} {name}: <b>{n}</b> buah{pct}")
        return out

    def _summary_lines(self, snap):
        total = snap["total"]
        acc = snap["success"] / total * 100 if total else 0
        return [f"📦 Total: <b>{total}</b> buah",
                f"✅ Berhasil: {snap['success']} buah",
                f"❌ Gagal: {snap['failed']} buah",
                f"🎯 Akurasi: {acc:.0f}%"]

    def hasil_text(self):
        snap = self.stats.snapshot()
        return "\n".join(["📊 <b>REKAP HASIL SORTIR</b>",
                          *self._count_lines(snap, False),
                          "────────────────",
                          *self._summary_lines(snap)])

    def grafik_text(self):
        snap = self.stats.snapshot()
        return "\n".join(["📊 <b>Grafik Hasil Penyortiran Tomat</b>",
                          f"Periode: {self._periode(snap)}",
                          *self._count_lines(snap, True),
                          "────────────────",
                          *self._summary_lines(snap),
                          f"⏱ Rata-rata Respon: {snap['avg_response']:.2f} detik"])

    def rekap_text(self, title):
        snap = self.stats.snapshot()
        return "\n".join([title,
                          f"Periode: {self._periode(snap)}",
                          f"Durasi: {_fmt_duration(time.time() - snap['start_time'])}",
                          "",
                          *self._count_lines(snap, True),
                          "────────────────",
                          *self._summary_lines(snap),
                          f"⏱ Rata-rata Respon: {snap['avg_response']:.2f} detik"])

    @staticmethod
    def _periode(snap):
        start = datetime.fromtimestamp(snap["start_time"])
        return f"{start:%d/%m/%Y %H:%M} – {datetime.now():%H:%M}"

    def sort_notification(self, label, ok, response_sec):
        icon = next((i for k, _, i, _ in LABEL_KEYS if k == label), "•")
        direction = {"RIPE (MERAH)": "Kanan",
                     "SEMI-RIPE (KUNING/ORANYE)": "Kiri",
                     "UNRIPE (HIJAU)": "Lurus"}.get(label, "-")
        snap = self.stats.snapshot()
        return (f"{icon} <b>{SHORT_NAME.get(label, label)}</b> → {direction}\n"
                f"Status: {'✅ Berhasil' if ok else '❌ Gagal (servo error)'}\n"
                f"Respon: {response_sec:.2f} detik\n"
                f"Total sortir: {snap['total']} buah")

    # ---------- chart ----------

    def _chart_data(self):
        snap = self.stats.snapshot()
        names = [SHORT_NAME[k] for k, *_ in LABEL_KEYS]
        values = [snap["counts"].get(k, 0) for k, *_ in LABEL_KEYS]
        colors = [c for *_, c in LABEL_KEYS]
        return names, values, colors

    @staticmethod
    def _to_png(fig):
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=120, bbox_inches="tight")
        plt.close(fig)
        return buf.getvalue()

    def _bar_chart(self):
        names, values, colors = self._chart_data()
        fig, ax = plt.subplots(figsize=(6, 4))
        bars = ax.bar(names, values, color=colors)
        ax.bar_label(bars, fontweight="bold")
        ax.set_ylabel("Jumlah (buah)")
        ax.set_title("Grafik Hasil Penyortiran Tomat")
        ax.set_ylim(0, max(values + [1]) * 1.2)
        ax.grid(axis="y", alpha=0.3)
        return self._to_png(fig)

    def _pie_chart(self):
        names, values, colors = self._chart_data()
        fig, ax = plt.subplots(figsize=(5, 5))
        if sum(values) == 0:
            ax.text(0.5, 0.5, "Belum ada data", ha="center", va="center", fontsize=14)
            ax.axis("off")
        else:
            total = sum(values)
            # Buang kategori 0 supaya label tidak menumpuk
            names, values, colors = zip(*[(n, v, c) for n, v, c
                                          in zip(names, values, colors) if v > 0])
            ax.pie(values, labels=names, colors=colors, startangle=90,
                   autopct=lambda p: f"{round(p * total / 100)}\n({p:.0f}%)",
                   textprops={"color": "black"})
            ax.set_title("Rekap Hasil Sortir")
        return self._to_png(fig)


def _load_config():
    """Ambil token & chat id dari bot_config.py (jika ada). Env lebih prioritas."""
    try:
        import bot_config
        return (getattr(bot_config, "TELEGRAM_BOT_TOKEN", ""),
                str(getattr(bot_config, "TELEGRAM_CHAT_ID", "")))
    except ImportError:
        return "", ""


def create_bot(stats, status_provider):
    """Buat bot dari env atau bot_config.py. Kembalikan None jika token tidak ada."""
    cfg_token, cfg_chat = _load_config()
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or cfg_token).strip()
    if not token:
        print("[BOT] Token tidak ditemukan (bot_config.py / TELEGRAM_BOT_TOKEN) "
              "— bot Telegram dinonaktifkan")
        return None
    chat_raw = os.environ.get("TELEGRAM_CHAT_ID") or cfg_chat
    chat_ids = [int(c) for c in chat_raw.split(",") if c.strip()]
    return TomatoBot(token, stats, status_provider, chat_ids)

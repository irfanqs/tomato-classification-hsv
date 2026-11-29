"""Tes bot Telegram tanpa kamera, servo, atau LCD.

Script ini mensimulasikan tomat yang disortir secara acak, jadi semua fitur
bot bisa dicoba: notifikasi tiap sortir, /status, /hasil, /grafik, /rekap,
dan rekap akhir saat program dihentikan.

Pakai:
  TELEGRAM_BOT_TOKEN=xxx python demo_bot.py
  TELEGRAM_BOT_TOKEN=xxx python demo_bot.py --interval 3 --prefill 100

Opsi:
  --interval N   detik antar sortir simulasi (default 5)
  --prefill N    isi N data awal supaya grafik langsung terisi (default 0)
  --no-notify    jangan kirim notifikasi tiap sortir

Tekan Ctrl+C untuk berhenti; rekap akhir dikirim ke Telegram.
"""

import argparse
import random
import time

from telegram_bot import SortStats, create_bot, LABEL_KEYS

LABELS = [key for key, *_ in LABEL_KEYS]
FAIL_RATE = 0.03  # peluang simulasi servo error


def fake_sort():
    label = random.choice(LABELS)
    # Hijau lewat lurus tanpa servo, jadi tidak pernah gagal
    ok = label == "UNRIPE (HIJAU)" or random.random() > FAIL_RATE
    response = random.uniform(0.5, 1.2)
    return label, ok, response


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--prefill", type=int, default=0)
    parser.add_argument("--no-notify", action="store_true")
    args = parser.parse_args()

    stats = SortStats()
    for _ in range(args.prefill):
        stats.record(*fake_sort())

    bot = create_bot(stats, lambda: {"Kamera": True, "Servo": True, "LCD": True})
    if bot is None:
        raise SystemExit("Isi TELEGRAM_BOT_TOKEN di bot_config.py dulu. Atau:\n"
                         "  TELEGRAM_BOT_TOKEN=xxx python demo_bot.py")
    bot.start()
    bot.broadcast("🟢 <b>Sistem sortir tomat ONLINE</b> (mode demo)")

    print(f"[DEMO] Kirim /start ke bot. Sortir simulasi tiap {args.interval}s. "
          "Ctrl+C untuk berhenti.")
    try:
        while True:
            time.sleep(args.interval)
            label, ok, response = fake_sort()
            stats.record(label, ok, response)
            print(f"[DEMO] {label:<26} ok={ok} respon={response:.2f}s "
                  f"total={stats.snapshot()['total']}")
            if not args.no_notify:
                bot.broadcast(bot.sort_notification(label, ok, response))
    except KeyboardInterrupt:
        print("\n[DEMO] Berhenti, kirim rekap akhir...")
        text = bot.rekap_text("🏁 <b>REKAP AKHIR PENYORTIRAN</b>")
        for cid in list(bot.chat_ids):
            bot.send_text(cid, text)
        bot.stop()


if __name__ == "__main__":
    main()

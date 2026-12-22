"""Tes servo terpisah dari program utama.

Jalankan di Raspi:
    python3 test_servo.py          # tes kedua servo (GPIO17 & GPIO27)
    python3 test_servo.py 17       # tes satu pin saja

Servo harus bergerak: tengah -> 0 derajat -> tengah -> 180 derajat -> tengah.
Kalau di terminal semua "OK" tapi servo diam, masalahnya di kabel / power,
bukan di program.
"""
import sys
import time

try:
    import RPi.GPIO as GPIO
except ImportError as e:
    sys.exit(f"[X] RPi.GPIO tidak bisa di-import: {e}")

PINS = [int(p) for p in sys.argv[1:]] or [17, 27]   # nomor BCM, bukan nomor kaki fisik
PHYSICAL = {17: 11, 27: 13}

try:
    with open("/proc/device-tree/model") as f:
        print(f"[i] Board  : {f.read().strip(chr(0))}")
except OSError:
    pass
print(f"[i] RPi.GPIO: {getattr(GPIO, 'VERSION', '?')}")

GPIO.setmode(GPIO.BCM)
GPIO.setwarnings(False)

try:
    for pin in PINS:
        print(f"\n=== Tes servo di GPIO{pin} (kaki fisik {PHYSICAL.get(pin, '?')}) ===")
        GPIO.setup(pin, GPIO.OUT)
        pwm = GPIO.PWM(pin, 50)
        pwm.start(7.5)
        for name, dc in [("tengah", 7.5), ("0 derajat", 2.5), ("tengah", 7.5),
                         ("180 derajat", 12.5), ("tengah", 7.5)]:
            print(f"  -> {name:<12} (duty {dc}%)")
            pwm.ChangeDutyCycle(dc)
            time.sleep(1.0)
        pwm.stop()
        print(f"  OK: sinyal PWM terkirim ke GPIO{pin}")
except Exception as e:
    print(f"[X] Error: {e}")
finally:
    GPIO.cleanup()

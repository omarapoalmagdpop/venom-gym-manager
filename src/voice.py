# -*- coding: utf-8 -*-
"""
voice.py — التعليق الصوتي عند تسجيل الحضور
=========================================
الأولوية:
  1. ملف صوتي مخصص في مجلد sounds/  ← أفضل (بصوتك)
  2. gTTS عبر الإنترنت               ← fallback تلقائي

مجلد الملفات الصوتية:  sounds/
الملفات المطلوبة (MP3 أو WAV):
  success.wav / .mp3        — "أهلاً، اشتراكك ساري"
  warning.wav / .mp3        — "تنبيه: اشتراكك على وشك الانتهاء"
  expired.wav / .mp3        — "تنبيه! اشتراكك منتهي، يرجى التجديد"
  frozen.wav  / .mp3        — "تنبيه! اشتراكك مجمد"
  expired_debt.wav / .mp3   — "تنبيه! اشتراكك منتهي ولديه متأخرات"
"""

import threading
import queue
import time
from pathlib import Path
import winsound
import subprocess
import os

import sys

WARN_DAYS = 5

if getattr(sys, 'frozen', False):
    # Try next to the EXE first (for custom user recordings next to the installed app)
    _exe_sounds = Path(sys.executable).parent / "sounds"
    if _exe_sounds.exists():
        SOUNDS_DIR = _exe_sounds
    else:
        # Fallback to bundled sounds in sys._MEIPASS
        SOUNDS_DIR = Path(sys._MEIPASS) / "sounds"
else:
    _parent = Path(__file__).parent
    if _parent.name == "src":
        SOUNDS_DIR = _parent.parent / "sounds"
    else:
        SOUNDS_DIR = _parent / "sounds"

CACHE_DIR  = SOUNDS_DIR / "_cache"

# نبحث عن WAV أولا لأن winsound يشغله فورا وبدون أي برامج خارجية
_SOUND_FILES = {
    "success":      ["success.wav",      "success.mp3"],
    "warning":      ["warning.wav",      "warning.mp3"],
    "expired":      ["expired.wav",      "expired.mp3"],
    "frozen":       ["frozen.wav",       "frozen.mp3"],
    "expired_debt": ["expired_debt.wav", "expired_debt.mp3"],
    "duplicate":    ["duplicate.wav",    "duplicate.mp3"],
}

# ─── Queue للتشغيل المتسلسل ───────────────────────────────────────────────────
_play_queue: queue.Queue = queue.Queue()
_worker_started = False

def _play_worker():
    while True:
        task = _play_queue.get()
        if task is None:
            break
        try:
            task()
        except Exception:
            pass
        finally:
            _play_queue.task_done()

def _start_worker():
    global _worker_started
    if not _worker_started:
        threading.Thread(target=_play_worker, daemon=True).start()
        _worker_started = True

def _enqueue(fn):
    _start_worker()
    _play_queue.put(fn)

# ─── تشغيل ملف صوتي ─────────────────────────────────────────────────────────

def _play_file(path: Path) -> bool:
    """
    يشغل الملف الصوتي.
    - يدعم كشف الصيغة الحقيقية للملفات تلقائياً (حتى لو تم تغيير الامتداد يدوياً).
    - يستعمل ctypes winmm (MCI) للتشغيل الفوري وبدون ضوضاء أو تأخير.
    - يحتوي على fallback لـ winsound و PowerShell في حالة فشل MCI.
    """
    abs_path = str(path.resolve())
    ext = path.suffix.lower()
    
    # الكشف عن الصيغة الفعلية لمحتوى الملف
    actual_ext = ext
    try:
        with open(path, "rb") as f:
            header = f.read(4)
        if header.startswith(b"RIFF"):
            actual_ext = ".wav"
        elif header.startswith(b"ID3") or header.startswith(b"\xff\xfb") or header.startswith(b"\xff\xf3") or header.startswith(b"\xff\xf2"):
            actual_ext = ".mp3"
    except Exception:
        pass

    play_path = abs_path
    # إذا كان هناك اختلاف بين المحتوى والامتداد، ننسخ الملف للمجلد المؤقت بالامتداد الصحيح
    if actual_ext != ext:
        try:
            cache_dir = path.parent / "_cache"
            cache_dir.mkdir(exist_ok=True)
            temp_path = cache_dir / f"temp_play_{path.stem}{actual_ext}"
            import shutil
            shutil.copy2(path, temp_path)
            play_path = str(temp_path.resolve())
            ext = actual_ext
        except Exception:
            pass

    # 1. التشغيل عبر ctypes winmm (MCI) — الأفضل والأنقى صوتاً
    try:
        import ctypes
        alias = "gym_sound"
        ctypes.windll.winmm.mciSendStringW(f"close {alias}", None, 0, 0)
        
        # محاولة فتح الملف كمشغل ميديا عام (يدعم WAV و MP3)
        open_cmd = f'open "{play_path}" type mpegvideo alias {alias}'
        res = ctypes.windll.winmm.mciSendStringW(open_cmd, None, 0, 0)
        if res != 0:
            # محاولة احتياطية كـ waveaudio
            open_cmd = f'open "{play_path}" type waveaudio alias {alias}'
            res = ctypes.windll.winmm.mciSendStringW(open_cmd, None, 0, 0)
            
        if res == 0:
            # تشغيل مع الانتظار لحين الانتهاء لمنع تداخل الأصوات
            ctypes.windll.winmm.mciSendStringW(f"play {alias} wait", None, 0, 0)
            ctypes.windll.winmm.mciSendStringW(f"close {alias}", None, 0, 0)
            return True
    except Exception:
        pass

    # 2. Fallback: التشغيل عبر winsound (لملفات WAV فقط)
    if ext == ".wav":
        try:
            import winsound
            winsound.PlaySound(play_path, winsound.SND_FILENAME)
            return True
        except Exception:
            pass
    
    # 3. Fallback: التشغيل عبر PowerShell مخفي
    try:
        CREATE_NO_WINDOW = 0x08000000
        ps = (
            f'Add-Type -AssemblyName presentationCore; '
            f'$mp = New-Object system.windows.media.mediaplayer; '
            f'$mp.open([uri]"{play_path}"); '
            f'$mp.Play(); '
            f'Start-Sleep -Seconds 6; '
            f'$mp.Stop(); $mp.Close()'
        )
        import subprocess
        proc = subprocess.Popen(
            ['powershell', '-WindowStyle', 'Hidden', '-Command', ps],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW
        )
        proc.wait()
        return True
    except Exception:
        pass

    return False

# ─── gTTS Fallback ────────────────────────────────────────────────────────────

def _play_gtts(text: str) -> bool:
    """Fallback: توليد صوت عربي عبر Google TTS مع cache."""
    try:
        from gtts import gTTS
        safe_name = "".join(c if c.isalnum() else "_" for c in text)[:40]
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache_file = CACHE_DIR / f"{safe_name}.mp3"
        if not cache_file.exists():
            gTTS(text=text, lang="ar", slow=False).save(str(cache_file))
        return _play_file(cache_file)
    except Exception:
        return False

def _play_key(key: str, gtts_text: str):
    """شغّل: ملف مخصص أولاً، وإلا gTTS."""
    # ابحث عن الملف المخصص (صوتك)
    for filename in _SOUND_FILES.get(key, []):
        p = SOUNDS_DIR / filename
        if p.exists():
            if _play_file(p):
                return
    # fallback — gTTS
    _play_gtts(gtts_text)

# ─── الدوال العامة ────────────────────────────────────────────────────────────

def _play_alarm_beep():
    """تشغيل نغمة إنذار إلكترونية سريعة (طوط طوط) للتنبيه."""
    try:
        import winsound
        import time
        winsound.Beep(1000, 150)
        time.sleep(0.08)
        winsound.Beep(1000, 150)
        time.sleep(0.2) # وقت قصير قبل بدء الصوت
    except Exception:
        pass

def announce_success(member_name: str, days_left, sessions_left=None, visits_today=1):
    """اشتراك ساري — صوت فقط بدون نغمة."""
    def _task():
        if sessions_left is not None:
            if sessions_left <= 2:
                _play_key("warning",
                          f"أهلاً {member_name}، اشتراكك ساري. "
                          f"تنبيه: متبقي {sessions_left} حصص فقط.")
            else:
                _play_key("success",
                          f"أهلاً {member_name}، اشتراكك ساري. "
                          f"متبقي {sessions_left} حصص.")
        elif days_left is not None and days_left <= WARN_DAYS:
            _play_key("warning",
                      f"أهلاً {member_name}، اشتراكك ساري. "
                      f"تنبيه: تبقى {days_left} أيام فقط.")
        else:
            _play_key("success", f"أهلاً {member_name}، اشتراكك ساري.")
    _enqueue(_task)

def announce_expired(member_name: str):
    """اشتراك منتهي — نغمة إنذار ثم صوت."""
    def _task():
        _play_alarm_beep()
        _play_key("expired",
                  f"تنبيه! اشتراك {member_name} منتهي. يرجى التجديد.")
    _enqueue(_task)

def announce_sessions_expired(member_name: str):
    """انتهت حصص الاشتراك — نغمة إنذار ثم صوت."""
    def _task():
        _play_alarm_beep()
        _play_key("expired",
                  f"تنبيه! نفدت حصص اشتراك {member_name}، يرجى التجديد.")
    _enqueue(_task)

def announce_frozen(member_name: str):
    """اشتراك مجمد — نغمة إنذار ثم صوت."""
    def _task():
        _play_alarm_beep()
        _play_key("frozen", f"تنبيه! اشتراك {member_name} مجمد.")
    _enqueue(_task)

def announce_duplicate(member_name: str):
    """زيارة مكررة — نغمة إنذار ثم صوت."""
    def _task():
        _play_alarm_beep()
        _play_key("duplicate",
                  f"تنبيه! تم تسجيل حضور {member_name} بالفعل اليوم.")
    _enqueue(_task)

def announce_not_found():
    """باركود غير موجود — لا صوت ولا نغمة."""
    pass

def announce_expired_debt(member_name: str):
    """اشتراك منتهي + دين — نغمة إنذار ثم صوت."""
    def _task():
        _play_alarm_beep()
        _play_key("expired_debt",
                  f"تنبيه! اشتراك {member_name} منتهي ولديه متأخرات.")
    _enqueue(_task)


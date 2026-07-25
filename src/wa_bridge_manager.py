
"""
wa_bridge_manager.py — مدير جسر الواتساب الصامت
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
يُشغِّل خادم Node.js في الخلفية، ويوفر:
  - start_bridge()         : تشغيل الخادم (مرة واحدة عند إقلاع البرنامج)
  - stop_bridge()          : إيقاف الخادم عند إغلاق البرنامج
  - get_status()           : حالة الاتصال (connected / qr_needed / loading / offline)
  - get_qr_base64()        : صورة QR Code بصيغة base64 لعرضها في الواجهة
  - send_silent(phone, msg): إرسال رسالة صامتة عبر الجسر
  - is_ready()             : هل الواتساب جاهز للإرسال؟
"""

import os
import sys
import json
import time
import subprocess
import threading
import urllib.request
import urllib.error
from pathlib import Path

# ── إعدادات ────────────────────────────────────────────────────────────────────
BRIDGE_PORT    = 3210
BRIDGE_URL     = f"http://127.0.0.1:{BRIDGE_PORT}"
# إذا كان هذا الملف داخل مجلد src/، فإن مجلد الجسر يقع في المجلد الأب
_parent = Path(__file__).parent
if _parent.name == "src":
    BRIDGE_DIR = _parent.parent / "wa_bridge"
else:
    BRIDGE_DIR = _parent / "wa_bridge"
NODE_SCRIPT    = BRIDGE_DIR / "index.js"

# ── حالة داخلية ───────────────────────────────────────────────────────────────
_bridge_process: subprocess.Popen = None
_bridge_lock    = threading.Lock()
_bridge_log_file = None


# ══════════════════════════════════════════════════════════════════════════════
# الدوال المساعدة الداخلية
# ══════════════════════════════════════════════════════════════════════════════

def _find_node() -> str:
    """إيجاد مسار Node.js على الجهاز."""
    candidates = [
        r"C:\Program Files\nodejs\node.exe",
        r"C:\Program Files (x86)\nodejs\node.exe",
        "node",  # إذا كان في PATH
    ]
    for c in candidates:
        try:
            result = subprocess.run(
                [c, "--version"],
                capture_output=True, text=True, timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
            if result.returncode == 0:
                return c
        except Exception:
            continue
    return None


def _http_get(endpoint: str, timeout: int = 5) -> dict | None:
    """إرسال طلب GET للجسر وإرجاع الرد كـ dict."""
    try:
        req = urllib.request.Request(f"{BRIDGE_URL}{endpoint}")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except Exception:
        return None


def _http_post(endpoint: str, data: dict, timeout: int = 10) -> dict | None:
    """إرسال طلب POST للجسر وإرجاع الرد كـ dict."""
    try:
        payload = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(
            f"{BRIDGE_URL}{endpoint}",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except Exception:
        return None


# ══════════════════════════════════════════════════════════════════════════════
# الدوال العامة
# ══════════════════════════════════════════════════════════════════════════════

def start_bridge() -> bool:
    """
    تشغيل خادم Node.js في الخلفية (مرة واحدة فقط).
    يُستدعى عند إقلاع البرنامج الرئيسي.
    يُرجع True إذا تم التشغيل بنجاح أو كان يعمل بالفعل.
    """
    global _bridge_process, _bridge_log_file

    # تحقق إذا كان الجسر يعمل بالفعل
    if _http_get("/status", timeout=2) is not None:
        return True  # يعمل بالفعل

    node_exe = _find_node()
    if not node_exe:
        print("[WA-Bridge] ⚠️  Node.js غير مثبت على هذا الجهاز.")
        return False

    if not NODE_SCRIPT.exists():
        print(f"[WA-Bridge] ⚠️  ملف الجسر غير موجود: {NODE_SCRIPT}")
        return False

    try:
        flags = 0
        if sys.platform == "win32":
            # CREATE_NO_WINDOW: يعمل في الخلفية بدون أي نافذة CMD تظهر للمستخدم
            flags = subprocess.CREATE_NO_WINDOW

        # توجيه مخرجات Node.js إلى ملف سجل لمراقبة أخطاء الاتصال أو تعليق الجسر
        log_dir = Path("logs")
        log_dir.mkdir(exist_ok=True)
        _bridge_log_file = open(log_dir / "wa_bridge.log", "ab")

        with _bridge_lock:
            # تمرير مسار مجلد المشروع الرئيسي للجسر لتحديد مكان ملفات السجل بشكل صحيح
            env = os.environ.copy()
            env["PROJECT_ROOT"] = os.path.abspath(str(BRIDGE_DIR.parent))
            _bridge_process = subprocess.Popen(
                [node_exe, str(NODE_SCRIPT)],
                cwd=str(BRIDGE_DIR),
                stdout=_bridge_log_file,
                stderr=_bridge_log_file,
                creationflags=flags,
                env=env
            )

        # انتظر حتى يبدأ الخادم (10 ثوانٍ كحد أقصى)
        for _ in range(20):
            time.sleep(0.5)
            if _http_get("/status", timeout=2) is not None:
                print("[WA-Bridge] ✅ الجسر يعمل في الخلفية بنجاح.")
                return True

        print("[WA-Bridge] ⚠️  الجسر بدأ لكن لم يستجب في الوقت المحدد.")
        return False

    except Exception as e:
        print(f"[WA-Bridge] ❌ خطأ في تشغيل الجسر: {e}")
        return False


def stop_bridge():
    """إيقاف خادم Node.js عند إغلاق البرنامج."""
    global _bridge_process, _bridge_log_file
    with _bridge_lock:
        if _bridge_process and _bridge_process.poll() is None:
            try:
                _bridge_process.terminate()
                _bridge_process.wait(timeout=5)
            except Exception:
                try:
                    _bridge_process.kill()
                except Exception:
                    pass
            _bridge_process = None
            print("[WA-Bridge] تم إيقاف الجسر.")
        
        # إغلاق ملف السجل بشكل نظيف
        if _bridge_log_file:
            try:
                _bridge_log_file.close()
            except Exception:
                pass
            _bridge_log_file = None


def get_status() -> str:
    """
    إرجاع حالة اتصال الواتساب:
      'connected'    — متصل وجاهز للإرسال
      'qr_needed'    — في انتظار مسح QR
      'loading'      — جارٍ التحميل
      'offline'      — الجسر غير مشغَّل
    """
    data = _http_get("/status", timeout=3)
    if data is None:
        return "offline"
    return data.get("status", "offline")


def is_ready() -> bool:
    """هل الواتساب متصل وجاهز للإرسال الفوري؟"""
    data = _http_get("/status", timeout=3)
    if data is None:
        return False
    return data.get("ready", False)


def get_qr_base64() -> str | None:
    """
    إرجاع صورة QR Code بصيغة base64 PNG لعرضها في الواجهة.
    يُرجع None إذا كان الواتساب متصلاً أو الجسر غير جاهز.
    """
    data = _http_get("/qr", timeout=5)
    if data is None:
        return None
    return data.get("qr")  # None إذا لم يكن QR جاهزاً


def get_qr_raw() -> str | None:
    """
    إرجاع النص الخام للـ QR Code لعرضه كـ QR في كونسول البايثون (CLI).
    يُرجع None إذا كان الواتساب متصلاً أو الجسر غير جاهز.
    """
    data = _http_get("/qr", timeout=5)
    if data is None:
        return None
    return data.get("raw")  # None إذا لم يكن QR جاهزاً


def send_silent(phone: str, message: str, file_path: str = None, skip_if_chatted: bool = False) -> tuple[bool, str]:
    """
    إرسال رسالة واتساب صامتة واحدة عبر الجسر مع إمكانية إرفاق ملف.
    يُرجع (True, رسالة_نجاح/حالة_تخطي) أو (False, رسالة_خطأ).
    """
    if not is_ready():
        return False, "الجسر الصامت غير متصل — قم بمسح QR Code أولاً"

    payload = {"phone": phone, "message": message}
    if file_path:
        import os
        payload["filePath"] = os.path.abspath(file_path)
    if skip_if_chatted:
        payload["skipIfChatted"] = True

    data = _http_post("/send", payload, timeout=150)
    if data is None:
        return False, "لم يستجب جسر الواتساب"

    status = data.get("status")
    if status == "success":
        return True, data.get("message", "تم الإرسال")
    elif status == "skipped":
        return True, "skipped"
    else:
        return False, data.get("message", "خطأ غير معروف")


def send_bulk_silent(
    messages: list[dict],
    min_delay: int = 3,
    max_delay: int = 9,
    batch_size: int = 10,
    file_path: str = None
) -> tuple[bool, str]:
    """
    إرسال مجمع ذكي عبر الجسر مع حماية Anti-Ban وإمكانية إرفاق ملف.
    
    messages: قائمة من { "phone": "...", "message": "..." }
    min_delay / max_delay: نطاق التأخير العشوائي بالثوانٍ بين كل رسالة
    batch_size: عدد الرسائل قبل أخذ استراحة أطول (15-25 ثانية)
    file_path: مسار الملف المراد إرساله مع الرسائل (اختياري)
    
    يُرجع الطلب فوراً (fire-and-forget) — الجسر يرسل في الخلفية.
    """
    if not is_ready():
        return False, "الجسر الصامت غير متصل — قم بمسح QR Code أولاً"

    if not messages:
        return False, "قائمة الرسائل فارغة"

    payload = {
        "messages":   messages,
        "min_delay":  min_delay,
        "max_delay":  max_delay,
        "batch_size": batch_size,
    }
    if file_path:
        import os
        payload["filePath"] = os.path.abspath(file_path)

    data = _http_post("/send_bulk", payload, timeout=10)
    if data is None:
        return False, "لم يستجب جسر الواتساب"

    if data.get("status") == "accepted":
        return True, data.get("message", f"بدأ الإرسال لـ {len(messages)} رسالة")
    else:
        return False, data.get("message", "خطأ غير معروف")


def logout_bridge() -> bool:
    """قطع الاتصال بالواتساب وحذف الجلسة المحفوظة."""
    data = _http_post("/logout", {}, timeout=10)
    return data is not None and data.get("status") == "success"

"""
api_server.py — خادم واجهة البرمجيات (REST API) لنظام Venom System
لتشغيل السيرفر: python api_server.py
"""

import os
import sqlite3
import socket
import hashlib
import secrets
from datetime import datetime, date, timedelta
from functools import wraps
from flask import Flask, jsonify, request

app = Flask(__name__)

import sys

# إضافة مجلد src لمسار البحث عن الملفات والموديلات البرمجية
_root_dir = os.path.dirname(os.path.abspath(__file__))
_src_dir = os.path.join(_root_dir, "src")
if os.path.exists(_src_dir) and _src_dir not in sys.path:
    sys.path.insert(0, _src_dir)

# منع انهيار البرنامج عند طباعة الإيموجي أو الحروف الخاصة في شاشات ويندوز (CMD/PowerShell) التي لا تدعمها
try:
    sys.stdout.reconfigure(errors='replace')
    sys.stderr.reconfigure(errors='replace')
except Exception:
    pass

# تحديد مسار قاعدة البيانات بشكل مرن وذكي
if getattr(sys, 'frozen', False):
    base_dir = os.path.dirname(sys.executable)
else:
    base_dir = os.path.dirname(os.path.abspath(__file__))

# المحاولات الممكنة للعثور على قاعدة البيانات
db_paths_to_try = [
    os.path.join(base_dir, "gym_manager.db"),
    os.path.join(base_dir, "Venom System", "gym_manager.db"),
    os.path.join(os.path.dirname(base_dir), "gym_manager.db")
]

def is_valid_db(path):
    if not os.path.exists(path):
        return False
    try:
        conn = sqlite3.connect(path)
        c = conn.cursor()
        c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='settings'")
        exists = c.fetchone() is not None
        conn.close()
        return exists
    except Exception:
        return False

# 1. البحث عن قاعدة بيانات صالحة ومكتملة الجداول أولاً
DB_PATH = None
for path in db_paths_to_try:
    if is_valid_db(path):
        DB_PATH = path
        break

# 2. إذا لم نجد قاعدة بيانات صالحة، نبحث عن أي ملف موجود حتى لو كان غير مكتمل
if DB_PATH is None:
    for path in db_paths_to_try:
        if os.path.exists(path):
            DB_PATH = path
            break

# 3. إذا لم يوجد أي ملف على الإطلاق، نستخدم المسار الافتراضي
if DB_PATH is None:
    DB_PATH = db_paths_to_try[0]




def get_db_connection():
    """إنشاء اتصال آمن وخاص بكل طلب بقاعدة البيانات"""
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn

# تفعيل CORS يدوياً لضمان عمل السيرفر بدون الحاجة لتثبيت مكتبات إضافية
@app.after_request
def after_request(response):
    # Allow local development and mobile app origins, restrict wildcard to mitigate risk
    origin = request.headers.get('Origin')
    if origin and (origin.startswith('http://localhost') or origin.startswith('http://127.0.0.1') or origin.startswith('file://') or origin.startswith('capacitor://') or origin.startswith('http://ionic://')):
        response.headers.add("Access-Control-Allow-Origin", origin)
    else:
        # Fallback for old clients, but ideally we shouldn't use '*'
        response.headers.add("Access-Control-Allow-Origin", "*")
        
    response.headers.add("Access-Control-Allow-Headers", "Content-Type,Authorization")
    response.headers.add("Access-Control-Allow-Methods", "GET,PUT,POST,DELETE,OPTIONS")
    return response

# مساعد لتحويل نتائج قاعدة البيانات إلى Dict
def row_to_dict(row):
    return dict(row) if row else None

def get_local_ip():
    """الحصول على عنوان الـ IP المحلي للكمبيوتر على الشبكة"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")

def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()

def _audit(c, staff_name: str, action: str, target: str = "", details: str = ""):
    c.execute("""
        INSERT INTO audit_log (timestamp, staff_name, action, target, details)
        VALUES (?, ?, ?, ?, ?)
    """, (_now(), staff_name, action, target, details))

def update_shift_totals(c, shift_id):
    if not shift_id:
        return
    c.execute("""
        UPDATE shifts
        SET total_gym = (SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE shift_id = ? AND section = 'gym'),
            total_physio = (SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE shift_id = ? AND section = 'physio'),
            total_pos = (SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE shift_id = ? AND section = 'pos'),
            live_updated_at = ?
        WHERE id = ?
    """, (shift_id, shift_id, shift_id, _now(), shift_id))

# ── REST API KEY SECURITY MIDDLEWARE ─────────────────────────────────────────
def require_api_key(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if request.method == "OPTIONS":
            return jsonify({"status": "success"}), 200
            
        token = None
        if "Authorization" in request.headers:
            auth_header = request.headers["Authorization"].split(" ")
            if len(auth_header) == 2 and auth_header[0] == "Bearer":
                token = auth_header[1]
                
        # Read stored token from settings
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("SELECT value FROM settings WHERE key='api_secret_token'")
        row = c.fetchone()
        
        if not row:
            # Generate a new token if not present
            expected_token = secrets.token_hex(16)
            c.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('api_secret_token',?)", (expected_token,))
            conn.commit()
        else:
            expected_token = row[0]
            
        conn.close()
        
        if not token or token != expected_token:
            return jsonify({"status": "error", "message": "Unauthorized API Access"}), 401
            
        return f(*args, **kwargs)
    return decorated

# ── 1. نقطة اختبار السيرفر (مفتوحة للجميع) ──────────────────────────────────
@app.route("/", methods=["GET"])
def index():
    # Get or generate API secret token
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT value FROM settings WHERE key='api_secret_token'")
    row = c.fetchone()
    if not row:
        token = secrets.token_hex(16)
        c.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('api_secret_token',?)", (token,))
        conn.commit()
    else:
        token = row[0]
    
    c.execute("SELECT value FROM settings WHERE key='gym_name'")
    gym_row = c.fetchone()
    gym_name = gym_row[0] if gym_row else "Omar Gym"
    conn.close()

    return jsonify({
        "status": "success",
        "message": "Venom System Mobile API is running!",
        "database_connected": os.path.exists(DB_PATH),
        "local_ip": get_local_ip(),
        "port": 5000,
        "gym_name": gym_name
    })

# ── 2. الربط السهل للموبايل (Pairing Info) ────────────────────────────────────
@app.route("/api/setup/pair", methods=["POST"])
def setup_pair():
    data = request.json or {}
    password = data.get("owner_password", "").strip()
    
    if not password:
        return jsonify({"status": "error", "message": "يجب إدخال كلمة مرور المالك"}), 400
        
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT value FROM settings WHERE key='owner_pass_hash'")
    row = c.fetchone()
    stored_hash = row[0] if row else None
    
    if not stored_hash or _hash(password) != stored_hash:
        conn.close()
        return jsonify({"status": "error", "message": "كلمة مرور المالك غير صحيحة"}), 401
        
    c.execute("SELECT value FROM settings WHERE key='api_secret_token'")
    token_row = c.fetchone()
    token = token_row[0] if token_row else None
    
    c.execute("SELECT value FROM settings WHERE key='gym_name'")
    gym_row = c.fetchone()
    gym_name = gym_row[0] if gym_row else "Omar Gym"
    conn.close()
    
    return jsonify({
        "status": "success",
        "api_secret_token": token,
        "gym_name": gym_name,
        "local_ip": get_local_ip()
    })

# ── 3. تسجيل دخول الموظفين والورديات ──────────────────────────────────────────
@app.route("/api/auth/login", methods=["POST"])
@require_api_key
def auth_login():
    data = request.json or {}
    name = data.get("username", "").strip()
    pin = data.get("pin", "").strip()
    
    if not name or not pin:
        return jsonify({"status": "error", "message": "الاسم والـ PIN مطلوبين"}), 400
        
    pin_hash = _hash(pin)
    
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT name, role FROM staff WHERE name=? AND pin=?", (name, pin_hash))
    staff = c.fetchone()
    
    if not staff:
        conn.close()
        return jsonify({"status": "error", "message": "الاسم أو الـ PIN غير صحيح"}), 401
        
    # Resolve or create active shift
    c.execute("SELECT id FROM shifts WHERE staff_name = ? AND closed = 0 ORDER BY id DESC LIMIT 1", (name,))
    shift_row = c.fetchone()
    
    if shift_row:
        shift_id = shift_row["id"]
    else:
        c.execute("INSERT INTO shifts (staff_name, login_time, closed) VALUES (?, ?, 0)", (name, _now()))
        conn.commit()
        shift_id = c.lastrowid
        _audit(c, name, "فتح وردية جديدة (موبايل)", f"ID={shift_id}")
        conn.commit()
        
    conn.close()
    return jsonify({
        "status": "success",
        "staff_name": staff["name"],
        "role": staff["role"],
        "shift_id": shift_id
    })

# ── 4. التحقق من كلمة مرور المالك ────────────────────────────────────────────
@app.route("/api/auth/owner", methods=["POST"])
@require_api_key
def auth_owner():
    data = request.json or {}
    password = data.get("password", "").strip()
    
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT value FROM settings WHERE key='owner_pass_hash'")
    row = c.fetchone()
    conn.close()
    
    stored_hash = row[0] if row else None
    if not stored_hash or _hash(password) != stored_hash:
        return jsonify({"status": "error", "message": "كلمة مرور غير صحيحة"}), 401
        
    return jsonify({"status": "success", "message": "تم التحقق بنجاح"})

# ── 5. إحصائيات لوحة التحكم (Dashboard Stats) ──────────────────────────────
@app.route("/api/stats", methods=["GET"])
@require_api_key
def get_stats():
    conn = get_db_connection()
    c = conn.cursor()
    today_str = date.today().isoformat()
    
    try:
        c.execute("SELECT COUNT(*) FROM members")
        total_members = c.fetchone()[0]
        
        c.execute("SELECT COUNT(*) FROM members WHERE freeze_date IS NULL AND end_date >= ?", (today_str,))
        active_members = c.fetchone()[0]
        
        c.execute("SELECT COUNT(*) FROM members WHERE end_date < ?", (today_str,))
        expired_members = c.fetchone()[0]
        
        c.execute("SELECT COUNT(*) FROM members WHERE freeze_date IS NOT NULL")
        frozen_members = c.fetchone()[0]
        
        c.execute("SELECT SUM(amount) FROM transactions WHERE type='income' AND date(timestamp) = ?", (today_str,))
        today_income = c.fetchone()[0] or 0.0
        
        c.execute("SELECT SUM(amount) FROM expenses WHERE date = ?", (today_str,))
        today_expenses = c.fetchone()[0] or 0.0
        
        c.execute("SELECT SUM(amount) FROM transactions WHERE type='income' AND section='physio' AND date(timestamp) = ?", (today_str,))
        today_physio = c.fetchone()[0] or 0.0
        
        c.execute("SELECT COUNT(*) FROM inventory WHERE stock <= 10")
        low_stock_count = c.fetchone()[0]
        
        return jsonify({
            "status": "success",
            "stats": {
                "total_members": total_members,
                "active_members": active_members,
                "expired_members": expired_members,
                "frozen_members": frozen_members,
                "today_income": today_income,
                "today_expenses": today_expenses,
                "today_physio": today_physio,
                "today_profit": today_income - today_expenses,
                "low_stock_count": low_stock_count
            }
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 6. قائمة المشتركين والبحث ─────────────────────────────────────────
@app.route("/api/members", methods=["GET"])
@require_api_key
def get_members():
    query = request.args.get("q", "").strip()
    conn = get_db_connection()
    c = conn.cursor()
    
    try:
        if query:
            c.execute("""
                SELECT id, name, mobile, end_date, remaining_debt, freeze_date, section 
                FROM members 
                WHERE name LIKE ? OR mobile LIKE ? OR id = ?
                LIMIT 100
            """, (f"%{query}%", f"%{query}%", query if query.isdigit() else -1))
        else:
            c.execute("""
                SELECT id, name, mobile, end_date, remaining_debt, freeze_date, section 
                FROM members 
                ORDER BY id DESC 
                LIMIT 100
            """)
            
        rows = c.fetchall()
        members_list = [row_to_dict(r) for r in rows]
        return jsonify({
            "status": "success",
            "count": len(members_list),
            "members": members_list
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 7. تفاصيل مشترك محدد ──────────────────────────────────────────────
@app.route("/api/members/<int:member_id>", methods=["GET"])
@require_api_key
def get_member_profile(member_id):
    conn = get_db_connection()
    c = conn.cursor()
    
    try:
        c.execute("""
            SELECT m.*, p.name as package_name, t.name as trainer_name
            FROM members m 
            LEFT JOIN packages p ON m.package_id = p.id 
            LEFT JOIN trainers t ON m.trainer_id = t.id
            WHERE m.id = ?
        """, (member_id,))
        member = row_to_dict(c.fetchone())
        
        if not member:
            return jsonify({"status": "error", "message": "المشترك غير موجود"}), 404
            
        c.execute("""
            SELECT id, check_in, method 
            FROM attendance 
            WHERE member_id = ? 
            ORDER BY check_in DESC 
            LIMIT 15
        """, (member_id,))
        attendance = [row_to_dict(r) for r in c.fetchall()]
        
        c.execute("""
            SELECT id, amount, paid_at, staff_name, note 
            FROM payments 
            WHERE member_id = ? 
            ORDER BY paid_at DESC 
            LIMIT 15
        """, (member_id,))
        payments = [row_to_dict(r) for r in c.fetchall()]
        
        return jsonify({
            "status": "success",
            "member": member,
            "attendance": attendance,
            "payments": payments
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 8. تسجيل عضو جديد ─────────────────────────────────────────────────────────
@app.route("/api/members", methods=["POST"])
@require_api_key
def register_member():
    data = request.json or {}
    name = data.get("name", "").strip()
    mobile = data.get("mobile", "").strip()
    age = data.get("age")
    weight = data.get("weight", 0.0)
    goal = data.get("goal", "").strip()
    start_date = data.get("start_date", "").strip()
    end_date = data.get("end_date", "").strip()
    package_id = data.get("package_id")
    section = data.get("section", "gym")
    total_price = float(data.get("total_price", 0.0))
    amount_paid = float(data.get("amount_paid", 0.0))
    trainer_id = data.get("trainer_id")
    staff_name = data.get("staff_name", "system").strip()
    shift_id = data.get("shift_id")
    payment_method = data.get("payment_method", "كاش").strip()
    
    # Measurements fields
    height = data.get("height")
    fat_pct = data.get("fat_pct")
    muscle_pct = data.get("muscle_pct")
    chest = data.get("chest")
    waist = data.get("waist")
    hips = data.get("hips")
    notes = data.get("notes", "").strip()
    
    if not name or not mobile or not start_date or not end_date:
        return jsonify({"status": "error", "message": "البيانات الأساسية مطلوبة (الاسم، الهاتف، البداية والنهاية)"}), 400
        
    conn = get_db_connection()
    c = conn.cursor()
    
    # Check uniqueness of mobile number
    c.execute("SELECT 1 FROM members WHERE mobile = ?", (mobile,))
    if c.fetchone():
        conn.close()
        return jsonify({"status": "error", "message": "رقم الموبايل مسجل بالفعل لعضو آخر"}), 400
        
    try:
        # Get smallest available ID (ID recycling)
        c.execute("SELECT COUNT(*) FROM members")
        if c.fetchone()[0] == 0:
            new_id = 1
        else:
            c.execute("SELECT 1 FROM members WHERE id = 1")
            if not c.fetchone():
                new_id = 1
            else:
                c.execute("""
                    SELECT m.id + 1 AS next_id
                    FROM   members m
                    WHERE  NOT EXISTS (
                               SELECT 1 FROM members m2 WHERE m2.id = m.id + 1
                           )
                    ORDER  BY m.id ASC
                    LIMIT  1
                """)
                row = c.fetchone()
                new_id = row[0] if row else 1
                
        # Get sessions limit
        sessions_limit = 0
        sauna_sessions = 0
        jacuzzi_sessions = 0
        invitation_sessions = 0
        boxing_sessions = 0
        if package_id:
            c.execute("SELECT sessions_limit, sauna_sessions, jacuzzi_sessions, invitation_sessions, boxing_sessions FROM packages WHERE id=?", (package_id,))
            pkg = c.fetchone()
            if pkg:
                sessions_limit = pkg["sessions_limit"] or 0
                sauna_sessions = pkg["sauna_sessions"] or 0
                jacuzzi_sessions = pkg["jacuzzi_sessions"] or 0
                invitation_sessions = pkg["invitation_sessions"] or 0
                boxing_sessions = pkg["boxing_sessions"] or 0
                
        remaining_debt = max(total_price - amount_paid, 0.0)
        points_earned = 0
        
        c.execute("""
            INSERT INTO members (id, name, mobile, age, weight, goal, start_date, end_date,
                                 package_id, created_at, section, total_price, amount_paid,
                                 remaining_debt, total_paid, trainer_id, sessions_remaining, loyalty_points, created_by)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (new_id, name, mobile, age, weight, goal, start_date, end_date,
              package_id, _now(), section, total_price, amount_paid,
              remaining_debt, amount_paid, trainer_id, sessions_limit, points_earned, staff_name))
              
        payment_id = None
        if amount_paid > 0:
            c.execute("""
                INSERT INTO payments (member_id, amount, paid_at, staff_name, note, payment_method)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (new_id, amount_paid, _now(), staff_name, "دفعة أولى", payment_method))
            payment_id = c.lastrowid
            
            c.execute("""
                INSERT INTO transactions (type, amount, timestamp, staff_name, shift_id, member_id, member_name, member_mobile, section, payment_method)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, ("income", amount_paid, _now(), staff_name, shift_id, new_id, name, mobile, section, payment_method))
            
            update_shift_totals(c, shift_id)
            
        if points_earned > 0:
            c.execute("""
                INSERT INTO loyalty_transactions (member_id, points, type, date)
                VALUES (?, ?, 'earn_payment', ?)
            """, (new_id, points_earned, _now()))
            
        # Trainer commission
        if trainer_id:
            c.execute("SELECT commission_fixed, commission_pct FROM trainers WHERE id=?", (trainer_id,))
            tr = c.fetchone()
            if tr:
                fixed = float(tr["commission_fixed"] or 0)
                pct = float(tr["commission_pct"] or 0)
                comm_amount = fixed + (pct / 100.0 * total_price)
                if comm_amount > 0:
                    c.execute("""
                        INSERT INTO trainer_commissions (trainer_id, member_id, amount, date, payment_id)
                        VALUES (?, ?, ?, ?, ?)
                    """, (trainer_id, new_id, comm_amount, _now(), payment_id))
                    
        # Sauna sessions auto-create
        if sauna_sessions > 0:
            c.execute("""
                INSERT INTO sauna_sessions (member_id, member_name, sessions_total, sessions_done, created_at, staff_name)
                VALUES (?, ?, ?, 0, ?, ?)
            """, (new_id, name, sauna_sessions, _now(), staff_name))
            
        # Jacuzzi sessions auto-create
        if jacuzzi_sessions > 0:
            c.execute("""
                INSERT INTO jacuzzi_sessions (member_id, member_name, sessions_total, sessions_done, created_at, staff_name)
                VALUES (?, ?, ?, 0, ?, ?)
            """, (new_id, name, jacuzzi_sessions, _now(), staff_name))
            
        # Invitation sessions auto-create
        if invitation_sessions > 0:
            c.execute("""
                INSERT INTO invitation_sessions (member_id, member_name, sessions_total, sessions_done, created_at, staff_name)
                VALUES (?, ?, ?, 0, ?, ?)
            """, (new_id, name, invitation_sessions, _now(), staff_name))
            
        # Boxing sessions auto-create
        if boxing_sessions > 0:
            c.execute("""
                INSERT INTO boxing_sessions (member_id, member_name, sessions_total, sessions_done, created_at, staff_name)
                VALUES (?, ?, ?, 0, ?, ?)
            """, (new_id, name, boxing_sessions, _now(), staff_name))
            
        # Initial Measurements
        if any([weight, height, fat_pct, muscle_pct, chest, waist, hips, notes]):
            c.execute("""
                INSERT INTO member_measurements (member_id, recorded_at, weight, height, fat_pct, muscle_pct, chest, waist, hips, notes)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (new_id, _now(), weight, height, fat_pct, muscle_pct, chest, waist, hips, notes))
            
        _audit(c, staff_name, "إضافة عضو جديد (موبايل)", f"ID={new_id} | {name}", f"المبلغ: {total_price:.0f}")
        conn.commit()
        return jsonify({"status": "success", "member_id": new_id, "message": "تم تسجيل العضو بنجاح"})
    except Exception as e:
        import logging
        logging.exception("Error in register_member:")
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 9. تعديل بيانات عضو ──────────────────────────────────────────────────────
@app.route("/api/members/<int:member_id>", methods=["PUT"])
@require_api_key
def update_member(member_id):
    data = request.json or {}
    name = data.get("name", "").strip()
    mobile = data.get("mobile", "").strip()
    age = data.get("age")
    weight = data.get("weight")
    goal = data.get("goal", "").strip()
    trainer_id = data.get("trainer_id")
    section = data.get("section", "gym")
    staff_name = data.get("staff_name", "system").strip()
    
    if not name or not mobile:
        return jsonify({"status": "error", "message": "الاسم والهاتف مطلوبان"}), 400
        
    conn = get_db_connection()
    c = conn.cursor()
    
    # Check uniqueness of mobile number
    c.execute("SELECT 1 FROM members WHERE mobile = ? AND id != ?", (mobile, member_id))
    if c.fetchone():
        conn.close()
        return jsonify({"status": "error", "message": "رقم الموبايل مسجل بالفعل لعضو آخر"}), 400
        
    try:
        c.execute("""
            UPDATE members 
            SET name=?, mobile=?, age=?, weight=?, goal=?, trainer_id=?, section=?
            WHERE id=?
        """, (name, mobile, age, weight, goal, trainer_id, section, member_id))
        
        _audit(c, staff_name, "تعديل بيانات عضو (موبايل)", f"ID={member_id}", f"الاسم: {name}")
        conn.commit()
        return jsonify({"status": "success", "message": "تم تحديث البيانات بنجاح"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 10. حذف عضو ─────────────────────────────────────────────────────────────
@app.route("/api/members/<int:member_id>", methods=["DELETE"])
@require_api_key
def delete_member(member_id):
    staff_name = request.args.get("staff_name", "system").strip()
    
    conn = get_db_connection()
    c = conn.cursor()
    
    try:
        c.execute("SELECT name FROM members WHERE id=?", (member_id,))
        m = c.fetchone()
        if not m:
            conn.close()
            return jsonify({"status": "error", "message": "المشترك غير موجود"}), 404
            
        c.execute("DELETE FROM members WHERE id=?", (member_id,))
        _audit(c, staff_name, "حذف عضو (موبايل)", f"ID={member_id} | {m['name']}", "حذف كامل العضو وبياناته")
        conn.commit()
        return jsonify({"status": "success", "message": f"تم حذف المشترك {m['name']} بنجاح"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 11. تجديد الاشتراك ────────────────────────────────────────────────────────
@app.route("/api/members/<int:member_id>/renew", methods=["POST"])
@require_api_key
def renew_member(member_id):
    data = request.json or {}
    duration_days = int(data.get("duration_days", 30))
    amount = float(data.get("amount", 0.0))  # amount_paid
    total_price = float(data.get("total_price", 0.0))
    package_id = data.get("package_id")
    trainer_id = data.get("trainer_id")
    points_to_redeem = int(data.get("points_to_redeem", 0))
    staff_name = data.get("staff_name", "system").strip()
    shift_id = data.get("shift_id")
    section = data.get("section", "gym")
    payment_method = data.get("payment_method", "كاش").strip()
    
    conn = get_db_connection()
    c = conn.cursor()
    
    try:
        c.execute("SELECT name, mobile, end_date, loyalty_points FROM members WHERE id=?", (member_id,))
        row = c.fetchone()
        if not row:
            conn.close()
            return jsonify({"status": "error", "message": "العضو غير موجود"}), 404
            
        name, mobile, end_str, current_points = row
        
        if points_to_redeem > 0 and current_points < points_to_redeem:
            conn.close()
            return jsonify({"status": "error", "message": f"النقاط غير كافية. المتوفر: {current_points}"}), 400
            
        sessions_limit = 0
        sauna_sessions = 0
        jacuzzi_sessions = 0
        invitation_sessions = 0
        boxing_sessions = 0
        if package_id:
            c.execute("SELECT sessions_limit, sauna_sessions, jacuzzi_sessions, invitation_sessions, boxing_sessions FROM packages WHERE id=?", (package_id,))
            pkg = c.fetchone()
            if pkg:
                sessions_limit = pkg["sessions_limit"] or 0
                sauna_sessions = pkg["sauna_sessions"] or 0
                jacuzzi_sessions = pkg["jacuzzi_sessions"] or 0
                invitation_sessions = pkg["invitation_sessions"] or 0
                boxing_sessions = pkg["boxing_sessions"] or 0
                
        if end_str:
            try:
                current_end = datetime.strptime(end_str[:10], "%Y-%m-%d").date()
                base = max(current_end, date.today())
            except ValueError:
                base = date.today()
        else:
            base = date.today()
            
        new_end = base + timedelta(days=duration_days)
        points_earned = 0
        new_points = 0
        
        c.execute("""
            UPDATE members
            SET end_date=?, 
                total_price=total_price+?,
                amount_paid=amount_paid+?,
                remaining_debt=remaining_debt+?,
                total_paid=total_paid+?,
                freeze_date=NULL, 
                freeze_remaining=NULL,
                package_id=?,
                trainer_id=?,
                sessions_remaining=sessions_remaining+?,
                loyalty_points=?
            WHERE id=?
        """, (new_end.isoformat(), total_price, amount, max(total_price - amount, 0.0), amount,
              package_id, trainer_id, sessions_limit, new_points, member_id))
              
        c.execute("""
            INSERT INTO payments (member_id, amount, paid_at, staff_name, note, payment_method)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (member_id, amount, _now(), staff_name, f"تجديد اشتراك {duration_days} يوم (موبايل)", payment_method))
        payment_id = c.lastrowid
        
        if points_to_redeem > 0:
            c.execute("INSERT INTO loyalty_transactions (member_id, points, type, date) VALUES (?, ?, 'redeem', ?)",
                      (member_id, -points_to_redeem, _now()))
        if points_earned > 0:
            c.execute("INSERT INTO loyalty_transactions (member_id, points, type, date) VALUES (?, ?, 'earn_payment', ?)",
                      (member_id, points_earned, _now()))
                      
        # Trainer commission
        if trainer_id:
            c.execute("SELECT commission_fixed, commission_pct FROM trainers WHERE id=?", (trainer_id,))
            tr = c.fetchone()
            if tr:
                fixed = float(tr["commission_fixed"] or 0)
                pct = float(tr["commission_pct"] or 0)
                comm_amount = fixed + (pct / 100.0 * total_price)
                if comm_amount > 0:
                    c.execute("""
                        INSERT INTO trainer_commissions (trainer_id, member_id, amount, date, payment_id)
                        VALUES (?, ?, ?, ?, ?)
                    """, (trainer_id, member_id, comm_amount, _now(), payment_id))
                    
        # Log Transaction
        c.execute("""
            INSERT INTO transactions (type, amount, timestamp, staff_name, shift_id, member_id, member_name, member_mobile, section, payment_method)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ("income", amount, _now(), staff_name, shift_id, member_id, name, mobile, section, payment_method))
        
        update_shift_totals(c, shift_id)
        
        # Auto-add sessions on renewal
        if package_id:
            for tbl, qty in [("sauna_sessions", sauna_sessions), 
                             ("jacuzzi_sessions", jacuzzi_sessions), 
                             ("invitation_sessions", invitation_sessions),
                             ("boxing_sessions", boxing_sessions)]:
                if qty > 0:
                    c.execute(f"SELECT id FROM {tbl} WHERE member_id=?", (member_id,))
                    exist = c.fetchone()
                    if exist:
                        c.execute(f"UPDATE {tbl} SET sessions_total = sessions_total + ? WHERE id=?", (qty, exist["id"]))
                    else:
                        c.execute(f"""
                            INSERT INTO {tbl} (member_id, member_name, sessions_total, sessions_done, created_at, staff_name)
                            VALUES (?, ?, ?, 0, ?, ?)
                        """, (member_id, name, qty, _now(), staff_name))

        _audit(c, staff_name, "تجديد اشتراك (موبايل)", f"ID={member_id} | {name}", f"حتى: {new_end.isoformat()} | القيمة: {amount:.0f}")
        conn.commit()
        return jsonify({"status": "success", "message": f"تم التجديد بنجاح حتى {new_end.isoformat()}"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 12. تجميد الاشتراك ────────────────────────────────────────────────────────
@app.route("/api/members/<int:member_id>/freeze", methods=["POST"])
@require_api_key
def freeze_member(member_id):
    staff_name = request.json.get("staff_name", "system").strip()
    
    conn = get_db_connection()
    c = conn.cursor()
    
    try:
        c.execute("SELECT name, end_date, freeze_date FROM members WHERE id=?", (member_id,))
        row = c.fetchone()
        if not row:
            conn.close()
            return jsonify({"status": "error", "message": "العضو غير موجود"}), 404
            
        name, end_str, freeze_str = row
        if freeze_str:
            conn.close()
            return jsonify({"status": "error", "message": "العضو مجمد بالفعل"}), 400
            
        if not end_str:
            conn.close()
            return jsonify({"status": "error", "message": "العضو ليس لديه تاريخ انتهاء لتجميده"}), 400
            
        try:
            end_date = datetime.strptime(end_str[:10], "%Y-%m-%d").date()
            rem = (end_date - date.today()).days
        except ValueError:
            conn.close()
            return jsonify({"status": "error", "message": "تاريخ انتهاء غير صحيح"}), 400
            
        if rem <= 0:
            conn.close()
            return jsonify({"status": "error", "message": "اشتراك العضو منتهي بالفعل"}), 400
            
        c.execute("""
            UPDATE members 
            SET freeze_date = ?, freeze_remaining = ? 
            WHERE id = ?
        """, (date.today().isoformat(), rem, member_id))
        
        _audit(c, staff_name, "تجميد عضو (موبايل)", f"ID={member_id} | {name}", f"المتبقي المجمد: {rem} يوم")
        conn.commit()
        return jsonify({"status": "success", "message": "تم تجميد العضو بنجاح"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 13. فك تجميد الاشتراك ────────────────────────────────────────────────────
@app.route("/api/members/<int:member_id>/unfreeze", methods=["POST"])
@require_api_key
def unfreeze_member(member_id):
    staff_name = request.json.get("staff_name", "system").strip()
    
    conn = get_db_connection()
    c = conn.cursor()
    
    try:
        c.execute("SELECT name, freeze_date, freeze_remaining FROM members WHERE id=?", (member_id,))
        row = c.fetchone()
        if not row:
            conn.close()
            return jsonify({"status": "error", "message": "العضو غير موجود"}), 404
            
        name, freeze_str, rem = row
        if not freeze_str:
            conn.close()
            return jsonify({"status": "error", "message": "العضو ليس مجمداً"}), 400
            
        rem = rem or 0
        new_end = date.today() + timedelta(days=rem)
        
        c.execute("""
            UPDATE members 
            SET end_date = ?, freeze_date = NULL, freeze_remaining = NULL 
            WHERE id = ?
        """, (new_end.isoformat(), member_id))
        
        _audit(c, staff_name, "إلغاء التجميد (موبايل)", f"ID={member_id} | {name}", f"تاريخ الانتهاء الجديد: {new_end.isoformat()}")
        conn.commit()
        return jsonify({"status": "success", "message": f"تم إلغاء التجميد. تاريخ الانتهاء الجديد: {new_end.isoformat()}"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 14. دفع ديون العضو ────────────────────────────────────────────────────────
@app.route("/api/members/<int:member_id>/pay-debt", methods=["POST"])
@require_api_key
def pay_member_debt(member_id):
    data = request.json or {}
    amount = float(data.get("amount", 0.0))
    note = data.get("note", "").strip()
    staff_name = data.get("staff_name", "system").strip()
    shift_id = data.get("shift_id")
    section = data.get("section", "gym")
    payment_method = data.get("payment_method", "كاش").strip()
    
    if amount <= 0:
        return jsonify({"status": "error", "message": "يجب إدخال قيمة دفع صحيحة أكبر من صفر"}), 400
        
    conn = get_db_connection()
    c = conn.cursor()
    
    try:
        c.execute("SELECT name, mobile, remaining_debt FROM members WHERE id=?", (member_id,))
        row = c.fetchone()
        if not row:
            conn.close()
            return jsonify({"status": "error", "message": "العضو غير موجود"}), 404
            
        name, mobile, debt = row
        if debt <= 0:
            conn.close()
            return jsonify({"status": "error", "message": "العضو ليس عليه مديونية"}), 400
            
        new_debt = max(debt - amount, 0.0)
        c.execute("""
            UPDATE members 
            SET amount_paid = amount_paid + ?, 
                remaining_debt = ?,
                total_paid = total_paid + ?
            WHERE id = ?
        """, (amount, new_debt, amount, member_id))
        
        payment_note = f"سداد مديونية: {note}" if note else "سداد مديونية"
        c.execute("""
            INSERT INTO payments (member_id, amount, paid_at, staff_name, note, payment_method)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (member_id, amount, _now(), staff_name, payment_note, payment_method))
        
        c.execute("""
            INSERT INTO transactions (type, amount, timestamp, staff_name, shift_id, member_id, member_name, member_mobile, section, payment_method)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ("income", amount, _now(), staff_name, shift_id, member_id, name, mobile, section, payment_method))
        
        update_shift_totals(c, shift_id)
        
        _audit(c, staff_name, "سداد ديون (موبايل)", f"ID={member_id} | {name}", f"المسدد: {amount:.0f} | المتبقي: {new_debt:.0f}")
        conn.commit()
        return jsonify({
            "status": "success", 
            "message": f"تم سداد {amount:.0f} ج.م بنجاح. المتبقي: {new_debt:.0f} ج.م",
            "remaining_debt": new_debt
        })
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 15. عرض القياسات والـ InBody ──────────────────────────────────────────────
@app.route("/api/members/<int:member_id>/measurements", methods=["GET"])
@require_api_key
def get_measurements(member_id):
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT * FROM member_measurements WHERE member_id=? ORDER BY recorded_at DESC", (member_id,))
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "measurements": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 16. تسجيل قياسات جديدة ────────────────────────────────────────────────────
@app.route("/api/members/<int:member_id>/measurements", methods=["POST"])
@require_api_key
def add_measurement(member_id):
    data = request.json or {}
    weight = data.get("weight")
    height = data.get("height")
    fat_pct = data.get("fat_pct")
    muscle_pct = data.get("muscle_pct")
    chest = data.get("chest")
    waist = data.get("waist")
    hips = data.get("hips")
    notes = data.get("notes", "").strip()
    staff_name = data.get("staff_name", "system").strip()
    
    conn = get_db_connection()
    c = conn.cursor()
    
    try:
        c.execute("""
            INSERT INTO member_measurements (member_id, recorded_at, weight, height, fat_pct, muscle_pct, chest, waist, hips, notes)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (member_id, _now(), weight, height, fat_pct, muscle_pct, chest, waist, hips, notes))
        
        # Update current member weight
        if weight:
            c.execute("UPDATE members SET weight=? WHERE id=?", (weight, member_id))
            
        _audit(c, staff_name, "تسجيل قياسات (موبايل)", f"ID={member_id}", f"الوزن الجديد: {weight or '—'}")
        conn.commit()
        return jsonify({"status": "success", "message": "تم حفظ القياسات بنجاح"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 17. إدارة الباقات (Packages CRUD) ──────────────────────────────────────────
@app.route("/api/packages", methods=["GET"])
@require_api_key
def get_packages():
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT * FROM packages ORDER BY active DESC, id DESC")
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "packages": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/packages", methods=["POST"])
@require_api_key
def add_package():
    data = request.json or {}
    name = data.get("name", "").strip()
    price = float(data.get("price", 0.0))
    duration = int(data.get("duration", 30))
    sauna_sessions = int(data.get("sauna_sessions", 0))
    jacuzzi_sessions = int(data.get("jacuzzi_sessions", 0))
    invitation_sessions = int(data.get("invitation_sessions", 0))
    boxing_sessions = int(data.get("boxing_sessions", 0))
    sessions_limit = int(data.get("sessions_limit", 0))
    staff_name = data.get("staff_name", "system").strip()
    
    if not name or price <= 0:
        return jsonify({"status": "error", "message": "الاسم والسعر مطلوبان"}), 400
        
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("""
            INSERT INTO packages (name, price, duration, sauna_sessions, jacuzzi_sessions, invitation_sessions, boxing_sessions, sessions_limit, active)
            VALUES (?,?,?,?,?,?,?,?,1)
        """, (name, price, duration, sauna_sessions, jacuzzi_sessions, invitation_sessions, boxing_sessions, sessions_limit))
        
        _audit(c, staff_name, "إنشاء باقة (موبايل)", name, f"السعر: {price:.0f}")
        conn.commit()
        return jsonify({"status": "success", "message": "تم إضافة الباقة بنجاح"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/packages/<int:package_id>", methods=["PUT"])
@require_api_key
def update_package(package_id):
    data = request.json or {}
    name = data.get("name", "").strip()
    price = float(data.get("price", 0.0))
    duration = int(data.get("duration", 30))
    sauna_sessions = int(data.get("sauna_sessions", 0))
    jacuzzi_sessions = int(data.get("jacuzzi_sessions", 0))
    invitation_sessions = int(data.get("invitation_sessions", 0))
    boxing_sessions = int(data.get("boxing_sessions", 0))
    sessions_limit = int(data.get("sessions_limit", 0))
    active = int(data.get("active", 1))
    staff_name = data.get("staff_name", "system").strip()
    
    if not name or price <= 0:
        return jsonify({"status": "error", "message": "الاسم والسعر مطلوبان"}), 400
        
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("""
            UPDATE packages 
            SET name=?, price=?, duration=?, sauna_sessions=?, jacuzzi_sessions=?, invitation_sessions=?, boxing_sessions=?, sessions_limit=?, active=?
            WHERE id=?
        """, (name, price, duration, sauna_sessions, jacuzzi_sessions, invitation_sessions, boxing_sessions, sessions_limit, active, package_id))
        
        _audit(c, staff_name, "تعديل باقة (موبايل)", name, f"السعر: {price:.0f} | فعال: {active}")
        conn.commit()
        return jsonify({"status": "success", "message": "تم تحديث الباقة بنجاح"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 18. العلاج الطبيعي (Physio) ────────────────────────────────────────────────
@app.route("/api/physio", methods=["GET"])
@require_api_key
def get_physio_patients():
    query = request.args.get("q", "").strip()
    conn = get_db_connection()
    c = conn.cursor()
    try:
        if query:
            c.execute("""
                SELECT * FROM physio_patients 
                WHERE name LIKE ? OR mobile LIKE ?
                ORDER BY id DESC
            """, (f"%{query}%", f"%{query}%"))
        else:
            c.execute("SELECT * FROM physio_patients ORDER BY id DESC")
            
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "patients": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/physio", methods=["POST"])
@require_api_key
def register_physio():
    data = request.json or {}
    name = data.get("name", "").strip()
    mobile = data.get("mobile", "").strip()
    age = data.get("age")
    diagnosis = data.get("diagnosis", "").strip()
    sessions_total = int(data.get("sessions_total", 10))
    price_per_session = float(data.get("price_per_session", 150.0))
    service_type = data.get("service_type", "").strip()
    staff_name = data.get("staff_name", "system").strip()
    
    if not name or not mobile:
        return jsonify({"status": "error", "message": "الاسم والهاتف مطلوبان"}), 400
        
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("""
            INSERT INTO physio_patients (name, mobile, age, diagnosis, sessions_total, sessions_done, price_per_session, service_type, created_at, staff_name)
            VALUES (?,?,?,?,?,0,?,?,?,?)
        """, (name, mobile, age, diagnosis, sessions_total, price_per_session, service_type, _now(), staff_name))
        
        _audit(c, staff_name, "تسجيل مريض علاج (موبايل)", name, f"الجلسات: {sessions_total}")
        conn.commit()
        return jsonify({"status": "success", "message": "تم تسجيل المريض بنجاح"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/physio/<int:patient_id>/session", methods=["POST"])
@require_api_key
def record_physio_session(patient_id):
    data = request.json or {}
    staff_name = data.get("staff_name", "system").strip()
    shift_id = data.get("shift_id")
    
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT name, sessions_total, sessions_done, price_per_session, mobile FROM physio_patients WHERE id=?", (patient_id,))
        row = c.fetchone()
        if not row:
            conn.close()
            return jsonify({"status": "error", "message": "المريض غير موجود"}), 404
            
        name, total, done, price, mobile = row
        if done >= total:
            conn.close()
            return jsonify({"status": "error", "message": "المريض أكمل كل جلساته المقررة"}), 400
            
        new_done = done + 1
        c.execute("UPDATE physio_patients SET sessions_done=? WHERE id=?", (new_done, patient_id))
        
        # Record payment transaction
        c.execute("""
            INSERT INTO transactions (type, amount, timestamp, staff_name, shift_id, member_name, member_mobile, section)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'physio')
        """, ("income", price, _now(), staff_name, shift_id, name, mobile))
        
        update_shift_totals(c, shift_id)
        
        _audit(c, staff_name, "تسجيل جلسة علاج (موبايل)", name, f"جلسة {new_done}/{total} | السعر: {price:.0f}")
        conn.commit()
        return jsonify({"status": "success", "message": f"تم تسجيل الجلسة بنجاح ({new_done}/{total})"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 19. السونا (Sauna) ────────────────────────────────────────────────────────
@app.route("/api/sauna", methods=["GET"])
@require_api_key
def get_sauna_records():
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT * FROM sauna_sessions ORDER BY id DESC")
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "records": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/sauna/<int:member_id>/session", methods=["POST"])
@require_api_key
def record_sauna_session(member_id):
    data = request.json or {}
    staff_name = data.get("staff_name", "system").strip()
    
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT member_name, sessions_total, sessions_done FROM sauna_sessions WHERE member_id=?", (member_id,))
        row = c.fetchone()
        if not row:
            conn.close()
            return jsonify({"status": "error", "message": "لا يوجد سجل سونا لهذا العضو"}), 404
            
        name, total, done = row
        if done >= total:
            conn.close()
            return jsonify({"status": "error", "message": "العضو استنفذ جميع جلسات السونا"}), 400
            
        new_done = done + 1
        c.execute("UPDATE sauna_sessions SET sessions_done=? WHERE member_id=?", (new_done, member_id))
        
        _audit(c, staff_name, "تسجيل دخول سونا (موبايل)", name, f"جلسة {new_done}/{total}")
        conn.commit()
        return jsonify({"status": "success", "message": f"تم تسجيل جلسة السونا بنجاح ({new_done}/{total})" })
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 19.1 الجاكوزي (Jacuzzi) ──────────────────────────────────────────────────
@app.route("/api/jacuzzi", methods=["GET"])
@require_api_key
def get_jacuzzi_records():
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT * FROM jacuzzi_sessions ORDER BY id DESC")
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "records": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/jacuzzi/<int:member_id>/session", methods=["POST"])
@require_api_key
def record_jacuzzi_session(member_id):
    data = request.json or {}
    staff_name = data.get("staff_name", "system").strip()
    
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT member_name, sessions_total, sessions_done FROM jacuzzi_sessions WHERE member_id=?", (member_id,))
        row = c.fetchone()
        if not row:
             conn.close()
             return jsonify({"status": "error", "message": "لا يوجد سجل جاكوزي لهذا العضو"}), 404
             
        name, total, done = row
        if done >= total:
             conn.close()
             return jsonify({"status": "error", "message": "العضو استنفذ جميع جلسات الجاكوزي"}), 400
             
        new_done = done + 1
        c.execute("UPDATE jacuzzi_sessions SET sessions_done=? WHERE member_id=?", (new_done, member_id))
        
        _audit(c, staff_name, "تسجيل دخول جاكوزي (موبايل)", name, f"جلسة {new_done}/{total}")
        conn.commit()
        return jsonify({"status": "success", "message": f"تم تسجيل جلسة الجاكوزي بنجاح ({new_done}/{total})" })
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 19.2 الدعوات (Invitations) ────────────────────────────────────────────────
@app.route("/api/invitation", methods=["GET"])
@require_api_key
def get_invitation_records():
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT * FROM invitation_sessions ORDER BY id DESC")
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "records": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/invitation/<int:member_id>/session", methods=["POST"])
@require_api_key
def record_invitation_session(member_id):
    data = request.json or {}
    staff_name = data.get("staff_name", "system").strip()
    
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT member_name, sessions_total, sessions_done FROM invitation_sessions WHERE member_id=?", (member_id,))
        row = c.fetchone()
        if not row:
             conn.close()
             return jsonify({"status": "error", "message": "لا يوجد سجل دعوات لهذا العضو"}), 404
             
        name, total, done = row
        if done >= total:
             conn.close()
             return jsonify({"status": "error", "message": "العضو استنفذ جميع الدعوات المتاحة"}), 400
             
        new_done = done + 1
        c.execute("UPDATE invitation_sessions SET sessions_done=? WHERE member_id=?", (new_done, member_id))
        
        _audit(c, staff_name, "تسجيل استخدام دعوة (موبايل)", name, f"دعوة {new_done}/{total}")
        conn.commit()
        return jsonify({"status": "success", "message": f"تم تسجيل استخدام الدعوة بنجاح ({new_done}/{total})" })
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 19.3 الملاكمة (Boxing) ────────────────────────────────────────────────────
@app.route("/api/boxing", methods=["GET"])
@require_api_key
def get_boxing_records():
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT * FROM boxing_sessions ORDER BY id DESC")
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "records": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/boxing/<int:member_id>/session", methods=["POST"])
@require_api_key
def record_boxing_session(member_id):
    data = request.json or {}
    staff_name = data.get("staff_name", "system").strip()
    
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT member_name, sessions_total, sessions_done FROM boxing_sessions WHERE member_id=?", (member_id,))
        row = c.fetchone()
        if not row:
            conn.close()
            return jsonify({"status": "error", "message": "لا يوجد سجل حصص ملاكمة لهذا العضو"}), 404
            
        name, total, done = row
        if done >= total:
            conn.close()
            return jsonify({"status": "error", "message": "العضو استنفذ جميع حصص الملاكمة"}), 400
            
        new_done = done + 1
        c.execute("UPDATE boxing_sessions SET sessions_done=? WHERE member_id=?", (new_done, member_id))
        
        _audit(c, staff_name, "تسجيل حصة ملاكمة (موبايل)", name, f"حصة {new_done}/{total}")
        conn.commit()
        return jsonify({"status": "success", "message": f"تم تسجيل حصة الملاكمة بنجاح ({new_done}/{total})"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 20. المخزون والمبيعات (Inventory & POS) ───────────────────────────────────
@app.route("/api/inventory", methods=["GET"])
@require_api_key
def get_inventory():
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("""
            SELECT p.*, c.name as category_name
            FROM pos_products p
            LEFT JOIN pos_categories c ON p.category_id = c.id
            WHERE p.active = 1
            ORDER BY p.name ASC
        """)
        products = [dict(row) for row in c.fetchall()]
        
        # Fetch all variants
        c.execute("SELECT * FROM pos_product_variants")
        variants = [dict(row) for row in c.fetchall()]
        
        # Group variants by product_id
        from collections import defaultdict
        vars_by_product = defaultdict(list)
        for var in variants:
            vars_by_product[var["product_id"]].append(var)
            
        # Format products to match legacy structure with variants array added
        formatted_products = []
        for p in products:
            p_vars = vars_by_product.get(p["id"], [])
            total_stock = sum(v["stock"] for v in p_vars)
            
            # Use first variant barcode if available, else empty
            default_barcode = p_vars[0]["barcode"] if p_vars else ""
            
            formatted_products.append({
                "id": p["id"],
                "name": p["name"],
                "price": p["selling_price"],
                "stock": total_stock,
                "category": p["category_name"] or "عام",
                "barcode": default_barcode,
                "description": p["description"] or "",
                "image_path": p["image_path"] or "",
                "active": p["active"],
                "variants": p_vars
            })
            
        return jsonify({
            "status": "success",
            "products": formatted_products
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/inventory", methods=["POST"])
@require_api_key
def add_product():
    data = request.json or {}
    name = data.get("name", "").strip()
    price = float(data.get("price", 0.0))
    stock = int(data.get("stock", 0))
    category_name = data.get("category", "عام").strip()
    staff_name = data.get("staff_name", "system").strip()
    
    if not name or price <= 0:
        return jsonify({"status": "error", "message": "الاسم والسعر مطلوبان"}), 400
        
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("BEGIN IMMEDIATE")
        
        # Find or create category
        c.execute("SELECT id FROM pos_categories WHERE name = ?", (category_name,))
        cat_row = c.fetchone()
        if cat_row:
            category_id = cat_row["id"]
        else:
            c.execute("INSERT INTO pos_categories (name, created_at) VALUES (?, ?)", (category_name, _now()))
            category_id = c.lastrowid
            
        # Insert product
        c.execute("""
            INSERT INTO pos_products (name, description, category_id, cost_price, selling_price, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (name, "", category_id, price * 0.7, price, _now())) # Estimate cost price at 70% of selling price
        product_id = c.lastrowid
        
        # Create standard variant for stock tracking
        c.execute("""
            INSERT INTO pos_product_variants (product_id, size, color, barcode, stock, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (product_id, "Standard", "Standard", None, stock, _now()))
        
        _audit(c, staff_name, "إضافة منتج مخزون (موبايل)", name, f"سعر: {price} | الكمية: {stock}")
        conn.commit()
        return jsonify({"status": "success", "message": "تم إضافة المنتج للمخزن"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/inventory/<int:item_id>", methods=["PUT"])
@require_api_key
def update_product_stock(item_id):
    data = request.json or {}
    name = data.get("name", "").strip()
    price = float(data.get("price", 0.0))
    stock = int(data.get("stock", 0))
    category_name = data.get("category", "عام").strip()
    staff_name = data.get("staff_name", "system").strip()
    
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("BEGIN IMMEDIATE")
        
        # Verify product exists
        c.execute("SELECT id FROM pos_products WHERE id = ?", (item_id,))
        if not c.fetchone():
            conn.close()
            return jsonify({"status": "error", "message": "المنتج غير موجود"}), 404
            
        # Find or create category
        c.execute("SELECT id FROM pos_categories WHERE name = ?", (category_name,))
        cat_row = c.fetchone()
        if cat_row:
            category_id = cat_row["id"]
        else:
            c.execute("INSERT INTO pos_categories (name, created_at) VALUES (?, ?)", (category_name, _now()))
            category_id = c.lastrowid
            
        # Update product
        c.execute("""
            UPDATE pos_products 
            SET name=?, category_id=?, selling_price=?
            WHERE id=?
        """, (name, category_id, price, item_id))
        
        # Update stock of first variant
        c.execute("SELECT id FROM pos_product_variants WHERE product_id = ?", (item_id,))
        var_row = c.fetchone()
        if var_row:
            c.execute("UPDATE pos_product_variants SET stock=? WHERE id=?", (stock, var_row["id"]))
        else:
            c.execute("""
                INSERT INTO pos_product_variants (product_id, size, color, barcode, stock, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (item_id, "Standard", "Standard", None, stock, _now()))
            
        _audit(c, staff_name, "تحديث بيانات منتج (موبايل)", name, f"سعر: {price} | مخزن: {stock}")
        conn.commit()
        return jsonify({"status": "success", "message": "تم تحديث المنتج بنجاح"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/inventory/<int:item_id>/sell", methods=["POST"])
@require_api_key
def sell_product(item_id):
    data = request.json or {}
    qty = int(data.get("qty", 1))
    variant_id = data.get("variant_id") # Optional
    customer_name = data.get("customer_name", "").strip() or "عميل نقدي"
    staff_name = data.get("staff_name", "system").strip()
    shift_id = data.get("shift_id")
    payment_method = data.get("payment_method", "كاش").strip()
    member_id = data.get("member_id") # Optional
    
    if qty <= 0:
        return jsonify({"status": "error", "message": "يجب أن تكون الكمية المباعة 1 أو أكثر"}), 400
        
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("BEGIN IMMEDIATE")
        
        # Verify product
        c.execute("SELECT name, selling_price, cost_price FROM pos_products WHERE id=?", (item_id,))
        prod_row = c.fetchone()
        if not prod_row:
            conn.close()
            return jsonify({"status": "error", "message": "المنتج غير موجود"}), 404
        name, price, cost_price = prod_row
        
        # Select variant stock
        if variant_id:
            c.execute("SELECT id, size, color, stock FROM pos_product_variants WHERE id=? AND product_id=?", (variant_id, item_id))
        else:
            c.execute("SELECT id, size, color, stock FROM pos_product_variants WHERE product_id=? ORDER BY stock DESC LIMIT 1", (item_id,))
            
        var_row = c.fetchone()
        if not var_row:
            conn.close()
            return jsonify({"status": "error", "message": "المتغير المحدد للمنتج غير موجود"}), 404
            
        vid, size, color, stock = var_row
        if stock < qty:
            conn.close()
            return jsonify({"status": "error", "message": f"الكمية المتوفرة غير كافية ({stock} فقط)"}), 400
            
        # Deduct stock
        new_stock = stock - qty
        c.execute("UPDATE pos_product_variants SET stock=? WHERE id=?", (new_stock, vid))
        
        total_amount = price * qty
        
        # Insert into general transactions
        c.execute("""
            INSERT INTO transactions (type, amount, timestamp, staff_name, shift_id, member_id, member_name, section, payment_method)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pos', ?)
        """, ("income", total_amount, _now(), staff_name, shift_id, member_id, customer_name, payment_method))
        tx_id = c.lastrowid
        
        # Insert into pos_orders & pos_order_items
        c.execute("""
            INSERT INTO pos_orders (transaction_id, member_id, customer_name, subtotal, discount, total, payment_method, staff_name, shift_id, status, created_at)
            VALUES (?, ?, ?, ?, 0.0, ?, ?, ?, ?, 'completed', ?)
        """, (tx_id, member_id, customer_name, total_amount, total_amount, payment_method, staff_name, shift_id, _now()))
        order_id = c.lastrowid
        
        c.execute("""
            INSERT INTO pos_order_items (order_id, product_id, variant_id, qty, unit_price, cost_price, line_total)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (order_id, item_id, vid, qty, price, cost_price or 0.0, total_amount))
        
        update_shift_totals(c, shift_id)
        
        _audit(c, staff_name, "بيع منتج (موبايل)", f"{name} ({size}/{color})", f"الكمية: {qty} | الإجمالي: {total_amount:.0f}")
        conn.commit()
        return jsonify({"status": "success", "message": f"تم بيع المنتج بنجاح. الإجمالي: {total_amount:.0f} ج.م"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 21. المصروفات (Expenses) ──────────────────────────────────────────────────
@app.route("/api/expenses", methods=["GET"])
@require_api_key
def get_expenses():
    date_f = request.args.get("date")  # YYYY-MM-DD
    conn = get_db_connection()
    c = conn.cursor()
    try:
        if date_f:
            c.execute("SELECT * FROM expenses WHERE date(date) = ? ORDER BY id DESC", (date_f,))
        else:
            c.execute("SELECT * FROM expenses ORDER BY id DESC LIMIT 100")
            
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "expenses": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/expenses", methods=["POST"])
@require_api_key
def add_expense():
    data = request.json or {}
    description = data.get("description", "").strip()
    amount = float(data.get("amount", 0.0))
    category = data.get("category", "General").strip()
    staff_name = data.get("staff_name", "system").strip()
    
    if amount <= 0 or not description:
        return jsonify({"status": "error", "message": "يجب إدخال الوصف والقيمة أكبر من صفر"}), 400
        
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("""
            INSERT INTO expenses (description, amount, date, category, staff_name)
            VALUES (?, ?, ?, ?, ?)
        """, (description, amount, date.today().isoformat(), category, staff_name))
        
        _audit(c, staff_name, "تسجيل مصروفات (موبايل)", description, f"المبلغ: {amount:.0f}")
        conn.commit()
        return jsonify({"status": "success", "message": "تم تسجيل المصروفات بنجاح"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 22. المعاملات لتاب المالك ────────────────────────────────────────────────
@app.route("/api/transactions", methods=["GET"])
@require_api_key
def get_transactions():
    date_f = request.args.get("date")
    staff_f = request.args.get("staff", "الكل")
    section_f = request.args.get("section", "الكل")
    
    conn = get_db_connection()
    c = conn.cursor()
    try:
        sql = "SELECT timestamp, type, amount, staff_name, member_name, member_mobile, section, payment_method FROM transactions WHERE 1=1"
        params = []
        
        if date_f:
            sql += " AND date(timestamp) = ?"
            params.append(date_f)
            
        if staff_f != "الكل":
            sql += " AND staff_name = ?"
            params.append(staff_f)
            
        if section_f != "الكل":
            sql += " AND section = ?"
            params.append(section_f)
            
        sql += " ORDER BY timestamp DESC LIMIT 500"
        
        c.execute(sql, params)
        rows = c.fetchall()
        tx_list = [row_to_dict(r) for r in rows]
        return jsonify({
            "status": "success",
            "count": len(tx_list),
            "transactions": tx_list
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 23. الموظفون (Staff CRUD) ─────────────────────────────────────────────────
@app.route("/api/staff", methods=["GET"])
@require_api_key
def get_staff():
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT id, name, role FROM staff ORDER BY name ASC")
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "staff": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/staff", methods=["POST"])
@require_api_key
def add_staff():
    data = request.json or {}
    name = data.get("name", "").strip()
    pin = data.get("pin", "").strip()
    role = data.get("role", "employee").strip()
    staff_name = data.get("staff_name", "system").strip()
    
    if not name or not pin:
        return jsonify({"status": "error", "message": "الاسم والـ PIN مطلوبان"}), 400
        
    pin_hash = _hash(pin)
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("INSERT INTO staff (name, pin, role) VALUES (?, ?, ?)", (name, pin_hash, role))
        _audit(c, staff_name, "إضافة موظف (موبايل)", name, f"الصلاحية: {role}")
        conn.commit()
        return jsonify({"status": "success", "message": f"تم إضافة الموظف {name} بنجاح"})
    except Exception:
        return jsonify({"status": "error", "message": "اسم الموظف موجود بالفعل"}), 400
    finally:
        conn.close()

@app.route("/api/staff/<string:name>", methods=["DELETE"])
@require_api_key
def delete_staff(name):
    staff_name = request.args.get("staff_name", "system").strip()
    
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("DELETE FROM staff WHERE name=?", (name,))
        _audit(c, staff_name, "حذف موظف (موبايل)", name, "")
        conn.commit()
        return jsonify({"status": "success", "message": f"تم حذف الموظف {name} بنجاح"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 24. المدربون (Trainers) ───────────────────────────────────────────────────
@app.route("/api/trainers", methods=["GET"])
@require_api_key
def get_trainers():
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT * FROM trainers ORDER BY active DESC, name ASC")
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "trainers": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 25. سجل الحضور (Attendance log) ───────────────────────────────────────────
@app.route("/api/attendance", methods=["GET"])
@require_api_key
def get_attendance_log():
    date_f = request.args.get("date")  # YYYY-MM-DD
    
    conn = get_db_connection()
    c = conn.cursor()
    try:
        if date_f:
            c.execute("""
                SELECT member_id, member_name, check_in, method 
                FROM attendance 
                WHERE date(check_in) = ? 
                ORDER BY check_in DESC
            """, (date_f,))
        else:
            c.execute("""
                SELECT member_id, member_name, check_in, method 
                FROM attendance 
                ORDER BY check_in DESC LIMIT 200
            """)
            
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "count": len(rows),
            "attendance": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 25b. تسجيل حضور عضو بالباركود (Check-in member by barcode) ────────────────
@app.route("/api/attendance/check-in", methods=["POST"])
@require_api_key
def api_check_in_member():
    data = request.json or {}
    barcode = data.get("barcode", "").strip()
    
    if not barcode:
        return jsonify({"status": "error", "message": "الباركود مطلوب"}), 400
        
    raw = barcode.upper()
    member_id = None
    if raw.startswith("GYM"):
        try:
            member_id = int(raw[3:])
        except ValueError:
            return jsonify({
                "status": "invalid",
                "ok": False,
                "message": "⚠ باركود غير صالح",
                "sub_message": ""
            }), 200
    elif raw.lstrip("-").isdigit() and int(raw) > 0:
        member_id = int(raw)
    else:
        return jsonify({
            "status": "invalid",
            "ok": False,
            "message": "⚠ تنسيق باركود غير معروف",
            "sub_message": ""
        }), 200

    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("""
            SELECT id, name, end_date, freeze_date, section,
                   remaining_debt, sessions_remaining, package_id
            FROM   members
            WHERE  id = ?
        """, (member_id,))
        row = c.fetchone()
        
        if not row:
            return jsonify({
                "status": "not_found",
                "ok": False,
                "name": "",
                "message": f"🔍 العضو #{member_id} غير موجود في قاعدة البيانات",
                "sub_message": "ربما تم حذف العضو أو الباركود خاطئ",
                "has_debt": False,
                "debt_amount": 0.0,
                "end_date": "—"
            }), 200
            
        name = row["name"]
        end_str = row["end_date"]
        frozen = row["freeze_date"]
        debt = float(row["remaining_debt"] or 0.0)
        has_debt = debt > 0.0
        debt_msg = f"💳 متأخرات: {debt:.0f} ج.م" if has_debt else ""
        sessions_remaining = row["sessions_remaining"] or 0
        package_id = row["package_id"]
        
        # Fetch package details
        sessions_limit = 0
        if package_id:
            c.execute("SELECT sessions_limit FROM packages WHERE id = ?", (package_id,))
            pkg_row = c.fetchone()
            if pkg_row:
                sessions_limit = pkg_row["sessions_limit"] or 0
                
        if frozen:
            return jsonify({
                "status": "frozen",
                "ok": False,
                "name": name,
                "message": f"⏸ الاشتراك مجمد منذ {frozen[:10]}",
                "sub_message": debt_msg,
                "has_debt": has_debt,
                "debt_amount": debt,
                "end_date": "—"
            }), 200
            
        is_expired = False
        end_display = end_str[:10] if end_str else "—"
        days_left = None
        if end_str:
            try:
                end_date = datetime.strptime(end_str[:10], "%Y-%m-%d").date()
                is_expired = end_date < date.today()
                days_left = max((end_date - date.today()).days, 0)
            except ValueError:
                is_expired = True
                end_display = f"{end_str} (تنسيق خاطئ)"
                
        if is_expired and has_debt:
            return jsonify({
                "status": "expired_debt",
                "ok": False,
                "name": name,
                "message": f"❌ انتهى الاشتراك في {end_display}",
                "sub_message": f"💳 ولديه متأخرات: {debt:.0f} ج.م",
                "has_debt": True,
                "debt_amount": debt,
                "end_date": end_display
            }), 200
            
        if is_expired:
            return jsonify({
                "status": "expired",
                "ok": False,
                "name": name,
                "message": f"❌ انتهى الاشتراك في {end_display}",
                "sub_message": "يرجى تجديد الاشتراك",
                "has_debt": False,
                "debt_amount": 0.0,
                "end_date": end_display
            }), 200
            
        if sessions_limit > 0 and sessions_remaining <= 0:
            return jsonify({
                "status": "sessions_expired",
                "ok": False,
                "name": name,
                "message": "❌ انتهت حصص الاشتراك",
                "sub_message": "يرجى تجديد الاشتراك",
                "has_debt": has_debt,
                "debt_amount": debt,
                "end_date": end_display
            }), 200
            
        # Record attendance
        now_str = datetime.now().isoformat(timespec="seconds")
        c.execute("""
            INSERT INTO attendance (member_id, member_name, check_in, method)
            VALUES (?, ?, ?, 'mobile_barcode')
        """, (member_id, name, now_str))
        
        new_sessions = sessions_remaining
        if sessions_limit > 0:
            new_sessions = max(sessions_remaining - 1, 0)
            c.execute("UPDATE members SET sessions_remaining = ? WHERE id = ?", (new_sessions, member_id))
            
        conn.commit()
        
        # Count visits today
        c.execute("""
            SELECT COUNT(*) FROM attendance
            WHERE member_id = ?
            AND date(check_in) = date('now', 'localtime')
        """, (member_id,))
        visits_today = c.fetchone()[0]
        
        return jsonify({
            "status": "success",
            "ok": True,
            "name": name,
            "message": f"✅ أهلاً {name}! زيارة رقم {visits_today} اليوم",
            "sub_message": debt_msg,
            "has_debt": has_debt,
            "debt_amount": debt,
            "end_date": end_display,
            "member_id": member_id,
            "days_left": days_left,
            "sessions_left": new_sessions if sessions_limit > 0 else None
        }), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 26. سجل المراجعة والتعديلات (Audit Log) ────────────────────────────────────
@app.route("/api/audit", methods=["GET"])
@require_api_key
def get_audit_log():
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT * FROM audit_log ORDER BY timestamp DESC LIMIT 200")
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "audit": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 27. الاشتراكات المنتهية ───────────────────────────────────────────────────
@app.route("/api/expired-members", methods=["GET"])
@require_api_key
def get_expired_members():
    today_str = date.today().isoformat()
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("""
            SELECT id, name, mobile, end_date, remaining_debt, freeze_date, section 
            FROM members 
            WHERE end_date < ? 
            ORDER BY end_date DESC
        """, (today_str,))
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "count": len(rows),
            "members": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 28. الديون والمتأخرات ─────────────────────────────────────────────────────
@app.route("/api/debts", methods=["GET"])
@require_api_key
def get_debts():
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("""
            SELECT id, name, mobile, end_date, remaining_debt, freeze_date, section 
            FROM members 
            WHERE remaining_debt > 0 
            ORDER BY remaining_debt DESC
        """)
        rows = c.fetchall()
        return jsonify({
            "status": "success",
            "count": len(rows),
            "members": [row_to_dict(r) for r in rows]
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 29. التحليلات والبيانات المالية الكلية ──────────────────────────────────────
@app.route("/api/analytics", methods=["GET"])
@require_api_key
def get_analytics():
    conn = get_db_connection()
    c = conn.cursor()
    today = date.today().isoformat()
    try:
        c.execute("SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE section='gym'")
        gym_total = c.fetchone()[0]
        c.execute("SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE section='physio'")
        phy_total = c.fetchone()[0]
        c.execute("SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE section='pos'")
        pos_total = c.fetchone()[0]
        c.execute("SELECT COALESCE(SUM(amount), 0) FROM expenses")
        exp_total = c.fetchone()[0]
        
        c.execute("SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE date(timestamp) = ?", (today,))
        today_rev = c.fetchone()[0]
        c.execute("SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE date = ?", (today,))
        today_exp = c.fetchone()[0]
        
        return jsonify({
            "status": "success",
            "analytics": {
                "gym_revenue": gym_total,
                "physio_revenue": phy_total,
                "pos_revenue": pos_total,
                "total_revenue": gym_total + phy_total + pos_total,
                "total_expenses": exp_total,
                "net_profit": (gym_total + phy_total + pos_total) - exp_total,
                "today_revenue": today_rev,
                "today_expenses": today_exp,
                "today_net": today_rev - today_exp
            }
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 30. إدارة كلمة مرور المالك ───────────────────────────────────────────────
@app.route("/api/owner/change-password", methods=["POST"])
@require_api_key
def change_owner_password():
    data = request.json or {}
    old_pass = data.get("old_password", "").strip()
    new_pass = data.get("new_password", "").strip()
    staff_name = data.get("staff_name", "system").strip()
    
    if not old_pass or len(new_pass) < 6:
        return jsonify({"status": "error", "message": "الباسورد القديم مطلوب والجديد لا يقل عن 6 رموز"}), 400
        
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT value FROM settings WHERE key='owner_pass_hash'")
        row = c.fetchone()
        stored_hash = row[0] if row else None
        
        if not stored_hash or _hash(old_pass) != stored_hash:
            conn.close()
            return jsonify({"status": "error", "message": "الباسورد القديم غير صحيح"}), 400
            
        new_hash = _hash(new_pass)
        c.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('owner_pass_hash',?)", (new_hash,))
        
        _audit(c, staff_name, "تغيير كلمة مرور المالك (موبايل)", "", "")
        conn.commit()
        return jsonify({"status": "success", "message": "تم تغيير الباسورد بنجاح"})
    except Exception as e:
        conn.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        conn.close()

# ── 31. بيانات الجيم والتعديل عليها ──────────────────────────────────────────
@app.route("/api/gym-info", methods=["GET", "PUT"])
@require_api_key
def gym_info():
    conn = get_db_connection()
    c = conn.cursor()
    
    if request.method == "GET":
        try:
            c.execute("SELECT key, value FROM settings WHERE key LIKE 'gym_%'")
            info = {row["key"]: row["value"] for row in c.fetchall()}
            
            # Apply defaults
            defaults = {
                "gym_name": "Omar Gym Manager System",
                "gym_address": "",
                "gym_phone": "",
                "gym_slogan": "شكراً لثقتكم — نتمنى لكم أطيب الأوقات"
            }
            defaults.update(info)
            return jsonify({"status": "success", "gym_info": defaults})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500
        finally:
            conn.close()
            
    else:  # PUT
        data = request.json or {}
        name = data.get("gym_name", "").strip()
        address = data.get("gym_address", "").strip()
        phone = data.get("gym_phone", "").strip()
        slogan = data.get("gym_slogan", "").strip()
        staff_name = data.get("staff_name", "system").strip()
        
        if not name:
            conn.close()
            return jsonify({"status": "error", "message": "اسم الجيم مطلوب"}), 400
            
        try:
            for key, val in [("gym_name", name), ("gym_address", address),
                             ("gym_phone", phone), ("gym_slogan", slogan)]:
                c.execute("INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)", (key, val))
                
            _audit(c, staff_name, "تعديل بيانات الجيم (موبايل)", name, "")
            conn.commit()
            return jsonify({"status": "success", "message": "تم حفظ البيانات بنجاح"})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500


if __name__ == "__main__":
    ip = get_local_ip()
    print("\n" + "="*50)
    print("🚀 Venom System API Server is Starting...")
    print(f"📡 Local Network URL: http://{ip}:5000")
    print(f"💻 Local Machine URL: http://127.0.0.1:5000")
    print("="*50 + "\n")
    
    # تشغيل السيرفر على البورت 5000
    app.run(host="0.0.0.0", port=5000, debug=True)

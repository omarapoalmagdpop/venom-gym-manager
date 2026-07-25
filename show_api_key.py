# -*- coding: utf-8 -*-
import sqlite3
import os
import secrets

import sys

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
db_path = None
for path in db_paths_to_try:
    if is_valid_db(path):
        db_path = path
        break

# 2. إذا لم نجد قاعدة بيانات صالحة، نبحث عن أي ملف موجود حتى لو كان غير مكتمل
if db_path is None:
    for path in db_paths_to_try:
        if os.path.exists(path):
            db_path = path
            break

# 3. إذا لم يوجد أي ملف على الإطلاق، نستخدم المسار الافتراضي
if db_path is None:
    db_path = db_paths_to_try[0]

if not os.path.exists(db_path):
    print("❌ خطأ: لم يتم العثور على ملف قاعدة البيانات gym_manager.db.")
    print("تأكد من تشغيل البرنامج الرئيسي أولاً لإنشاء قاعدة البيانات، أو تأكد من وجود ملف قاعدة البيانات في المجلد الصحيح.")
    print(f"تم البحث في: {db_path}")
    input("\nاضغط Enter للخروج...")
    exit(1)

conn = sqlite3.connect(db_path)
c = conn.cursor()

try:
    c.execute("SELECT value FROM settings WHERE key='api_secret_token'")
    row = c.fetchone()
    
    if not row:
        # إذا لم يكن موجوداً، نقوم بإنشائه فوراً
        token = secrets.token_hex(16)
        c.execute("INSERT OR REPLACE INTO settings (key,value) VALUES ('api_secret_token',?)", (token,))
        conn.commit()
        print("✅ تم إنشاء مفتاح API جديد وحفظه بنجاح.")
    else:
        token = row[0]
        
    print("\n" + "="*50)
    print("🔑 الرمز السري الخاص بك (API Key):")
    print(token)
    print("="*50)
    print("\n💡 استخدم هذا الرمز في تطبيق الموبايل لربطه بالكمبيوتر.")
    
except Exception as e:
    print("❌ خطأ أثناء قراءة قاعدة البيانات:", e)

finally:
    conn.close()

input("\nاضغط Enter للخروج...")

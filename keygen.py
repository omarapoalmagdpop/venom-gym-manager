import hashlib
import sys

def _get_secret():
    """ولّد الـ salt بشكل ديناميكي بدل ما يكون plain string."""
    parts = [
        chr(86), chr(69), chr(78), chr(79), chr(77),  # VENOM
        chr(95), chr(71), chr(89), chr(77),             # _GYM
        chr(95), chr(80), chr(82), chr(79),             # _PRO
        chr(95), chr(50), chr(48), chr(50), chr(54),    # _2026
    ]
    base = "".join(parts)
    return hashlib.sha512((base + "SYSTEM_SALT_Z5P_2026_SECURE").encode()).hexdigest()

def generate_key_for_hwid(hwid):
    secret_salt = _get_secret()
    return hashlib.sha256((hwid.upper() + secret_salt).encode()).hexdigest()[:20].upper()

print("="*40)
print("  VENOM SYSTEM - KEY GENERATOR")
print("="*40)
print("الرجاء إدخال الـ HWID الذي يظهر للعميل في البرنامج:")
hwid = input("HWID: ").strip()

if hwid:
    key = generate_key_for_hwid(hwid)
    print("\n✅ تم توليد مفتاح التفعيل بنجاح!")
    print(f"🔑 مفتاح التفعيل هو:\n\n{key}\n")
    print("أعط هذا المفتاح للعميل ليتمكن من تشغيل البرنامج.")
else:
    print("❌ خطأ: يجب إدخال كود HWID صالح.")

input("\nاضغط Enter للخروج...")

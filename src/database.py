"""
database.py — قاعدة البيانات: اتصال، إنشاء الجداول، migrations
"""
import sqlite3
import hashlib
from pathlib import Path
from datetime import datetime, date, timedelta
from contextlib import contextmanager
from constants import DB_FILE

def _now() -> str:
    """Return current timestamp as ISO string."""
    return datetime.now().isoformat(timespec="seconds")

def _is_active(end_date: str | None, freeze_date: str | None) -> bool:
    """Return True if the member's subscription is currently active (not expired, not frozen)."""
    if freeze_date:
        return False
    if not end_date:
        return False
    try:
        return datetime.strptime(end_date[:10], "%Y-%m-%d").date() >= date.today()
    except Exception:
        return False

def _days_left(end_date: str | None, freeze_date: str | None, freeze_remaining: int | None) -> int:
    """Return days remaining in subscription. Frozen members return their saved freeze_remaining."""
    if freeze_date:
        return freeze_remaining or 0
    if not end_date:
        return 0
    try:
        val = (datetime.strptime(end_date[:10], "%Y-%m-%d").date() - date.today()).days
        return max(val, 0)
    except Exception:
        return 0

def _init_ttk_styles():
    """Configure all ttk Treeview styles — adapts to current theme."""
    try:
        import tkinter.ttk as ttk
        from constants import get_current_theme
        s = ttk.Style()
        try: s.theme_use("clam")
        except Exception: pass
        is_light = get_current_theme() == "light"
        if is_light:
            base = {"background": "#FFFFFF", "foreground": "#222222",
                    "rowheight": 28, "fieldbackground": "#F5F7FA",
                    "font": ("Cairo", 11), "borderwidth": 0}
            hdr  = {"background": "#E0E4EC", "foreground": "#333333",
                    "font": ("Cairo", 11, "bold")}
            sel_bg, sel_fg = "#C8E6C9", "#000000"
        else:
            base = {"background": "#0d0d1a", "foreground": "#e0e0e0",
                    "rowheight": 28, "fieldbackground": "#0d0d1a",
                    "font": ("Cairo", 11), "borderwidth": 0}
            hdr  = {"background": "#111133", "foreground": "#FFD700",
                    "font": ("Cairo", 11, "bold")}
            sel_bg, sel_fg = "#1a4a0a", "#ffffff"
        for name in ("Mem","Phy","Tx","PhO","Audit","Att"):
            s.configure(f"{name}.Treeview", **base)
            s.configure(f"{name}.Treeview.Heading", **hdr)
            s.map(f"{name}.Treeview",
                  background=[("selected", sel_bg)],
                  foreground=[("selected", sel_fg)])
        s.configure("Treeview", **base)
        s.configure("Treeview.Heading", **hdr)
    except Exception:
        pass
import sys
import os
import threading

if getattr(sys, 'frozen', False):
    DB_PATH = os.path.join(os.path.dirname(sys.executable), "gym_manager.db")
else:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    if os.path.basename(base_dir) == "src":
        base_dir = os.path.dirname(base_dir)
    DB_PATH = os.path.join(base_dir, "gym_manager.db")

_thread_local = threading.local()

class CachedConnection(sqlite3.Connection):
    def close(self):
        # We override close to be a no-op to protect thread-local connection caching.
        pass

    def real_close(self):
        # Safe way to actually close the underlying connection when needed.
        try:
            super().close()
        except Exception:
            pass

def get_db():
    """
    Return a thread-local cached SQLite connection.
    Each thread reuses a single connection instead of open/close every time.
    """
    conn = getattr(_thread_local, "conn", None)
    if conn is not None:
        try:
            conn.execute("SELECT 1")  # quick health check
            return conn
        except Exception:
            # Connection broken — recreate
            try:
                conn.real_close()
            except Exception:
                pass

    conn = sqlite3.connect(DB_PATH, factory=CachedConnection, check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")      # Ensure WAL mode is active
    conn.execute("PRAGMA synchronous = NORMAL")   # Safe, faster writes in WAL
    conn.execute("PRAGMA cache_size = -64000")    # 64MB memory cache
    conn.execute("PRAGMA temp_store = MEMORY")    # Store temporary tables in RAM
    
    _thread_local.conn = conn
    return conn


@contextmanager
def db_ctx(commit=True):
    """Safe DB context manager — auto-commit/rollback. Keeps connection open in cache."""
    conn = get_db()
    try:
        yield conn, conn.cursor()
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        pass


# ── SETTINGS HELPERS ────────────────────────────────────────────────────────────
def get_setting(key: str, default: str = "") -> str:
    """Read a setting from the settings table. Returns default if not found."""
    conn = get_db(); c = conn.cursor()
    c.execute("SELECT value FROM settings WHERE key=?", (key,))
    row = c.fetchone(); conn.close()
    return row[0] if row else default

def set_setting(key: str, value: str):
    """Write a setting to the settings table."""
    conn = get_db(); c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)", (key, value))
    conn.commit(); conn.close()


def get_next_member_id(conn: sqlite3.Connection) -> int:
    """
    Find the smallest positive integer not yet used as a member ID.
    This enables safe ID recycling when a member is deleted.

    Edge cases handled:
      - Empty table          → returns 1
      - Gap at ID=1          → returns 1 (not max+1)
      - No gaps (1,2,3,...)  → returns max+1
      - Multiple gaps        → returns the SMALLEST gap

    SQL approach: self-join to find first position where next sequential
    ID does not exist, then fall back to MAX+1 if no gap found.
    """
    c = conn.cursor()

    # Edge case 1: completely empty table → start from 1
    c.execute("SELECT COUNT(*) FROM members")
    if c.fetchone()[0] == 0:
        return 1

    # Edge case 2: ID=1 was deleted (gap at the very start)
    c.execute("SELECT 1 FROM members WHERE id = 1")
    if not c.fetchone():
        return 1

    # General case: find smallest gap using a self-join trick.
    # We look for the first id N where N+1 does not exist.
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
    if row:
        return row[0]

    # Fallback (should never reach here, but be safe)
    c.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM members")
    return c.fetchone()[0]


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    c = conn.cursor()

    # Staff
    c.execute("""CREATE TABLE IF NOT EXISTS staff (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        name        TEXT NOT NULL UNIQUE,
        pin         TEXT NOT NULL,
        role        TEXT DEFAULT 'receptionist',
        permissions TEXT         -- JSON override per-staff (NULL = use role defaults)
    )""")

    # Roles — custom roles created by owner
    c.execute("""CREATE TABLE IF NOT EXISTS roles (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        name        TEXT NOT NULL UNIQUE,
        label       TEXT NOT NULL,
        permissions TEXT NOT NULL   -- JSON list of allowed permission keys
    )""")

    # Members — upgraded with debt tracking columns
    c.execute("""CREATE TABLE IF NOT EXISTS members (
        id                INTEGER PRIMARY KEY,   -- NOT AUTOINCREMENT: allows ID recycling
        name              TEXT    NOT NULL,
        mobile            TEXT    NOT NULL,
        age               INTEGER,
        weight            REAL,
        goal              TEXT,
        package_id        INTEGER,
        start_date        TEXT,
        end_date          TEXT    CHECK(end_date IS NULL OR end_date GLOB '????-??-??'),
        total_price       REAL    DEFAULT 0,     -- full subscription price
        amount_paid       REAL    DEFAULT 0,     -- what the member actually paid
        remaining_debt    REAL    DEFAULT 0      -- total_price - amount_paid (never < 0)
            CHECK(remaining_debt >= 0),
        total_paid        REAL    DEFAULT 0,     -- legacy cumulative payments
        created_at        TEXT    NOT NULL,
        section           TEXT    DEFAULT 'gym',
        freeze_date       TEXT,
        freeze_remaining  INTEGER,
        trainer_id        INTEGER,
        sessions_remaining INTEGER DEFAULT 0,
        loyalty_points    INTEGER DEFAULT 0,
        created_by        TEXT
    )""")

    # Payments ledger — every payment attempt recorded here
    c.execute("""CREATE TABLE IF NOT EXISTS payments (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id      INTEGER NOT NULL
            REFERENCES members(id) ON DELETE CASCADE,
        amount         REAL    NOT NULL CHECK(amount > 0),
        paid_at        TEXT    NOT NULL,
        staff_name     TEXT    NOT NULL,
        note           TEXT,
        payment_method TEXT    DEFAULT 'كاش'
    )""")

    # Enable FK enforcement for this connection
    c.execute("PRAGMA foreign_keys = ON")

    # Physio patients
    c.execute("""CREATE TABLE IF NOT EXISTS physio_patients (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        name            TEXT NOT NULL,
        mobile          TEXT NOT NULL,
        age             INTEGER,
        diagnosis       TEXT,
        sessions_total  INTEGER DEFAULT 10,
        sessions_done   INTEGER DEFAULT 0,
        price_per_session REAL DEFAULT 150,
        service_type    TEXT,
        created_at      TEXT NOT NULL,
        staff_name      TEXT
    )""")

    # Transactions
    c.execute("""CREATE TABLE IF NOT EXISTS transactions (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        type           TEXT NOT NULL,
        amount         REAL NOT NULL,
        timestamp      TEXT NOT NULL,
        staff_name     TEXT NOT NULL,
        shift_id       INTEGER,
        member_id      INTEGER,
        member_name    TEXT,
        member_mobile  TEXT,
        section        TEXT DEFAULT 'gym',
        payment_method TEXT DEFAULT 'كاش'
    )""")

    # Shifts
    c.execute("""CREATE TABLE IF NOT EXISTS shifts (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        staff_name      TEXT NOT NULL,
        login_time      TEXT NOT NULL,
        logout_time     TEXT,
        total_gym       REAL DEFAULT 0,
        total_physio    REAL DEFAULT 0,
        total_pos       REAL DEFAULT 0,
        closed          INTEGER DEFAULT 0,   -- 0=open, 1=closed normally, 2=force-closed
        live_updated_at TEXT                 -- updated after every transaction
    )""")

    # Packages
    c.execute("""CREATE TABLE IF NOT EXISTS packages (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        name            TEXT    NOT NULL,
        price           REAL    NOT NULL,
        duration        INTEGER DEFAULT 30,
        sauna_sessions  INTEGER DEFAULT 0,
        sessions_limit  INTEGER DEFAULT 0,
        active          INTEGER DEFAULT 1
    )""")

    # Trainers
    c.execute("""CREATE TABLE IF NOT EXISTS trainers (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        name             TEXT NOT NULL UNIQUE,
        mobile           TEXT,
        salary           REAL DEFAULT 0,
        commission_fixed REAL DEFAULT 0,
        commission_pct   REAL DEFAULT 0,
        active           INTEGER DEFAULT 1,
        created_at       TEXT
    )""")

    # Trainer commissions
    c.execute("""CREATE TABLE IF NOT EXISTS trainer_commissions (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        trainer_id INTEGER REFERENCES trainers(id) ON DELETE CASCADE,
        member_id  INTEGER REFERENCES members(id) ON DELETE CASCADE,
        amount     REAL NOT NULL,
        date       TEXT NOT NULL,
        payment_id INTEGER REFERENCES payments(id) ON DELETE CASCADE
    )""")

    # Loyalty transactions
    c.execute("""CREATE TABLE IF NOT EXISTS loyalty_transactions (
        id        INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id INTEGER REFERENCES members(id) ON DELETE CASCADE,
        points    INTEGER NOT NULL,
        type      TEXT NOT NULL,
        date      TEXT NOT NULL
    )""")

    # Add sauna table if not exists
    c.execute("""CREATE TABLE IF NOT EXISTS sauna_sessions (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id   INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
        member_name TEXT    NOT NULL,
        sessions_total  INTEGER DEFAULT 0,
        sessions_done   INTEGER DEFAULT 0,
        created_at  TEXT    NOT NULL,
        staff_name  TEXT
    )""")

    # Add jacuzzi table if not exists
    c.execute("""CREATE TABLE IF NOT EXISTS jacuzzi_sessions (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id   INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
        member_name TEXT    NOT NULL,
        sessions_total  INTEGER DEFAULT 0,
        sessions_done   INTEGER DEFAULT 0,
        created_at  TEXT    NOT NULL,
        staff_name  TEXT
    )""")

    # Add invitation table if not exists
    c.execute("""CREATE TABLE IF NOT EXISTS invitation_sessions (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id   INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
        member_name TEXT    NOT NULL,
        sessions_total  INTEGER DEFAULT 0,
        sessions_done   INTEGER DEFAULT 0,
        created_at  TEXT    NOT NULL,
        staff_name  TEXT
    )""")

    # Add boxing table if not exists
    c.execute("""CREATE TABLE IF NOT EXISTS boxing_sessions (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id   INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
        member_name TEXT    NOT NULL,
        sessions_total  INTEGER DEFAULT 0,
        sessions_done   INTEGER DEFAULT 0,
        created_at  TEXT    NOT NULL,
        staff_name  TEXT
    )""")

    # Migration: add sauna_sessions, jacuzzi_sessions, invitation_sessions, boxing_sessions to existing packages table
    pkg_cols = {row[1] for row in c.execute("PRAGMA table_info(packages)")}
    if "sauna_sessions" not in pkg_cols:
        c.execute("ALTER TABLE packages ADD COLUMN sauna_sessions INTEGER DEFAULT 0")
    if "jacuzzi_sessions" not in pkg_cols:
        c.execute("ALTER TABLE packages ADD COLUMN jacuzzi_sessions INTEGER DEFAULT 0")
    if "invitation_sessions" not in pkg_cols:
        c.execute("ALTER TABLE packages ADD COLUMN invitation_sessions INTEGER DEFAULT 0")
    if "boxing_sessions" not in pkg_cols:
        c.execute("ALTER TABLE packages ADD COLUMN boxing_sessions INTEGER DEFAULT 0")

    # Inventory
    c.execute("""CREATE TABLE IF NOT EXISTS inventory (
        id       INTEGER PRIMARY KEY AUTOINCREMENT,
        name     TEXT NOT NULL,
        price    REAL NOT NULL,
        stock    INTEGER DEFAULT 0,
        category TEXT,
        barcode  TEXT
    )""")

    # Expenses
    c.execute("""CREATE TABLE IF NOT EXISTS expenses (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        description TEXT,
        amount      REAL NOT NULL,
        date        TEXT NOT NULL,
        category    TEXT,
        staff_name  TEXT
    )""")

    # Migrations for existing columns
    migrations = {
        "transactions": {
            "member_id":      "INTEGER",
            "member_name":    "TEXT",
            "member_mobile":  "TEXT",
            "section":        "TEXT DEFAULT 'gym'",
            "payment_method": "TEXT DEFAULT 'كاش'"
        },
        "payments": {
            "payment_method": "TEXT DEFAULT 'كاش'"
        },
        "shifts": {
            "total_gym":    "REAL DEFAULT 0",
            "total_physio": "REAL DEFAULT 0"
        },
        "members": {
            "freeze_date":       "TEXT",
            "freeze_remaining":  "INTEGER"
        },
        "inventory": {
            "barcode":           "TEXT"
        },
        "trainers": {
            "created_at":        "TEXT"
        }
    }
    for table, cols in migrations.items():
        for col, definition in cols.items():
            try:
                # Safe: table/col/definition are from hardcoded dict above, never user input
                c.execute("ALTER TABLE " + table + " ADD COLUMN " + col + " " + definition)
            except Exception:
                pass

    # Settings table (key-value store for app config)
    c.execute("""CREATE TABLE IF NOT EXISTS settings (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )""")

    # Attendance / Check-in log — CASCADE: deleting a member auto-removes their attendance
    c.execute("""CREATE TABLE IF NOT EXISTS attendance (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id   INTEGER NOT NULL
            REFERENCES members(id) ON DELETE CASCADE,
        member_name TEXT    NOT NULL,
        check_in    TEXT    NOT NULL CHECK(check_in GLOB '????-??-??*'),
        method      TEXT    DEFAULT 'barcode'
    )""")

    # ── Safe migration: add new columns to existing DB without breaking it ──────
    # Uses "ALTER TABLE ... ADD COLUMN IF NOT EXISTS" equivalent for SQLite
    # (SQLite doesn't support IF NOT EXISTS on ALTER, so we catch the error)
    existing_cols = {row[1] for row in c.execute("PRAGMA table_info(members)")}
    for col, definition in [
        ("total_price",        "REAL DEFAULT 0"),
        ("amount_paid",        "REAL DEFAULT 0"),
        ("remaining_debt",     "REAL DEFAULT 0"),
        ("trainer_id",         "INTEGER"),
        ("sessions_remaining", "INTEGER DEFAULT 0"),
        ("loyalty_points",     "INTEGER DEFAULT 0"),
    ]:
        if col not in existing_cols:
            try: c.execute("ALTER TABLE members ADD COLUMN " + col + " " + definition)
            except Exception: pass

    # Upgrade packages table columns
    existing_pkg_cols = {row[1] for row in c.execute("PRAGMA table_info(packages)")}
    for col, definition in [
        ("sauna_sessions", "INTEGER DEFAULT 0"),
        ("jacuzzi_sessions", "INTEGER DEFAULT 0"),
        ("invitation_sessions", "INTEGER DEFAULT 0"),
        ("boxing_sessions", "INTEGER DEFAULT 0"),
        ("sessions_limit", "INTEGER DEFAULT 0"),
    ]:
        if col not in existing_pkg_cols:
            try: c.execute("ALTER TABLE packages ADD COLUMN " + col + " " + definition)
            except Exception: pass

    # Upgrade attendance table columns
    existing_att_cols = {row[1] for row in c.execute("PRAGMA table_info(attendance)")}
    for col, definition in [
        ("status",  "TEXT DEFAULT 'success'"),
        ("message", "TEXT")
    ]:
        if col not in existing_att_cols:
            try: c.execute("ALTER TABLE attendance ADD COLUMN " + col + " " + definition)
            except Exception: pass

    # Migrate shifts table — add missing columns if upgrading from old schema
    shift_cols = {row[1] for row in c.execute("PRAGMA table_info(shifts)")}
    for col, definition in [
        ("total_pos",       "REAL DEFAULT 0"),
        ("closed",          "INTEGER DEFAULT 0"),
        ("live_updated_at", "TEXT"),
    ]:
        if col not in shift_cols:
            try: c.execute("ALTER TABLE shifts ADD COLUMN " + col + " " + definition)
            except Exception: pass

    # Add photo_path and card_code columns to members if upgrading
    mem_cols = {row[1] for row in c.execute("PRAGMA table_info(members)")}
    if "photo_path" not in mem_cols:
        try: c.execute("ALTER TABLE members ADD COLUMN photo_path TEXT")
        except Exception: pass
    if "card_code" not in mem_cols:
        try: c.execute("ALTER TABLE members ADD COLUMN card_code TEXT")
        except Exception: pass
    if "created_by" not in mem_cols:
        try: c.execute("ALTER TABLE members ADD COLUMN created_by TEXT")
        except Exception: pass

    # Migrate staff table — add permissions column if upgrading
    staff_cols = {row[1] for row in c.execute("PRAGMA table_info(staff)")}
    if "permissions" not in staff_cols:
        try: c.execute("ALTER TABLE staff ADD COLUMN permissions TEXT")
        except Exception: pass
    if "role" not in staff_cols:
        try: c.execute("ALTER TABLE staff ADD COLUMN role TEXT DEFAULT 'receptionist'")
        except Exception: pass

    # Audit log — every sensitive action recorded permanently
    c.execute("""CREATE TABLE IF NOT EXISTS audit_log (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp   TEXT    NOT NULL,
        staff_name  TEXT    NOT NULL,
        action      TEXT    NOT NULL,
        target      TEXT,
        details     TEXT
    )""")

    # Member Measurements — enhanced profile tracking
    c.execute("""CREATE TABLE IF NOT EXISTS member_measurements (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id   INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
        recorded_at TEXT    NOT NULL,
        weight      REAL,
        height      REAL,
        fat_pct     REAL,
        muscle_pct  REAL,
        chest       REAL,
        waist       REAL,
        hips        REAL,
        notes       TEXT
    )""")

    # ── Retail POS Tables ──
    # Categories
    c.execute("""CREATE TABLE IF NOT EXISTS pos_categories (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        name        TEXT NOT NULL UNIQUE,
        created_at  TEXT NOT NULL
    )""")

    # Products
    c.execute("""CREATE TABLE IF NOT EXISTS pos_products (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        name          TEXT NOT NULL,
        description   TEXT,
        category_id   INTEGER REFERENCES pos_categories(id) ON DELETE SET NULL,
        cost_price    REAL NOT NULL CHECK(cost_price >= 0),
        selling_price REAL NOT NULL CHECK(selling_price >= 0),
        image_path    TEXT,
        active        INTEGER DEFAULT 1 CHECK(active IN (0, 1)),
        created_at    TEXT NOT NULL
    )""")

    # Variants
    c.execute("""CREATE TABLE IF NOT EXISTS pos_product_variants (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id  INTEGER NOT NULL REFERENCES pos_products(id) ON DELETE CASCADE,
        size        TEXT NOT NULL,
        color       TEXT NOT NULL,
        barcode     TEXT UNIQUE,
        stock       INTEGER DEFAULT 0 CHECK(stock >= 0),
        sku         TEXT UNIQUE,
        created_at  TEXT NOT NULL
    )""")

    # Orders
    c.execute("""CREATE TABLE IF NOT EXISTS pos_orders (
        id                     INTEGER PRIMARY KEY AUTOINCREMENT,
        transaction_id         INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
        member_id              INTEGER REFERENCES members(id) ON DELETE SET NULL,
        customer_name          TEXT NOT NULL,
        subtotal               REAL NOT NULL CHECK(subtotal >= 0),
        discount               REAL DEFAULT 0 CHECK(discount >= 0),
        total                  REAL NOT NULL CHECK(total >= 0),
        payment_method         TEXT NOT NULL,
        split_details          TEXT,
        staff_name             TEXT NOT NULL,
        shift_id               INTEGER REFERENCES shifts(id) ON DELETE SET NULL,
        loyalty_points_earned  INTEGER DEFAULT 0,
        loyalty_points_redeemed INTEGER DEFAULT 0,
        status                 TEXT NOT NULL DEFAULT 'completed' CHECK(status IN ('completed', 'returned', 'partially_returned')),
        created_at             TEXT NOT NULL
    )""")

    # Order Items
    c.execute("""CREATE TABLE IF NOT EXISTS pos_order_items (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id    INTEGER NOT NULL REFERENCES pos_orders(id) ON DELETE CASCADE,
        product_id  INTEGER NOT NULL REFERENCES pos_products(id),
        variant_id  INTEGER REFERENCES pos_product_variants(id) ON DELETE SET NULL,
        qty         INTEGER NOT NULL CHECK(qty > 0),
        unit_price  REAL NOT NULL CHECK(unit_price >= 0),
        cost_price  REAL NOT NULL CHECK(cost_price >= 0),
        line_total  REAL NOT NULL CHECK(line_total >= 0)
    )""")

    # Returns
    c.execute("""CREATE TABLE IF NOT EXISTS pos_returns (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id       INTEGER NOT NULL REFERENCES pos_orders(id),
        variant_id     INTEGER REFERENCES pos_product_variants(id),
        qty            INTEGER NOT NULL CHECK(qty > 0),
        reason         TEXT,
        refund_amount  REAL NOT NULL CHECK(refund_amount >= 0),
        staff_name     TEXT NOT NULL,
        created_at     TEXT NOT NULL
    )""")

    # Coupons
    c.execute("""CREATE TABLE IF NOT EXISTS pos_coupons (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        code           TEXT NOT NULL UNIQUE,
        type           TEXT CHECK(type IN ('percentage', 'flat')) NOT NULL,
        value          REAL NOT NULL,
        active         INTEGER DEFAULT 1 CHECK(active IN (0,1)),
        min_order_amount REAL DEFAULT 0,
        active_until   TEXT
    )""")

    # Indexing for POS tables
    c.execute("CREATE INDEX IF NOT EXISTS idx_pos_products_name ON pos_products(name)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_pos_variants_barcode ON pos_product_variants(barcode)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_pos_variants_product ON pos_product_variants(product_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_pos_orders_member ON pos_orders(member_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_pos_orders_shift ON pos_orders(shift_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_pos_order_items_order ON pos_order_items(order_id)")

    # Migration for package table: pos_discount_pct
    existing_pkg_cols = {row[1] for row in c.execute("PRAGMA table_info(packages)")}
    if "pos_discount_pct" not in existing_pkg_cols:
        try: c.execute("ALTER TABLE packages ADD COLUMN pos_discount_pct REAL DEFAULT 0")
        except Exception: pass

    # ── Performance: WAL mode + synchronous (set ONCE at init, NOT per-connection) ──
    try:
        conn.commit()
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    except Exception:
        pass

    # ── Performance Indexes — fast lookups on commonly queried columns ──
    c.execute("CREATE INDEX IF NOT EXISTS idx_members_section    ON members(section)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_members_end_date   ON members(end_date)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_members_mobile     ON members(mobile)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_members_debt       ON members(remaining_debt)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_tx_timestamp       ON transactions(timestamp)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_tx_section         ON transactions(section)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_tx_staff           ON transactions(staff_name)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_expenses_date      ON expenses(date)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_attendance_checkin  ON attendance(check_in)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_payments_member     ON payments(member_id)")

    # ── Performance: Composite indexes for common query patterns ──
    c.execute("CREATE INDEX IF NOT EXISTS idx_attendance_member_date  ON attendance(member_id, check_in)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_tx_date_section         ON transactions(date(timestamp), section)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_members_name            ON members(name)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_members_freeze          ON members(freeze_date)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_meas_member_date        ON member_measurements(member_id, recorded_at)")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_members_card_code ON members(card_code) WHERE card_code IS NOT NULL")
    c.execute("CREATE INDEX IF NOT EXISTS idx_members_section_end_date ON members(section, end_date)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_members_section_debt     ON members(section, remaining_debt)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_audit_log_timestamp      ON audit_log(timestamp)")

    # ── Phase 1 v5.0: Class Scheduling & Booking System ──────────────────────────
    # Classes — group fitness classes (Spinning, Yoga, HIIT, etc.)
    c.execute("""CREATE TABLE IF NOT EXISTS classes (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        name             TEXT    NOT NULL,
        description      TEXT,
        trainer_id       INTEGER REFERENCES trainers(id) ON DELETE SET NULL,
        capacity         INTEGER DEFAULT 20,
        duration_minutes INTEGER DEFAULT 60,
        color            TEXT    DEFAULT '#4CAF50',
        section          TEXT    DEFAULT 'gym',
        active           INTEGER DEFAULT 1,
        created_at       TEXT    NOT NULL
    )""")

    # Class schedule — weekly recurring + one-off sessions
    c.execute("""CREATE TABLE IF NOT EXISTS class_schedule (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        class_id        INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
        day_of_week     INTEGER CHECK(day_of_week BETWEEN 0 AND 6),  -- 0=Sunday, NULL for one-off
        start_time      TEXT    NOT NULL,
        end_time        TEXT    NOT NULL,
        room            TEXT,
        recurring       INTEGER DEFAULT 1,    -- 1=weekly recurring, 0=one-off
        specific_date   TEXT,                  -- for one-off sessions: 'YYYY-MM-DD'
        active          INTEGER DEFAULT 1,
        created_at      TEXT    NOT NULL
    )""")

    # Class bookings — member reservations with waitlist support
    c.execute("""CREATE TABLE IF NOT EXISTS class_bookings (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        schedule_id     INTEGER NOT NULL REFERENCES class_schedule(id) ON DELETE CASCADE,
        member_id       INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
        booking_date    TEXT    NOT NULL,
        status          TEXT    DEFAULT 'booked'
            CHECK(status IN ('booked','attended','cancelled','no_show','waitlist')),
        waitlist_position INTEGER,
        booked_at       TEXT    NOT NULL,
        cancelled_at    TEXT,
        attended_at     TEXT,
        staff_name      TEXT,
        notes           TEXT
    )""")

    # ── Phase 1 v5.0: Online Payment Integration ─────────────────────────────────
    c.execute("""CREATE TABLE IF NOT EXISTS online_payments (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id       INTEGER REFERENCES members(id) ON DELETE SET NULL,
        member_name     TEXT,
        amount          REAL    NOT NULL CHECK(amount > 0),
        currency        TEXT    DEFAULT 'EGP',
        gateway         TEXT    NOT NULL,
        transaction_id  TEXT    UNIQUE,
        order_id        TEXT,
        status          TEXT    DEFAULT 'pending'
            CHECK(status IN ('pending','completed','failed','refunded','expired')),
        payment_method  TEXT,
        payment_url     TEXT,
        reference_code  TEXT,
        metadata        TEXT,
        error_message   TEXT,
        created_at      TEXT    NOT NULL,
        completed_at    TEXT,
        refunded_at     TEXT
    )""")

    # ── Phase 1 v5.0: Digital Contracts & Waivers ────────────────────────────────
    # Contract templates — reusable waiver/membership agreement templates
    c.execute("""CREATE TABLE IF NOT EXISTS contract_templates (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        name        TEXT    NOT NULL,
        body_html   TEXT    NOT NULL,
        body_text   TEXT,
        type        TEXT    DEFAULT 'membership'
            CHECK(type IN ('membership','waiver','pt','custom')),
        is_default  INTEGER DEFAULT 0,
        active      INTEGER DEFAULT 1,
        created_at  TEXT    NOT NULL,
        updated_at  TEXT
    )""")

    # Signed contracts — electronically signed documents
    c.execute("""CREATE TABLE IF NOT EXISTS signed_contracts (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        template_id     INTEGER REFERENCES contract_templates(id) ON DELETE SET NULL,
        member_id       INTEGER REFERENCES members(id) ON DELETE CASCADE,
        member_name     TEXT    NOT NULL,
        contract_body   TEXT    NOT NULL,
        signature_data  TEXT,
        signed_at       TEXT    NOT NULL,
        ip_address      TEXT,
        user_agent      TEXT,
        staff_name      TEXT,
        voided          INTEGER DEFAULT 0,
        voided_at       TEXT,
        voided_by       TEXT
    )""")

    # ── Phase 1 v5.0: Performance Indexes for new tables ─────────────────────────
    c.execute("CREATE INDEX IF NOT EXISTS idx_classes_active          ON classes(active)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_class_schedule_class    ON class_schedule(class_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_class_schedule_day      ON class_schedule(day_of_week)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_class_bookings_schedule ON class_bookings(schedule_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_class_bookings_member   ON class_bookings(member_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_class_bookings_date     ON class_bookings(booking_date)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_class_bookings_status   ON class_bookings(status)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_online_payments_member  ON online_payments(member_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_online_payments_status  ON online_payments(status)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_online_payments_gateway ON online_payments(gateway)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_signed_contracts_member ON signed_contracts(member_id)")

    conn.commit()
    conn.close()


# ─── PERMISSIONS HELPERS ──────────────────────────────────────────────────────

def get_staff_row(name: str) -> dict | None:
    """Return full staff row as dict, or None."""
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM staff WHERE name=?", (name,))
    row = c.fetchone()
    return dict(row) if row else None


def get_staff_permissions(name: str) -> dict:
    """Return effective permissions dict for a staff member.
    Priority: individual override JSON > role defaults.
    """
    import json
    from permissions import ROLE_DEFAULTS, ALL_PERMISSIONS
    row = get_staff_row(name)
    if not row:
        return {p: False for p in ALL_PERMISSIONS}
    # Individual override?
    if row.get("permissions"):
        try:
            return json.loads(row["permissions"])
        except Exception:
            pass
    # Role defaults
    role = row.get("role", "receptionist")
    return dict(ROLE_DEFAULTS.get(role, ROLE_DEFAULTS["receptionist"]))


def set_staff_permissions(name: str, perms: dict):
    """Save individual permissions override for a staff member."""
    import json
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE staff SET permissions=? WHERE name=?",
              (json.dumps(perms), name))
    conn.commit()


def set_staff_role(name: str, role: str):
    """Change staff role and clear individual override."""
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE staff SET role=?, permissions=NULL WHERE name=?", (role, name))
    conn.commit()


def generate_unique_card_codes(count: int, digits: int = 6) -> list[str]:
    """Generate `count` unique random numeric codes not already in DB."""
    import random
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT card_code FROM members WHERE card_code IS NOT NULL")
    existing = {row[0] for row in c.fetchall()}
    low  = 10 ** (digits - 1)
    high = 10 ** digits - 1
    result = []
    attempts = 0
    while len(result) < count and attempts < count * 20:
        code = str(random.randint(low, high))
        if code not in existing and code not in result:
            result.append(code)
        attempts += 1
    return result


def get_member_by_card_code(code: str) -> dict | None:
    """Find a member by their card_code."""
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM members WHERE card_code=?", (code.strip(),))
    row = c.fetchone()
    return dict(row) if row else None


# ─── OWNER PASSWORD HELPERS ───────────────────────────────────────────────────



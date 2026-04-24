"""
SCRANTON GIRLS ROCK — Local Admin Server
=========================================
This is a tiny local web server that connects the SGR admin HTML form
to your sgr_people.db database. It runs only on your Mac, never
on the internet.

HOW TO USE:
1. Put this file in your database folder (same place as sgr_people.db)
2. Open Terminal, navigate to the folder:  cd ~/database
3. Run: python3 sgr_server.py
4. Open sgr_admin.html in your browser (double-click it)
5. Leave Terminal open while you use the form
6. To stop the server: press Ctrl+C in Terminal

The server runs at http://localhost:5050
"""

import sqlite3
import json
import os
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

DB_PATH = "sgr_people.db"
PORT    = 5050

# ─────────────────────────────────────────────
# DB HELPERS
# ─────────────────────────────────────────────

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def ensure_columns():
    """Add any missing columns and tables."""
    conn = get_conn()
    cur  = conn.cursor()

    # background_checks columns
    cur.execute("PRAGMA table_info(background_checks)")
    cols = [r[1] for r in cur.fetchall()]
    if 'request_date' not in cols:
        cur.execute("ALTER TABLE background_checks ADD COLUMN request_date TEXT")
        print("  ✅ Added request_date to background_checks")
    if 'received_date' not in cols:
        cur.execute("ALTER TABLE background_checks ADD COLUMN received_date TEXT")
        print("  ✅ Added received_date to background_checks")

    # certifications_log table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS certifications_log (
            cert_id         INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id       INTEGER NOT NULL REFERENCES people(person_id),
            cert_type       TEXT NOT NULL,
            license_number  TEXT,
            issuing_org     TEXT,
            issued_date     TEXT,
            expiry_date     TEXT,
            verified        INTEGER DEFAULT 0,
            notes           TEXT,
            created_at      TEXT DEFAULT (date('now')),
            updated_at      TEXT DEFAULT (date('now'))
        )
    """)
    print("  ✅ certifications_log table ready")

    # outreach_tracker table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS outreach_tracker (
            outreach_id         INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id           INTEGER NOT NULL REFERENCES people(person_id),
            camp_year           INTEGER NOT NULL DEFAULT 2026,
            email_sent          INTEGER DEFAULT 0,
            email_sent_date     TEXT,
            role_clarification_needed   INTEGER DEFAULT 0,
            role_clarification_received INTEGER DEFAULT 0,
            schedule_clarification_needed   INTEGER DEFAULT 0,
            schedule_clarification_received INTEGER DEFAULT 0,
            follow_up_needed    INTEGER DEFAULT 0,
            avail_mon           TEXT,
            avail_tue           TEXT,
            avail_wed           TEXT,
            avail_thu           TEXT,
            avail_fri           TEXT,
            avail_sat           TEXT,
            notes               TEXT,
            updated_at          TEXT DEFAULT (datetime('now')),
            UNIQUE(person_id, camp_year)
        )
    """)
    # Add follow_up_needed to existing tables if missing
    cur.execute("PRAGMA table_info(outreach_tracker)")
    ot_cols = [r[1] for r in cur.fetchall()]
    if 'follow_up_needed' not in ot_cols:
        cur.execute("ALTER TABLE outreach_tracker ADD COLUMN follow_up_needed INTEGER DEFAULT 0")
        print("  ✅ Added follow_up_needed to outreach_tracker")
    print("  ✅ outreach_tracker table ready")

    # volunteer_instruments columns check
    cur.execute("PRAGMA table_info(volunteer_instruments)")
    vi_cols = [r[1] for r in cur.fetchall()]
    if 'teaching_comfort' not in vi_cols:
        cur.execute("ALTER TABLE volunteer_instruments ADD COLUMN teaching_comfort TEXT")
        print("  ✅ Added teaching_comfort to volunteer_instruments")

    conn.commit()
    conn.close()

# ─────────────────────────────────────────────
# REQUEST HANDLER
# ─────────────────────────────────────────────

class Handler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        """Custom log — cleaner output."""
        print(f"  → {args[0]} {args[1]}")

    def send_json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', len(body))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_GET(self):
        path = urlparse(self.path).path

        # GET /volunteers — list all volunteers for dropdown
        if path == '/volunteers':
            conn = get_conn()
            cur  = conn.cursor()
            cur.execute("""
                SELECT person_id,
                       sgr_id,
                       legal_first_name || ' ' || legal_last_name AS full_name
                FROM people
                WHERE is_volunteer = 1
                ORDER BY legal_first_name, legal_last_name
            """)
            rows = [dict(r) for r in cur.fetchall()]
            conn.close()
            self.send_json(rows)

        # GET /background_check/<person_id> — get existing check for a volunteer
        elif path.startswith('/background_check/'):
            try:
                pid  = int(path.split('/')[-1])
                conn = get_conn()
                cur  = conn.cursor()
                cur.execute("""
                    SELECT b.check_id, b.check_type, b.status,
                           b.completed_date, b.expiry_date, b.notes,
                           b.request_date, b.received_date
                    FROM background_checks b
                    WHERE b.person_id = ?
                    ORDER BY b.check_id DESC
                    LIMIT 1
                """, (pid,))
                row = cur.fetchone()
                conn.close()
                self.send_json(dict(row) if row else {})
            except Exception as e:
                self.send_json({'error': str(e)}, 500)

        # GET /bg_check_status — full status table for all volunteers
        elif path == '/bg_check_status':
            conn = get_conn()
            cur  = conn.cursor()
            cur.execute("""
                SELECT
                    p.sgr_id,
                    p.legal_first_name || ' ' || p.legal_last_name AS full_name,
                    p.email,
                    b.check_type,
                    b.completed_date,
                    b.expiry_date,
                    b.status,
                    b.request_date,
                    b.received_date
                FROM people p
                LEFT JOIN (
                    SELECT person_id,
                           check_type, completed_date, expiry_date,
                           status, request_date, received_date,
                           ROW_NUMBER() OVER (PARTITION BY person_id ORDER BY check_id DESC) AS rn
                    FROM background_checks
                ) b ON p.person_id = b.person_id AND b.rn = 1
                WHERE p.is_volunteer = 1
                ORDER BY
                    CASE b.status
                        WHEN 'Banned'  THEN 1
                        WHEN 'Failed'  THEN 2
                        WHEN 'Pending' THEN 3
                        ELSE 4
                    END,
                    p.legal_last_name
            """)
            rows = [dict(r) for r in cur.fetchall()]
            conn.close()
            self.send_json(rows)

        # GET /certification/<pid>?type=X — get existing cert
        elif path.startswith('/certification/'):
            try:
                pid      = int(path.split('/')[-1])
                params   = urlparse(self.path).query
                cert_type = ''
                for p in params.split('&'):
                    if p.startswith('type='):
                        cert_type = p[5:].replace('%20',' ').replace('%2B','+').replace('%2F','/')
                conn = get_conn()
                cur  = conn.cursor()
                cur.execute("""
                    SELECT cert_id, cert_type, license_number, issuing_org,
                           issued_date, expiry_date, verified, notes
                    FROM certifications_log
                    WHERE person_id = ? AND cert_type = ?
                    ORDER BY cert_id DESC LIMIT 1
                """, (pid, cert_type))
                row = cur.fetchone()
                conn.close()
                self.send_json(dict(row) if row else {})
            except Exception as e:
                self.send_json({'error': str(e)}, 500)

        # GET /outreach — all volunteers with outreach status
        elif path == '/outreach':
            conn = get_conn()
            cur  = conn.cursor()
            cur.execute("""
                SELECT
                    p.person_id, p.sgr_id,
                    p.legal_first_name || ' ' || p.legal_last_name AS full_name,
                    p.email,
                    vd.availability_tier,
                    b.status AS bg_status,
                    b.expiry_date AS bg_expiry,
                    o.outreach_id,
                    o.email_sent, o.email_sent_date,
                    o.role_clarification_needed, o.role_clarification_received,
                    o.schedule_clarification_needed, o.schedule_clarification_received,
                    o.follow_up_needed,
                    o.avail_mon, o.avail_tue, o.avail_wed,
                    o.avail_thu, o.avail_fri, o.avail_sat,
                    o.notes
                FROM people p
                LEFT JOIN volunteer_details vd ON p.person_id = vd.person_id
                LEFT JOIN (
                    SELECT person_id, status, expiry_date,
                           ROW_NUMBER() OVER (PARTITION BY person_id ORDER BY check_id DESC) AS rn
                    FROM background_checks
                ) b ON p.person_id = b.person_id AND b.rn = 1
                LEFT JOIN outreach_tracker o ON p.person_id = o.person_id AND o.camp_year = 2026
                WHERE p.is_volunteer = 1
                ORDER BY
                    CASE WHEN o.follow_up_needed = 1 THEN 0
                         WHEN o.email_sent IS NULL OR o.email_sent = 0 THEN 1
                         ELSE 2 END,
                    p.legal_first_name, p.legal_last_name
            """)
            rows = [dict(r) for r in cur.fetchall()]
            conn.close()
            self.send_json(rows)

        # GET /volunteer_instruments/<pid> — instruments for a volunteer
        elif path.startswith('/volunteer_instruments/'):
            try:
                pid  = int(path.split('/')[-1])
                conn = get_conn()
                cur  = conn.cursor()
                cur.execute("""
                    SELECT i.name AS instrument, vi.teaching_comfort
                    FROM volunteer_instruments vi
                    JOIN instruments i ON vi.instrument_id = i.instrument_id
                    WHERE vi.person_id = ?
                    ORDER BY i.name
                """, (pid,))
                rows = [dict(r) for r in cur.fetchall()]
                conn.close()
                self.send_json({'assigned': rows, 'all_instruments': []})
            except Exception as e:
                self.send_json({'error': str(e)}, 500)

        # GET /cert_status — all certs for status table
        elif path == '/cert_status':
            conn = get_conn()
            cur  = conn.cursor()
            cur.execute("""
                SELECT
                    p.sgr_id,
                    p.legal_first_name || ' ' || p.legal_last_name AS full_name,
                    c.cert_type,
                    c.license_number,
                    c.issuing_org,
                    c.issued_date,
                    c.expiry_date,
                    c.verified,
                    c.notes
                FROM certifications_log c
                JOIN people p ON c.person_id = p.person_id
                ORDER BY p.legal_last_name, c.cert_type
            """)
            rows = [dict(r) for r in cur.fetchall()]
            conn.close()
            self.send_json(rows)

        # POST /outreach — save outreach tracker row
        elif path == '/outreach':
            try:
                length = int(self.headers.get('Content-Length', 0))
                body   = json.loads(self.rfile.read(length))
                pid    = body.get('person_id')
                conn   = get_conn()
                cur    = conn.cursor()
                cur.execute("""
                    INSERT INTO outreach_tracker (
                        person_id, camp_year, email_sent, email_sent_date,
                        role_clarification_needed, role_clarification_received,
                        schedule_clarification_needed, schedule_clarification_received,
                        avail_mon, avail_tue, avail_wed, avail_thu, avail_fri, avail_sat,
                        notes, updated_at
                    ) VALUES (?,2026,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))
                    ON CONFLICT(person_id, camp_year) DO UPDATE SET
                        email_sent=excluded.email_sent,
                        email_sent_date=excluded.email_sent_date,
                        role_clarification_needed=excluded.role_clarification_needed,
                        role_clarification_received=excluded.role_clarification_received,
                        schedule_clarification_needed=excluded.schedule_clarification_needed,
                        schedule_clarification_received=excluded.schedule_clarification_received,
                        avail_mon=excluded.avail_mon, avail_tue=excluded.avail_tue,
                        avail_wed=excluded.avail_wed, avail_thu=excluded.avail_thu,
                        avail_fri=excluded.avail_fri, avail_sat=excluded.avail_sat,
                        notes=excluded.notes, updated_at=datetime('now')
                """, (
                    pid,
                    body.get('email_sent', 0), body.get('email_sent_date'),
                    body.get('role_clarification_needed', 0), body.get('role_clarification_received', 0),
                    body.get('schedule_clarification_needed', 0), body.get('schedule_clarification_received', 0),
                    body.get('follow_up_needed', 0),
                    body.get('avail_mon'), body.get('avail_tue'), body.get('avail_wed'),
                    body.get('avail_thu'), body.get('avail_fri'), body.get('avail_sat'),
                    body.get('notes')
                ))
                conn.commit()
                conn.close()
                self.send_json({'success': True})
            except Exception as e:
                self.send_json({'error': str(e)}, 500)

        # POST /volunteer_instruments — save instrument assignments (name-based)
        elif path == '/volunteer_instruments':
            try:
                length = int(self.headers.get('Content-Length', 0))
                body   = json.loads(self.rfile.read(length))
                pid    = body.get('person_id')
                instrs = body.get('instruments', [])
                conn   = get_conn()
                cur    = conn.cursor()
                cur.execute("DELETE FROM volunteer_instruments WHERE person_id = ?", (pid,))
                for item in instrs:
                    instr_name = item.get('instrument', '').strip()
                    if not instr_name:
                        continue
                    # Get or create instrument by name
                    cur.execute("SELECT instrument_id FROM instruments WHERE LOWER(name) = LOWER(?)", (instr_name,))
                    row = cur.fetchone()
                    if row:
                        iid = row['instrument_id']
                    else:
                        cur.execute("INSERT INTO instruments (name) VALUES (?)", (instr_name,))
                        iid = cur.lastrowid
                    cur.execute("""
                        INSERT INTO volunteer_instruments (person_id, instrument_id, teaching_comfort)
                        VALUES (?,?,?)
                    """, (pid, iid, item.get('teaching_comfort')))
                conn.commit()
                conn.close()
                self.send_json({'success': True})
            except Exception as e:
                self.send_json({'error': str(e)}, 500)

        # POST /certification — save or update a certification
        elif path == '/certification':
            try:
                length  = int(self.headers.get('Content-Length', 0))
                body    = json.loads(self.rfile.read(length))
                pid     = body.get('person_id')
                conn    = get_conn()
                cur     = conn.cursor()

                cur.execute("""
                    SELECT legal_first_name || ' ' || legal_last_name AS full_name
                    FROM people WHERE person_id = ?
                """, (pid,))
                person = cur.fetchone()
                if not person:
                    self.send_json({'error': 'Volunteer not found'}, 404)
                    conn.close()
                    return

                # Check for existing record of same type
                cur.execute("""
                    SELECT cert_id FROM certifications_log
                    WHERE person_id = ? AND cert_type = ?
                    ORDER BY cert_id DESC LIMIT 1
                """, (pid, body.get('cert_type')))
                existing = cur.fetchone()

                if existing:
                    cur.execute("""
                        UPDATE certifications_log SET
                            license_number = ?, issuing_org = ?,
                            issued_date = ?, expiry_date = ?,
                            verified = ?, notes = ?,
                            updated_at = date('now')
                        WHERE cert_id = ?
                    """, (
                        body.get('license_number'), body.get('issuing_org'),
                        body.get('issued_date'),    body.get('expiry_date'),
                        body.get('verified', 0),    body.get('notes'),
                        existing['cert_id']
                    ))
                    action = 'updated'
                else:
                    cur.execute("""
                        INSERT INTO certifications_log
                            (person_id, cert_type, license_number, issuing_org,
                             issued_date, expiry_date, verified, notes)
                        VALUES (?,?,?,?,?,?,?,?)
                    """, (
                        pid,
                        body.get('cert_type'),      body.get('license_number'),
                        body.get('issuing_org'),     body.get('issued_date'),
                        body.get('expiry_date'),     body.get('verified', 0),
                        body.get('notes'),
                    ))
                    action = 'created'

                conn.commit()
                conn.close()
                self.send_json({'success': True, 'action': action, 'name': person['full_name']})

            except Exception as e:
                import traceback; traceback.print_exc()
                self.send_json({'error': str(e)}, 500)

        else:
            self.send_json({'error': 'Not found'}, 404)

    def do_POST(self):
        path = urlparse(self.path).path

        # POST /background_check — save or update a background check
        if path == '/background_check':
            try:
                length  = int(self.headers.get('Content-Length', 0))
                body    = json.loads(self.rfile.read(length))
                pid     = body.get('person_id')
                conn    = get_conn()
                cur     = conn.cursor()

                # Get volunteer name for confirmation message
                cur.execute("""
                    SELECT legal_first_name || ' ' || legal_last_name AS full_name
                    FROM people WHERE person_id = ?
                """, (pid,))
                person = cur.fetchone()
                if not person:
                    self.send_json({'error': 'Volunteer not found'}, 404)
                    conn.close()
                    return

                # Check if a PATCH record already exists for this person + type
                cur.execute("""
                    SELECT check_id FROM background_checks
                    WHERE person_id = ? AND check_type = ?
                    ORDER BY check_id DESC LIMIT 1
                """, (pid, body.get('check_type')))
                existing = cur.fetchone()

                if existing:
                    # UPDATE existing record
                    cur.execute("""
                        UPDATE background_checks SET
                            status         = ?,
                            completed_date = ?,
                            received_date  = ?,
                            request_date   = ?,
                            notes          = ?
                        WHERE check_id = ?
                    """, (
                        body.get('status'),
                        body.get('completed_date'),
                        body.get('received_date'),
                        body.get('request_date'),
                        body.get('notes'),
                        existing['check_id']
                    ))
                    action = 'updated'
                else:
                    # INSERT new record
                    cur.execute("""
                        INSERT INTO background_checks
                            (person_id, check_type, status,
                             completed_date, received_date, request_date, notes)
                        VALUES (?,?,?,?,?,?,?)
                    """, (
                        pid,
                        body.get('check_type'),
                        body.get('status'),
                        body.get('completed_date'),
                        body.get('received_date'),
                        body.get('request_date'),
                        body.get('notes'),
                    ))
                    action = 'created'

                # Log the update in change history
                cur.execute("PRAGMA table_info(people_change_history)")
                ch_cols = [r[1] for r in cur.fetchall()]
                field_col = 'field_name' if 'field_name' in ch_cols else 'changed_field'
                cur.execute(f"""
                    INSERT INTO people_change_history
                        (person_id, changed_at, db_table, {field_col}, old_value, new_value, is_safety_critical)
                    VALUES (?, datetime('now'), 'background_checks', 'status', NULL, ?, 0)
                """ if 'db_table' in ch_cols else f"""
                    INSERT INTO people_change_history
                        (person_id, changed_at, {field_col}, old_value, new_value, is_safety_critical)
                    VALUES (?, datetime('now'), 'BG Check: ' || ?, NULL, ?, 0)
                """, (pid, body.get('check_type'), body.get('status')))

                conn.commit()
                conn.close()

                self.send_json({
                    'success': True,
                    'action':  action,
                    'name':    person['full_name']
                })

            except Exception as e:
                import traceback
                traceback.print_exc()
                self.send_json({'error': str(e)}, 500)

        # POST /outreach — save outreach tracker row
        elif path == '/outreach':
            try:
                length = int(self.headers.get('Content-Length', 0))
                body   = json.loads(self.rfile.read(length))
                pid    = body.get('person_id')
                conn   = get_conn()
                cur    = conn.cursor()
                cur.execute("""
                    INSERT INTO outreach_tracker (
                        person_id, camp_year, email_sent, email_sent_date,
                        role_clarification_needed, role_clarification_received,
                        schedule_clarification_needed, schedule_clarification_received,
                        avail_mon, avail_tue, avail_wed, avail_thu, avail_fri, avail_sat,
                        notes, updated_at
                    ) VALUES (?,2026,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))
                    ON CONFLICT(person_id, camp_year) DO UPDATE SET
                        email_sent=excluded.email_sent,
                        email_sent_date=excluded.email_sent_date,
                        role_clarification_needed=excluded.role_clarification_needed,
                        role_clarification_received=excluded.role_clarification_received,
                        schedule_clarification_needed=excluded.schedule_clarification_needed,
                        schedule_clarification_received=excluded.schedule_clarification_received,
                        avail_mon=excluded.avail_mon, avail_tue=excluded.avail_tue,
                        avail_wed=excluded.avail_wed, avail_thu=excluded.avail_thu,
                        avail_fri=excluded.avail_fri, avail_sat=excluded.avail_sat,
                        notes=excluded.notes, updated_at=datetime('now')
                """, (
                    pid,
                    body.get('email_sent', 0), body.get('email_sent_date'),
                    body.get('role_clarification_needed', 0), body.get('role_clarification_received', 0),
                    body.get('schedule_clarification_needed', 0), body.get('schedule_clarification_received', 0),
                    body.get('follow_up_needed', 0),
                    body.get('avail_mon'), body.get('avail_tue'), body.get('avail_wed'),
                    body.get('avail_thu'), body.get('avail_fri'), body.get('avail_sat'),
                    body.get('notes')
                ))
                conn.commit()
                conn.close()
                self.send_json({'success': True})
            except Exception as e:
                self.send_json({'error': str(e)}, 500)

        # POST /volunteer_instruments — save instrument assignments (name-based)
        elif path == '/volunteer_instruments':
            try:
                length = int(self.headers.get('Content-Length', 0))
                body   = json.loads(self.rfile.read(length))
                pid    = body.get('person_id')
                instrs = body.get('instruments', [])
                conn   = get_conn()
                cur    = conn.cursor()
                cur.execute("DELETE FROM volunteer_instruments WHERE person_id = ?", (pid,))
                for item in instrs:
                    instr_name = item.get('instrument', '').strip()
                    if not instr_name:
                        continue
                    # Get or create instrument by name
                    cur.execute("SELECT instrument_id FROM instruments WHERE LOWER(name) = LOWER(?)", (instr_name,))
                    row = cur.fetchone()
                    if row:
                        iid = row['instrument_id']
                    else:
                        cur.execute("INSERT INTO instruments (name) VALUES (?)", (instr_name,))
                        iid = cur.lastrowid
                    cur.execute("""
                        INSERT INTO volunteer_instruments (person_id, instrument_id, teaching_comfort)
                        VALUES (?,?,?)
                    """, (pid, iid, item.get('teaching_comfort')))
                conn.commit()
                conn.close()
                self.send_json({'success': True})
            except Exception as e:
                self.send_json({'error': str(e)}, 500)

        # POST /certification — save or update a certification
        elif path == '/certification':
            try:
                length  = int(self.headers.get('Content-Length', 0))
                body    = json.loads(self.rfile.read(length))
                pid     = body.get('person_id')
                conn    = get_conn()
                cur     = conn.cursor()

                cur.execute("""
                    SELECT legal_first_name || ' ' || legal_last_name AS full_name
                    FROM people WHERE person_id = ?
                """, (pid,))
                person = cur.fetchone()
                if not person:
                    self.send_json({'error': 'Volunteer not found'}, 404)
                    conn.close()
                    return

                # Check for existing record of same type
                cur.execute("""
                    SELECT cert_id FROM certifications_log
                    WHERE person_id = ? AND cert_type = ?
                    ORDER BY cert_id DESC LIMIT 1
                """, (pid, body.get('cert_type')))
                existing = cur.fetchone()

                if existing:
                    cur.execute("""
                        UPDATE certifications_log SET
                            license_number = ?, issuing_org = ?,
                            issued_date = ?, expiry_date = ?,
                            verified = ?, notes = ?,
                            updated_at = date('now')
                        WHERE cert_id = ?
                    """, (
                        body.get('license_number'), body.get('issuing_org'),
                        body.get('issued_date'),    body.get('expiry_date'),
                        body.get('verified', 0),    body.get('notes'),
                        existing['cert_id']
                    ))
                    action = 'updated'
                else:
                    cur.execute("""
                        INSERT INTO certifications_log
                            (person_id, cert_type, license_number, issuing_org,
                             issued_date, expiry_date, verified, notes)
                        VALUES (?,?,?,?,?,?,?,?)
                    """, (
                        pid,
                        body.get('cert_type'),      body.get('license_number'),
                        body.get('issuing_org'),     body.get('issued_date'),
                        body.get('expiry_date'),     body.get('verified', 0),
                        body.get('notes'),
                    ))
                    action = 'created'

                conn.commit()
                conn.close()
                self.send_json({'success': True, 'action': action, 'name': person['full_name']})

            except Exception as e:
                import traceback; traceback.print_exc()
                self.send_json({'error': str(e)}, 500)

        else:
            self.send_json({'error': 'Not found'}, 404)


# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

def main():
    if not os.path.exists(DB_PATH):
        print(f"\n❌ Database not found: '{DB_PATH}'")
        print("   Make sure sgr_people.db is in the same folder as this script.\n")
        return

    print(f"\n⚡ SGR Admin Server starting...")
    ensure_columns()
    print(f"✅ Database connected: {DB_PATH}")
    print(f"✅ Server running at http://localhost:{PORT}")
    print(f"\n   Open sgr_admin.html in your browser to use the form.")
    print(f"   Press Ctrl+C to stop the server.\n")

    server = HTTPServer(('localhost', PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n\n👋 Server stopped.\n")


if __name__ == '__main__':
    main()

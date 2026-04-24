"""
SCRANTON GIRLS ROCK — Camper CSV Import Script
===============================================
Imports camper registration form responses into sgr_people.db.

Key behaviors:
- Every camper gets a permanent SGR-XXXX ID (same format as volunteers)
- Duplicate detection uses CAMPER NAME + PARENT EMAIL together
  (one parent can have multiple campers — each gets their own SGR ID)
- If a volunteer's email matches the parent email, the camper is linked
  to that volunteer as guardian (e.g. Volunteer registering her daughter)
- Resolves duplicate submissions to most recent timestamp
- Tracks changes to existing records, flags safety-critical fields
- Safe to run multiple times

HOW TO USE:
1. Put this script in your database folder (same place as sgr_people.db)
2. Put your camper CSV in the same folder
3. Open Terminal, navigate to the folder:  cd ~/database
4. Run: python3 import_campers.py
"""

import sqlite3
import csv
import os
from datetime import date, datetime

# ─────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────

DB_PATH   = "sgr_people.db"
CSV_PATH  = "Camper_Responses_2026.csv"
CAMP_YEAR = 2026

# Fields tracked in change history (field_key: (display_label, is_safety_critical))
TRACKED_CAMPER_FIELDS = {
    'school_name':          ('School', 0),
    'grade_level':          ('Grade Level', 0),
    'tshirt_size':          ('T-Shirt Size', 0),
    'favorite_musicians':   ('Favorite Musicians', 0),
    'favorite_song':        ('Favorite Song', 0),
    'personality_notes':    ('Personality / Social Notes', 1),
    'additional_staff_notes': ('Additional Staff Notes', 1),
}
TRACKED_MEDICAL_FIELDS = {
    'medical_conditions':   ('Medical Conditions', 1),
    'medications':          ('Medications', 1),
    'allergies':            ('Allergies', 1),
    'food_preferences':     ('Food Preferences', 0),
    'brings_own_food':      ('Brings Own Food', 0),
}

# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────

def clean(val):
    """Strip whitespace, return None if empty or meaningless."""
    if val is None:
        return None
    s = str(val).strip().lstrip("'")  # remove leading apostrophe (Google Sheets text-force trick)
    return None if s.lower() in ('nan', '', 'n/a', 'none') else s

def clean_no(val):
    """Like clean() but also returns None for bare 'No' answers."""
    v = clean(val)
    if v and v.lower() in ('no', 'no.', 'none', 'n/a'):
        return None
    return v

def parse_date(val):
    """Convert various date formats to YYYY-MM-DD."""
    v = clean(val)
    if not v:
        return None
    for fmt in ('%m/%d/%Y', '%Y-%m-%d', '%m-%d-%Y'):
        try:
            return datetime.strptime(v.split(' ')[0], fmt).strftime('%Y-%m-%d')
        except ValueError:
            continue
    return v

def checkbox(val):
    """Convert Yes/No checkbox response to 1/0."""
    v = clean(val)
    if not v:
        return 0
    return 1 if v.lower() in ('yes', 'true', '1') else 0

def generate_sgr_id(cur):
    """Generate next available SGR-XXXX ID."""
    cur.execute("""
        SELECT MAX(CAST(SUBSTR(sgr_id, 5) AS INTEGER))
        FROM people
        WHERE sgr_id IS NOT NULL
    """)
    row = cur.fetchone()
    next_num = (row[0] or 0) + 1
    return f"SGR-{next_num:04d}"

def log_change(cur, person_id, field_name, old_val, new_val, is_safety_critical=0):
    """Write a change record to people_change_history — handles both column name variants."""
    cur.execute("PRAGMA table_info(people_change_history)")
    cols = [r[1] for r in cur.fetchall()]
    col  = 'field_name' if 'field_name' in cols else 'changed_field'
    tbl  = ', db_table' if 'db_table' in cols else ''
    tbl_val = ", 'camper_details'" if 'db_table' in cols else ''
    cur.execute(f"""
        INSERT INTO people_change_history
            (person_id, changed_at{tbl}, {col}, old_value, new_value, is_safety_critical)
        VALUES (?, datetime('now'){tbl_val}, ?, ?, ?, ?)
    """, (
        person_id, field_name,
        str(old_val) if old_val is not None else None,
        str(new_val) if new_val is not None else None,
        is_safety_critical
    ))

def vals_differ(a, b):
    """Compare two values treating None/empty as equivalent."""
    def norm(v):
        if v is None: return ''
        return str(v).strip().lower()
    return norm(a) != norm(b)

def get_or_create_instrument(cur, name):
    """Return instrument_id, creating a new row if needed."""
    clean_name = name.strip().title()
    cur.execute("SELECT instrument_id FROM instruments WHERE LOWER(name) = LOWER(?)", (clean_name,))
    row = cur.fetchone()
    if row:
        return row[0]
    cur.execute("INSERT INTO instruments (name) VALUES (?)", (clean_name,))
    return cur.lastrowid

def parse_instruments(val):
    """Split a comma-separated instrument string into a list."""
    v = clean(val)
    if not v:
        return []
    return [i.strip() for i in v.split(',') if i.strip()]

def make_duplicate_key(camper_name, parent_email):
    """Stable key for detecting duplicate submissions."""
    name  = (camper_name or '').strip().lower()
    email = (parent_email or '').strip().lower()
    return f"{email}|{name}"

# ─────────────────────────────────────────────
# CORE: PROCESS ONE ROW
# ─────────────────────────────────────────────

def process_row(cur, row, cols, camp_id, is_update=False, person_id=None):
    """Insert a new camper or update an existing one."""

    camper_name  = clean(row.get(cols[2], '')) or ''
    parent_email = clean(row.get(cols[1], ''))
    parts        = camper_name.strip().split(' ', 1)
    first        = parts[0]
    last         = parts[1] if len(parts) > 1 else ''

    # ── Build data dictionaries ────────────────────────────

    new_people = {
        'legal_first_name': first,
        'legal_last_name':  last,
        'preferred_name':   clean(row.get(cols[4])),
        'pronouns':         clean(row.get(cols[5])),
        'date_of_birth':    parse_date(row.get(cols[3])),
        'photo_ref':        clean(row.get(cols[16])),
    }

    new_camper = {
        'school_name':                  clean(row.get(cols[7])),
        'grade_level':                  clean(row.get(cols[8])),
        'guardian_name':                clean(row.get(cols[9])),
        'guardian_relationship':        clean(row.get(cols[10])),
        'guardian_phone_primary':       clean(row.get(cols[11])),
        'guardian_phone_alt':           clean(row.get(cols[12])),
        'best_contact_method':          clean(row.get(cols[14])),
        'referral_source':              clean(row.get(cols[15])),
        'personality_notes':            clean(row.get(cols[31])),
        'additional_staff_notes':       clean(row.get(cols[33])),
        'favorite_musicians':           clean(row.get(cols[34])),
        'favorite_song':                clean(row.get(cols[35])),
        'live_music_experience':        clean(row.get(cols[36])),
        'hobbies_interests':            clean(row.get(cols[37])),
        'favorite_ice_cream':           clean(row.get(cols[38])),
        'music_experience_description': clean(row.get(cols[39])),
        'memory_memorabilia_note':      clean(row.get(cols[51])) if len(cols) > 51 else None,
        'tshirt_size':                  clean(row.get(cols[17])),
        'takes_lessons_school':         checkbox(row.get(cols[40])),
        'takes_lessons_outside':        checkbox(row.get(cols[41])),
        'self_taught':                  checkbox(row.get(cols[42])),
        'loves_to_sing':                checkbox(row.get(cols[43])),
        'sings_in_choir':               checkbox(row.get(cols[44])),
        'plays_in_band':                checkbox(row.get(cols[45])),
        'written_original_music':       checkbox(row.get(cols[46])),
        'can_read_music':               checkbox(row.get(cols[47])),
        'attended_open_mic':            checkbox(row.get(cols[48])),
        'attended_sgr_show':            checkbox(row.get(cols[49])),
    }

    new_medical = {
        'medical_conditions':   clean_no(row.get(cols[27])),
        'medications':          clean_no(row.get(cols[28])),
        'allergies':            clean_no(row.get(cols[29])),
        'food_preferences':     clean_no(row.get(cols[30])),
        'brings_own_food':      clean_no(row.get(cols[32])),
    }

    # Instrument they want to bring
    own_instrument = clean(row.get(cols[18]))

    # Instruments excited to try at camp
    instruments_to_try = parse_instruments(row.get(cols[50], ''))

    changes = []

    # ── UPDATE path ────────────────────────────────────────
    if is_update:
        cur.execute("""
            UPDATE people SET
                legal_first_name=?, legal_last_name=?, preferred_name=?,
                pronouns=?, date_of_birth=?, photo_ref=?, updated_at=date('now')
            WHERE person_id=?
        """, (first, last, new_people['preferred_name'],
              new_people['pronouns'], new_people['date_of_birth'],
              new_people['photo_ref'], person_id))

        # Compare camper_details
        cur.execute("SELECT * FROM camper_details WHERE person_id=?", (person_id,))
        old_row = cur.fetchone()
        old_c   = dict(old_row) if old_row else {}

        cur.execute("""
            UPDATE camper_details SET
                school_name=?, grade_level=?, guardian_name=?,
                guardian_relationship=?, guardian_phone_primary=?,
                guardian_phone_alt=?, best_contact_method=?,
                referral_source=?, personality_notes=?,
                additional_staff_notes=?, favorite_musicians=?,
                favorite_song=?, live_music_experience=?,
                hobbies_interests=?, favorite_ice_cream=?,
                music_experience_description=?, memory_memorabilia_note=?,
                tshirt_size=?, takes_lessons_school=?, takes_lessons_outside=?,
                self_taught=?, loves_to_sing=?, sings_in_choir=?,
                plays_in_band=?, written_original_music=?, can_read_music=?,
                attended_open_mic=?, attended_sgr_show=?
            WHERE person_id=?
        """, (*[new_camper[k] for k in [
                'school_name','grade_level','guardian_name',
                'guardian_relationship','guardian_phone_primary','guardian_phone_alt',
                'best_contact_method','referral_source','personality_notes',
                'additional_staff_notes','favorite_musicians','favorite_song',
                'live_music_experience','hobbies_interests','favorite_ice_cream',
                'music_experience_description','memory_memorabilia_note','tshirt_size',
                'takes_lessons_school','takes_lessons_outside','self_taught',
                'loves_to_sing','sings_in_choir','plays_in_band',
                'written_original_music','can_read_music',
                'attended_open_mic','attended_sgr_show'
            ]], person_id))

        for field, (label, safety) in TRACKED_CAMPER_FIELDS.items():
            if vals_differ(old_c.get(field), new_camper.get(field)):
                log_change(cur, person_id, label,
                           old_c.get(field), new_camper.get(field), safety)
                flag = ' ⚠️  SAFETY' if safety else ''
                changes.append(f"{label}{flag}: "
                               f"'{str(old_c.get(field,''))[:30]}' → "
                               f"'{str(new_camper.get(field,''))[:30]}'")

        # Compare medical
        cur.execute("SELECT * FROM medical WHERE person_id=?", (person_id,))
        old_med_row = cur.fetchone()
        old_med     = dict(old_med_row) if old_med_row else {}

        if old_med_row:
            cur.execute("""
                UPDATE medical SET
                    medical_conditions=?, medications=?, allergies=?,
                    food_preferences=?, brings_own_food=?, updated_at=date('now')
                WHERE person_id=?
            """, (new_medical['medical_conditions'], new_medical['medications'],
                  new_medical['allergies'], new_medical['food_preferences'],
                  new_medical['brings_own_food'], person_id))
        else:
            cur.execute("""
                INSERT INTO medical
                    (person_id, medical_conditions, medications, allergies,
                     food_preferences, brings_own_food, updated_at)
                VALUES (?,?,?,?,?,?,date('now'))
            """, (person_id, new_medical['medical_conditions'],
                  new_medical['medications'], new_medical['allergies'],
                  new_medical['food_preferences'], new_medical['brings_own_food']))

        for field, (label, safety) in TRACKED_MEDICAL_FIELDS.items():
            if vals_differ(old_med.get(field), new_medical.get(field)):
                log_change(cur, person_id, label,
                           old_med.get(field), new_medical.get(field), safety)
                flag = ' ⚠️  SAFETY' if safety else ''
                changes.append(f"{label}{flag}: "
                               f"'{str(old_med.get(field,''))[:30]}' → "
                               f"'{str(new_medical.get(field,''))[:30]}'")

    # ── INSERT path ────────────────────────────────────────
    else:
        sgr_id = generate_sgr_id(cur)

        cur.execute("""
            INSERT INTO people (
                sgr_id, legal_first_name, legal_last_name, preferred_name,
                pronouns, date_of_birth, photo_ref,
                is_volunteer, is_camper, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,0,1,date('now'),date('now'))
        """, (sgr_id, first, last, new_people['preferred_name'],
              new_people['pronouns'], new_people['date_of_birth'],
              new_people['photo_ref']))
        person_id = cur.lastrowid

        cur.execute("""
            INSERT INTO camper_details (
                person_id, school_name, grade_level, guardian_name,
                guardian_relationship, guardian_phone_primary, guardian_phone_alt,
                best_contact_method, referral_source, personality_notes,
                additional_staff_notes, favorite_musicians, favorite_song,
                live_music_experience, hobbies_interests, favorite_ice_cream,
                music_experience_description, memory_memorabilia_note, tshirt_size,
                takes_lessons_school, takes_lessons_outside, self_taught,
                loves_to_sing, sings_in_choir, plays_in_band,
                written_original_music, can_read_music,
                attended_open_mic, attended_sgr_show
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (person_id, *[new_camper[k] for k in [
                'school_name','grade_level','guardian_name',
                'guardian_relationship','guardian_phone_primary','guardian_phone_alt',
                'best_contact_method','referral_source','personality_notes',
                'additional_staff_notes','favorite_musicians','favorite_song',
                'live_music_experience','hobbies_interests','favorite_ice_cream',
                'music_experience_description','memory_memorabilia_note','tshirt_size',
                'takes_lessons_school','takes_lessons_outside','self_taught',
                'loves_to_sing','sings_in_choir','plays_in_band',
                'written_original_music','can_read_music',
                'attended_open_mic','attended_sgr_show'
            ]]))

        cur.execute("""
            INSERT INTO medical (
                person_id, medical_conditions, medications, allergies,
                food_preferences, brings_own_food, updated_at
            ) VALUES (?,?,?,?,?,?,date('now'))
        """, (person_id, new_medical['medical_conditions'],
              new_medical['medications'], new_medical['allergies'],
              new_medical['food_preferences'], new_medical['brings_own_food']))

        # Emergency contact 1
        ec1_name = clean(row.get(cols[19]))
        if ec1_name:
            cur.execute("""
                INSERT INTO emergency_contacts
                    (person_id, contact_order, contact_name, relationship,
                     phone_primary, phone_alt)
                VALUES (?,1,?,?,?,?)
            """, (person_id, ec1_name,
                  clean(row.get(cols[20])),
                  clean(row.get(cols[21])),
                  clean(row.get(cols[22]))))

        # Emergency contact 2
        ec2_name = clean(row.get(cols[23]))
        if ec2_name:
            cur.execute("""
                INSERT INTO emergency_contacts
                    (person_id, contact_order, contact_name, relationship,
                     phone_primary, phone_alt)
                VALUES (?,2,?,?,?,?)
            """, (person_id, ec2_name,
                  clean(row.get(cols[24])),
                  clean(row.get(cols[25])),
                  clean(row.get(cols[26]))))

    # ── Instruments to try (re-sync each import) ───────────
    cur.execute("""
        DELETE FROM camper_instrument_interests
        WHERE person_id=? AND camp_id=?
    """, (person_id, camp_id))

    for inst_name in instruments_to_try:
        inst_id = get_or_create_instrument(cur, inst_name)
        cur.execute("""
            INSERT INTO camper_instrument_interests (person_id, camp_id, instrument_id)
            VALUES (?,?,?)
        """, (person_id, camp_id, inst_id))

    # ── Instrument they own / want to bring ───────────────
    if own_instrument and own_instrument.lower() not in ('no', 'no.', 'none'):
        inst_id = get_or_create_instrument(cur, own_instrument)
        cur.execute("""
            INSERT OR IGNORE INTO camper_instruments
                (person_id, camp_id, instrument_id, source, owns_instrument)
            VALUES (?,?,?,'Before Camp',1)
        """, (person_id, camp_id, inst_id))

    # ── Camp attendance ────────────────────────────────────
    cur.execute("""
        INSERT OR IGNORE INTO camp_attendance (person_id, camp_id, role_type)
        VALUES (?,?,'Camper')
    """, (person_id, camp_id))

    # ── Link to volunteer guardian if email matches ────────
    if parent_email:
        cur.execute("""
            SELECT person_id, sgr_id, legal_first_name, legal_last_name
            FROM people
            WHERE LOWER(email) = LOWER(?) AND is_volunteer = 1
        """, (parent_email,))
        vol = cur.fetchone()
        if vol:
            # Store the guardian link in camper_details
            cur.execute("""
                UPDATE camper_details
                SET guardian_volunteer_id = ?
                WHERE person_id = ?
            """, (vol[0], person_id))

    return person_id, changes

# ─────────────────────────────────────────────
# ENSURE guardian_volunteer_id COLUMN EXISTS
# ─────────────────────────────────────────────

def ensure_guardian_column(conn):
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(camper_details)")
    cols = [r[1] for r in cur.fetchall()]
    if 'guardian_volunteer_id' not in cols:
        cur.execute("""
            ALTER TABLE camper_details
            ADD COLUMN guardian_volunteer_id INTEGER
            REFERENCES people(person_id)
        """)
        print("  ✅ Added guardian_volunteer_id to camper_details")
    conn.commit()

# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

def main():
    if not os.path.exists(DB_PATH):
        print(f"❌ Database not found: '{DB_PATH}'")
        print("   Make sure sgr_people.db is in the same folder.")
        return
    if not os.path.exists(CSV_PATH):
        print(f"❌ CSV not found: '{CSV_PATH}'")
        print("   Make sure the camper CSV is in the same folder.")
        return

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    print("\n🔧 Checking schema...")
    ensure_guardian_column(conn)

    cur = conn.cursor()

    # Get camp_id
    cur.execute("SELECT camp_id FROM camps WHERE camp_year=?", (CAMP_YEAR,))
    camp_row = cur.fetchone()
    if not camp_row:
        print(f"❌ No camp record for {CAMP_YEAR}.")
        conn.close()
        return
    camp_id = camp_row['camp_id']

    # ── Read CSV, resolve duplicates to latest timestamp ──
    with open(CSV_PATH, newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        cols = None
        rows_by_key = {}
        for row in reader:
            if cols is None:
                cols = list(row.keys())
            timestamp    = clean(row.get(cols[0], ''))
            parent_email = clean(row.get(cols[1], '')) or ''
            camper_name  = clean(row.get(cols[2], '')) or ''
            # Skip empty rows and non-form rows (e.g. president's lookup table)
            # A real timestamp contains '/' or '-', not just a number
            if not timestamp or not parent_email or not camper_name:
                continue
            if not any(c in timestamp for c in ('/', '-', ':')):
                continue
            key = make_duplicate_key(camper_name, parent_email)
            ts  = row.get(cols[0], '')
            if key not in rows_by_key or ts > rows_by_key[key][0]:
                rows_by_key[key] = (ts, row)

    print(f"\n📋 {len(rows_by_key)} unique campers in CSV\n")

    imported = 0
    updated  = 0
    errors   = []

    for key, (ts, row) in rows_by_key.items():
        camper_name  = clean(row.get(cols[2], '')) or '?'
        parent_email = clean(row.get(cols[1], '')) or ''

        try:
            # Match on first name + parent email to handle middle name variations/duplicate applications
            # e.g. "Mary Test Camper" and "Mary Camper" are the same person
            parts = camper_name.strip().split(' ', 1)
            first = parts[0]
            last  = parts[1] if len(parts) > 1 else ''

            # Strategy 1: exact full name match
            cur.execute("""
                SELECT p.person_id, p.sgr_id
                FROM people p
                JOIN camper_details cd ON p.person_id = cd.person_id
                WHERE LOWER(p.legal_first_name) = LOWER(?)
                  AND LOWER(p.legal_last_name)  = LOWER(?)
                  AND p.is_camper = 1
            """, (first, last))
            existing = cur.fetchone()

            # Strategy 2: if no exact match, try first name + parent email
            # catches middle-name variations (Mary Test Camper vs Mary Camper)
            if not existing and parent_email:
                cur.execute("""
                    SELECT p.person_id, p.sgr_id
                    FROM people p
                    JOIN camper_details cd ON p.person_id = cd.person_id
                    WHERE LOWER(p.legal_first_name) = LOWER(?)
                      AND LOWER(p.email) = LOWER(?)
                      AND p.is_camper = 1
                """, (first, parent_email))
                existing = cur.fetchone()
                if existing:
                    print(f"  🔗 Matched {camper_name} to existing record via first name + parent email")

            if existing:
                person_id, changes = process_row(
                    cur, row, cols, camp_id,
                    is_update=True, person_id=existing['person_id']
                )
                sgr_id = existing['sgr_id']
                if changes:
                    print(f"  🔄 Updated: {camper_name} ({sgr_id})")
                    for c in changes:
                        print(f"       {c}")
                else:
                    print(f"  ✅ No changes: {camper_name} ({sgr_id})")
                updated += 1

            else:
                person_id, _ = process_row(
                    cur, row, cols, camp_id,
                    is_update=False
                )
                # Store parent email on the people record
                if parent_email:
                    cur.execute("""
                        UPDATE people SET email=? WHERE person_id=?
                    """, (parent_email, person_id))
                cur.execute("SELECT sgr_id FROM people WHERE person_id=?", (person_id,))
                sgr_id = cur.fetchone()['sgr_id']
                print(f"  ✅ Imported: {camper_name} ({sgr_id})")
                imported += 1

        except Exception as e:
            errors.append((camper_name, str(e)))
            print(f"  ❌ ERROR on {camper_name}: {e}")
            import traceback; traceback.print_exc()

    conn.commit()

    # ── Summary ────────────────────────────────────────────
    print(f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Camper import complete!
  ✅ New imports:  {imported}
  🔄 Updated:      {updated}
  ❌ Errors:       {len(errors)}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━""")

    if errors:
        print("\nErrors:")
        for name, msg in errors:
            print(f"  {name}: {msg}")

    # ── Volunteer-guardian links found ─────────────────────
    cur.execute("""
        SELECT p.legal_first_name || ' ' || p.legal_last_name AS camper,
               p.sgr_id AS camper_sgr,
               v.legal_first_name || ' ' || v.legal_last_name AS guardian_volunteer,
               v.sgr_id AS vol_sgr
        FROM camper_details cd
        JOIN people p ON cd.person_id = p.person_id
        JOIN people v ON cd.guardian_volunteer_id = v.person_id
    """)
    links = cur.fetchall()
    if links:
        print("\n🔗 Volunteer-guardian links detected:")
        for r in links:
            print(f"   {r[0]} ({r[1]}) → guardian: {r[2]} ({r[3]})")

    conn.close()
    print("\nDone! Open DB Browser and refresh to see your data.\n")


if __name__ == '__main__':
    main()

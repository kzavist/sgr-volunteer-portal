"""
SCRANTON GIRLS ROCK — Database Migration + Updated Import Script
================================================================
This script does two things:
1. MIGRATES your existing DB — adds SGR IDs, change history table,
   and updates the volunteer_roles table with completion tracking
2. IMPORTS new CSV data — updates existing records, logs changes,
   handles duplicates intelligently

HOW TO USE:
1. Put this script in your DB folder (same place as sgr_people.db)
2. Put your CSV in the same folder
3. Open Terminal, navigate to the folder
4. Run: python3 sgr_update.py

Safe to run multiple times — duplicates are skipped, changes are logged.
"""

import sqlite3
import csv
import os
from datetime import date, datetime

# ─────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────

DB_PATH   = "sgr_people.db"
CSV_PATH  = "Volunteer_Responses_2026.csv"
CAMP_YEAR = 2026

# Fields we track change history for
TRACKED_FIELDS = {
    'phone_primary':      'Phone Number',
    'photo_ref':          'Photo / Headshot',
}
TRACKED_VOLUNTEER_FIELDS = {
    'availability_tier':  'Availability',
    'interference_notes': 'Interference Notes',
    'other_skills':       'Other Skills',
    'other_notes':        'Other Notes (incl. medical)',
    'tshirt_size':        'T-Shirt Size',
    'website_feature_ok': 'Website Feature OK',
}

# Fields whose changes are safety-critical (get flagged separately)
SAFETY_CRITICAL_FIELDS = {'other_notes', 'interference_notes'}

# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────

def clean(val):
    if val is None:
        return None
    s = str(val).strip()
    return None if s.lower() in ('nan', '', 'n/a', 'none') else s

def parse_date(val):
    v = clean(val)
    if not v:
        return None
    for fmt in ('%m/%d/%Y', '%Y-%m-%d', '%m-%d-%Y'):
        try:
            return datetime.strptime(v.split(' ')[0], fmt).strftime('%Y-%m-%d')
        except ValueError:
            continue
    return v

def yes_no(val):
    v = clean(val)
    if not v:
        return 0
    return 1 if v.lower().startswith('yes') else 0

def map_availability(val):
    v = clean(val)
    if not v:
        return None
    if 'Full Time Plus' in v: return 'Full Time Plus'
    if 'Full Time' in v:      return 'Full Time'
    if 'Part Time' in v:      return 'Part Time'
    if 'Limited' in v:        return 'Limited Time'
    return v

def map_patch_status(val):
    v = clean(val)
    if not v:
        return 0, 'Pending'
    if 'sent' in v.lower() or 'yes' in v.lower():
        return 1, 'Pending'
    return 1, 'Pending'

def map_mixer(val):
    v = clean(val)
    if not v:
        return 0
    if "can't make it" in v.lower():
        return 0
    return 1

def split_roles(val):
    v = clean(val)
    if not v:
        return []
    role_map = {
        'Riff Leader':        'Riff Leader (Instrument Instructor)',
        'Band Coach':         'Band Coach',
        'Camper Crew':        'Camper Crew',
        'Nurse':              'Nurse',
        'Nures':              'Nurse',  # typo in 2026 form
        'Fuel Crew':          'Fuel Crew',
        'Lens Rockers':       'Lens Rockers (Camp Media)',
        'Soul Squad Support': 'Soul Squad Support',
        'Gear Guardian':      'Gear Guardian',
        'Workshop':           'Workshop Leader',
        'Art Squad':          'Art Squad',
        'Sound & Tech':       'Sound & Tech Warriors',
        'Social Media':       'Social Media Maven',
        'Marketing':          'Marketing Crew',
        'Sponsor':            'Sponsor Wranglers',
        'Street Team':        'Street Team',
        'Load-In':            'Load-In Crew',
        'Space Transform':    'Space Transformers',
        'Strike':             'Strike Crew',
    }
    matched = []
    for keyword, db_role in role_map.items():
        if keyword.lower() in v.lower():
            matched.append(db_role)
    return matched

def split_certs(val):
    v = clean(val)
    if not v or "none of the above" in v.lower():
        return []
    return [c.strip() for c in v.split(',') if c.strip() and "none" not in c.lower()]

def split_age_groups(val):
    v = clean(val)
    if not v:
        return []
    return [a.strip() for a in v.split(',') if a.strip()]

def generate_sgr_id(cur):
    """Generate next SGR ID in SGR-0001 format."""
    cur.execute("SELECT MAX(CAST(SUBSTR(sgr_id, 5) AS INTEGER)) FROM people WHERE sgr_id IS NOT NULL")
    row = cur.fetchone()
    next_num = (row[0] or 0) + 1
    return f"SGR-{next_num:04d}"

def log_change(cur, person_id, field_name, old_val, new_val, is_safety_critical=0):
    """Log a field change to people_change_history."""
    cur.execute("""
        INSERT INTO people_change_history
            (person_id, changed_at, changed_field, old_value, new_value, is_safety_critical)
        VALUES (?, datetime('now'), ?, ?, ?, ?)
    """, (person_id, field_name, str(old_val) if old_val else None,
          str(new_val) if new_val else None, is_safety_critical))

def vals_differ(a, b):
    """Compare two values, treating None/''/whitespace as equal."""
    def norm(v):
        if v is None: return ''
        return str(v).strip().lower()
    return norm(a) != norm(b)

# ─────────────────────────────────────────────
# STEP 1 — MIGRATE EXISTING DB
# ─────────────────────────────────────────────

def migrate(conn):
    cur = conn.cursor()
    print("\n🔧 Running migrations...")

    # Add sgr_id to people if not exists
    cur.execute("PRAGMA table_info(people)")
    existing_cols = [r[1] for r in cur.fetchall()]

    if 'sgr_id' not in existing_cols:
        cur.execute("ALTER TABLE people ADD COLUMN sgr_id TEXT")
        print("  ✅ Added sgr_id column to people")
    else:
        print("  ⏭️  sgr_id already exists")

    # Assign SGR IDs to anyone missing one
    cur.execute("SELECT person_id FROM people WHERE sgr_id IS NULL ORDER BY person_id")
    unassigned = cur.fetchall()
    for (pid,) in unassigned:
        sgr_id = generate_sgr_id(cur)
        cur.execute("UPDATE people SET sgr_id = ? WHERE person_id = ?", (sgr_id, pid))
    if unassigned:
        print(f"  ✅ Assigned SGR IDs to {len(unassigned)} existing people")
    else:
        print("  ⏭️  All people already have SGR IDs")

    # Create people_change_history if not exists
    cur.execute("""
        CREATE TABLE IF NOT EXISTS people_change_history (
            history_id          INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id           INTEGER NOT NULL REFERENCES people(person_id),
            changed_at          TEXT DEFAULT (datetime('now')),
            changed_field       TEXT NOT NULL,
            old_value           TEXT,
            new_value           TEXT,
            is_safety_critical  INTEGER DEFAULT 0,
            notes               TEXT
        )
    """)
    print("  ✅ people_change_history table ready")

    # Add completion tracking columns to volunteer_roles
    cur.execute("PRAGMA table_info(volunteer_roles)")
    role_cols = [r[1] for r in cur.fetchall()]

    new_role_cols = {
        'completed_role':      'TEXT',
        'completion_status':   "TEXT CHECK(completion_status IN ('Signed Up','Completed','No Show','Switched','Partial')) DEFAULT 'Signed Up'",
        'completion_notes':    'TEXT',
    }
    for col, col_def in new_role_cols.items():
        if col not in role_cols:
            cur.execute(f"ALTER TABLE volunteer_roles ADD COLUMN {col} {col_def}")
            print(f"  ✅ Added {col} to volunteer_roles")
        else:
            print(f"  ⏭️  volunteer_roles.{col} already exists")

    # Set existing roles to 'Signed Up' if completion_status is null
    cur.execute("""
        UPDATE volunteer_roles
        SET completion_status = 'Signed Up'
        WHERE completion_status IS NULL
    """)

    conn.commit()
    print("  ✅ Migration complete\n")

# ─────────────────────────────────────────────
# STEP 2 — PROCESS ONE CSV ROW
# ─────────────────────────────────────────────

def process_row(cur, row, cols, camp_id, is_update=False, person_id=None):
    """Insert or update a single volunteer record."""

    legal_name = clean(row.get('Legal First and Last Name', ''))
    email      = clean(row.get('Email', ''))
    parts      = legal_name.strip().split(' ', 1)
    first      = parts[0]
    last       = parts[1] if len(parts) > 1 else ''

    patch_consent, patch_status = map_patch_status(row.get(cols[27], ''))

    new_people = {
        'legal_first_name': first,
        'legal_last_name':  last,
        'preferred_name':   clean(row.get('Preferred Name')),
        'phone_primary':    clean(row.get('Primary Phone Number')),
        'pronouns':         clean(row.get(cols[6])),
        'race_ethnicity':   clean(row.get(cols[7])),
        'date_of_birth':    parse_date(row.get('Date of Birth')),
        'photo_ref':        clean(row.get(cols[5])),
    }
    new_vol = {
        'availability_tier':  map_availability(row.get(cols[13])),
        'is_18_or_older':     yes_no(row.get(cols[9])),
        'patch_consent_given':patch_consent,
        'interference_notes': clean(row.get(cols[14])),
        'other_skills':       clean(row.get(cols[21])),
        'workshop_description': clean(row.get(cols[18])),
        'tshirt_size':        clean(row.get(cols[23])),
        'website_feature_ok': yes_no(row.get(cols[24])),
        'other_notes':        clean(row.get(cols[25])),
        'volunteered_before': yes_no(row.get(cols[12])),
    }

    changes = []

    if is_update:
        # ── Compare and update people fields ──────────────
        cur.execute("SELECT * FROM people WHERE person_id = ?", (person_id,))
        old_people = dict(cur.fetchone())

        # Always overwrite name (name changes honored silently)
        cur.execute("""
            UPDATE people SET
                legal_first_name = ?, legal_last_name = ?, preferred_name = ?,
                phone_primary = ?, pronouns = ?, race_ethnicity = ?,
                date_of_birth = ?, photo_ref = ?, updated_at = date('now')
            WHERE person_id = ?
        """, (first, last, new_people['preferred_name'],
              new_people['phone_primary'], new_people['pronouns'],
              new_people['race_ethnicity'], new_people['date_of_birth'],
              new_people['photo_ref'], person_id))

        # Log tracked people field changes
        for field, label in TRACKED_FIELDS.items():
            old_v = old_people.get(field)
            new_v = new_people.get(field)
            if vals_differ(old_v, new_v):
                safety = 0
                log_change(cur, person_id, label, old_v, new_v, safety)
                changes.append(f"{label}: '{old_v}' → '{new_v}'")

        # ── Compare and update volunteer_details ──────────
        cur.execute("SELECT * FROM volunteer_details WHERE person_id = ?", (person_id,))
        old_vol_row = cur.fetchone()
        old_vol = dict(old_vol_row) if old_vol_row else {}

        cur.execute("""
            UPDATE volunteer_details SET
                availability_tier = ?, is_18_or_older = ?,
                patch_consent_given = ?, interference_notes = ?,
                other_skills = ?, workshop_description = ?,
                tshirt_size = ?, website_feature_ok = ?,
                other_notes = ?, volunteered_before = ?
            WHERE person_id = ?
        """, (new_vol['availability_tier'], new_vol['is_18_or_older'],
              new_vol['patch_consent_given'], new_vol['interference_notes'],
              new_vol['other_skills'], new_vol['workshop_description'],
              new_vol['tshirt_size'], new_vol['website_feature_ok'],
              new_vol['other_notes'], new_vol['volunteered_before'],
              person_id))

        # Log tracked volunteer field changes
        for field, label in TRACKED_VOLUNTEER_FIELDS.items():
            old_v = old_vol.get(field)
            new_v = new_vol.get(field)
            if vals_differ(old_v, new_v):
                safety = 1 if field in SAFETY_CRITICAL_FIELDS else 0
                log_change(cur, person_id, label, old_v, new_v, safety)
                flag = ' ⚠️  SAFETY' if safety else ''
                changes.append(f"{label}{flag}: '{str(old_v)[:40]}' → '{str(new_v)[:40]}'")

    else:
        # ── Fresh insert ───────────────────────────────────
        sgr_id = generate_sgr_id(cur)
        cur.execute("""
            INSERT INTO people (
                sgr_id, legal_first_name, legal_last_name, preferred_name,
                email, phone_primary, pronouns, race_ethnicity,
                date_of_birth, photo_ref, is_volunteer, is_camper,
                created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,1,0,date('now'),date('now'))
        """, (sgr_id, first, last, new_people['preferred_name'], email,
              new_people['phone_primary'], new_people['pronouns'],
              new_people['race_ethnicity'], new_people['date_of_birth'],
              new_people['photo_ref']))
        person_id = cur.lastrowid

        cur.execute("""
            INSERT INTO volunteer_details (
                person_id, availability_tier, is_18_or_older,
                patch_consent_given, patch_consent_date,
                interference_notes, other_skills, workshop_description,
                tshirt_size, website_feature_ok, other_notes, volunteered_before
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (person_id, new_vol['availability_tier'], new_vol['is_18_or_older'],
              patch_consent, date.today().isoformat() if patch_consent else None,
              new_vol['interference_notes'], new_vol['other_skills'],
              new_vol['workshop_description'], new_vol['tshirt_size'],
              new_vol['website_feature_ok'], new_vol['other_notes'],
              new_vol['volunteered_before']))

        # Emergency contact
        ec_name  = clean(row.get('Emergency Contact Name'))
        ec_phone = clean(row.get('Emergency Contact Phone Number'))
        if ec_name:
            cur.execute("""
                INSERT INTO emergency_contacts
                    (person_id, contact_order, contact_name, phone_primary)
                VALUES (?,1,?,?)
            """, (person_id, ec_name, ec_phone))

        # Background check
        cur.execute("""
            INSERT INTO background_checks (person_id, check_type, status, submitted_date)
            VALUES (?,?,?,?)
        """, (person_id, 'PATCH', patch_status,
              date.today().isoformat() if patch_consent else None))

    # ── Roles (always re-sync for this camp year) ──────
    cur.execute("""
        DELETE FROM volunteer_roles
        WHERE person_id = ? AND camp_id = (SELECT camp_id FROM camps WHERE camp_year = ?)
          AND completion_status = 'Signed Up'
    """, (person_id, CAMP_YEAR))

    for role_name in split_roles(row.get(cols[15], '')):
        cur.execute("SELECT role_id FROM roles WHERE role_name = ?", (role_name,))
        role_row = cur.fetchone()
        if role_row:
            notes = None
            if 'Riff Leader' in role_name:
                notes = clean(row.get(cols[16]))
            elif 'Workshop' in role_name:
                notes = clean(row.get(cols[18]))
            cur.execute("""
                INSERT INTO volunteer_roles
                    (person_id, role_id, camp_id, notes, completion_status)
                VALUES (?,?,?,?,'Signed Up')
            """, (person_id, role_row[0], camp_id, notes))

    # ── Certifications ─────────────────────────────────
    for cert_name in split_certs(row.get(cols[22], '')):
        cur.execute("SELECT certification_id FROM certifications WHERE name = ?", (cert_name,))
        cert_row = cur.fetchone()
        if cert_row:
            cur.execute("""
                INSERT OR IGNORE INTO volunteer_certifications (person_id, certification_id)
                VALUES (?,?)
            """, (person_id, cert_row[0]))

    # ── Age preferences ────────────────────────────────
    if not is_update:
        for age_group in split_age_groups(row.get(cols[17], '')):
            cur.execute("""
                INSERT INTO volunteer_age_preferences (person_id, age_group)
                VALUES (?,?)
            """, (person_id, age_group))

    # ── Training ───────────────────────────────────────
    training_val = clean(row.get(cols[19], ''))
    if training_val and 'agree' in training_val.lower():
        cur.execute("""
            SELECT training_id FROM trainings
            WHERE training_name IN ('Soul Squad Training #1','Soul Squad Training #2')
            AND camp_id = (SELECT camp_id FROM camps WHERE camp_year = ?)
        """, (CAMP_YEAR,))
        for (tid,) in cur.fetchall():
            cur.execute("""
                INSERT OR IGNORE INTO training_attendance (person_id, training_id, attended)
                VALUES (?,?,0)
            """, (person_id, tid))

    # ── Mixer ──────────────────────────────────────────
    cur.execute("""
        INSERT OR REPLACE INTO mixer_attendance (person_id, camp_id, attended)
        VALUES (?,?,?)
    """, (person_id, camp_id,
          map_mixer(row.get(cols[20], ''))))

    # ── Camp attendance ────────────────────────────────
    cur.execute("""
        INSERT OR IGNORE INTO camp_attendance (person_id, camp_id, role_type)
        VALUES (?,?,'Volunteer')
    """, (person_id, camp_id))

    return person_id, changes

# ─────────────────────────────────────────────
# STEP 3 — MAIN IMPORT LOOP
# ─────────────────────────────────────────────

def main():
    if not os.path.exists(DB_PATH):
        print(f"❌ Database not found: '{DB_PATH}'")
        return
    if not os.path.exists(CSV_PATH):
        print(f"❌ CSV not found: '{CSV_PATH}'")
        return

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    # Step 1: migrate
    migrate(conn)

    cur = conn.cursor()

    # Get camp_id
    cur.execute("SELECT camp_id FROM camps WHERE camp_year = ?", (CAMP_YEAR,))
    camp_row = cur.fetchone()
    if not camp_row:
        print(f"❌ No camp record for {CAMP_YEAR}. Run the schema SQL first.")
        conn.close()
        return
    camp_id = camp_row['camp_id']

    # Read CSV — keep only most recent row per email
    with open(CSV_PATH, newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        cols = None
        rows_by_email = {}
        for row in reader:
            if cols is None:
                cols = list(row.keys())
            email = clean(row.get('Email', ''))
            if not email:
                continue
            # Keep the row with the latest timestamp
            ts = row.get(cols[0], '')
            if email not in rows_by_email:
                rows_by_email[email] = (ts, row)
            else:
                existing_ts = rows_by_email[email][0]
                if ts > existing_ts:
                    rows_by_email[email] = (ts, row)

    print(f"📋 {len(rows_by_email)} unique volunteers in CSV (duplicates resolved to latest)\n")

    imported = 0
    updated  = 0
    errors   = []

    for email, (ts, row) in rows_by_email.items():
        legal_name = clean(row.get('Legal First and Last Name', '')) or email
        try:
            cur.execute("SELECT person_id FROM people WHERE email = ?", (email,))
            existing = cur.fetchone()

            if existing:
                person_id, changes = process_row(
                    cur, row, cols, camp_id,
                    is_update=True, person_id=existing['person_id']
                )
                if changes:
                    print(f"  🔄 Updated: {legal_name}")
                    for c in changes:
                        print(f"       {c}")
                else:
                    print(f"  ✅ No changes: {legal_name}")
                updated += 1
            else:
                person_id, _ = process_row(
                    cur, row, cols, camp_id,
                    is_update=False
                )
                # Assign email (not in process_row for update path)
                cur.execute("UPDATE people SET email = ? WHERE person_id = ?",
                            (email, person_id))
                cur.execute("SELECT sgr_id FROM people WHERE person_id = ?", (person_id,))
                sgr = cur.fetchone()['sgr_id']
                print(f"  ✅ Imported: {legal_name} ({sgr})")
                imported += 1

        except Exception as e:
            errors.append((legal_name, str(e)))
            print(f"  ❌ ERROR on {legal_name}: {e}")
            import traceback; traceback.print_exc()

    conn.commit()
    conn.close()

    print(f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Done!
  ✅ New imports:  {imported}
  🔄 Updated:      {updated}
  ❌ Errors:       {len(errors)}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━""")

    if errors:
        print("\nErrors:")
        for name, msg in errors:
            print(f"  {name}: {msg}")

    print("\nOpen DB Browser and refresh to see your data.\n")


if __name__ == '__main__':
    main()

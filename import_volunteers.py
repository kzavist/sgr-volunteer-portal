"""
SCRANTON GIRLS ROCK — Volunteer CSV Import Script
==================================================
This script reads the Google Forms CSV export and loads it into your
SQLite database (sgr_people.db).

HOW TO USE:
1. Put this script and your CSV in the same folder as sgr_volunteers.db
2. Open Terminal
3. Navigate to that folder:  cd ~/database   (or wherever you saved it)
4. Run:  python3 import_volunteers.py

You can run this script multiple times safely — it checks for duplicates
by email address so no one gets loaded twice.

REQUIREMENTS:
- Python 3 (already installed)
- No extra packages needed (uses only built-in libraries)
"""

import sqlite3
import csv
import os
import re
from datetime import datetime, date

# ─────────────────────────────────────────────
# CONFIGURATION — update these paths if needed
# ─────────────────────────────────────────────

DB_PATH  = "sgr_people.db"
CSV_PATH = "Volunteer_Responses_2026.csv"
CAMP_YEAR = 2026

# ─────────────────────────────────────────────
# HELPER FUNCTIONS
# ─────────────────────────────────────────────

def clean(val):
    """Strip whitespace, return None if empty or 'nan'."""
    if val is None:
        return None
    s = str(val).strip()
    return None if s.lower() in ('nan', '', 'n/a', 'none') else s

def parse_date(val):
    """Convert various date formats to YYYY-MM-DD."""
    v = clean(val)
    if not v:
        return None
    for fmt in ('%m/%d/%Y', '%m/%d/%Y %H:%M:%S', '%Y-%m-%d', '%m-%d-%Y'):
        try:
            return datetime.strptime(v.split(' ')[0], fmt.split(' ')[0]).strftime('%Y-%m-%d')
        except ValueError:
            continue
    return v  # return as-is if we can't parse it

def yes_no(val):
    """Convert yes/no text to 1/0."""
    v = clean(val)
    if not v:
        return 0
    return 1 if v.lower().startswith('yes') else 0

def map_availability(val):
    """Map the long availability string to the short DB value."""
    v = clean(val)
    if not v:
        return None
    if 'Full Time Plus' in v:
        return 'Full Time Plus'
    if 'Full Time' in v:
        return 'Full Time'
    if 'Part Time' in v:
        return 'Part Time'
    if 'Limited' in v:
        return 'Limited Time'
    return v

def map_patch_status(val):
    """Map PATCH consent column to consent flag and status."""
    v = clean(val)
    if not v:
        return 0, 'Pending'
    if 'sent' in v.lower() or 'yes' in v.lower():
        return 1, 'Pending'   # consent given, but check not yet verified
    return 1, 'Pending'       # "No, please help" = still needs to complete it

def map_mixer(val):
    """Map mixer response to 1/0 likely attending."""
    v = clean(val)
    if not v:
        return 0
    if "can't make it" in v.lower():
        return 0
    return 1  # yes + "may swing by" both count as planning to attend

def split_roles(val):
    """
    Parse the comma-separated roles field and map to DB role names.
    The form uses long descriptive names; we map to the short DB names.
    """
    v = clean(val)
    if not v:
        return []
    
    role_map = {
        'Riff Leader':          'Riff Leader (Instrument Instructor)',
        'Band Coach':           'Band Coach',
        'Camper Crew':          'Camper Crew',
        'Nurse':                'Nurse',
        'Fuel Crew':            'Fuel Crew',
        'Lens Rockers':         'Lens Rockers (Camp Media)',
        'Soul Squad Support':   'Soul Squad Support',
        'Gear Guardian':        'Gear Guardian',
        'Workshop':             'Workshop Leader',
        'Art Squad':            'Art Squad',
        'Sound & Tech':         'Sound & Tech Warriors',
        'Social Media':         'Social Media Maven',
        'Marketing':            'Marketing Crew',
        'Sponsor':              'Sponsor Wranglers',
        'Street Team':          'Street Team',
        'Load-In':              'Load-In Crew',
        'Space Transform':      'Space Transformers',
        'Strike':               'Strike Crew',
    }
    
    matched = []
    for keyword, db_role in role_map.items():
        if keyword.lower() in v.lower():
            matched.append(db_role)
    return matched

def split_certs(val):
    """Parse certifications field into a list."""
    v = clean(val)
    if not v or "none of the above" in v.lower():
        return []
    return [c.strip() for c in v.split(',') if c.strip() and "none" not in c.lower()]

def split_age_groups(val):
    """Parse age group preferences into a list."""
    v = clean(val)
    if not v:
        return []
    return [a.strip() for a in v.split(',') if a.strip()]

# ─────────────────────────────────────────────
# MAIN IMPORT
# ─────────────────────────────────────────────

def main():
    # Check files exist
    if not os.path.exists(DB_PATH):
        print(f"❌ ERROR: Database not found at '{DB_PATH}'")
        print("   Make sure sgr_volunteers.db is in the same folder as this script.")
        return

    if not os.path.exists(CSV_PATH):
        print(f"❌ ERROR: CSV not found at '{CSV_PATH}'")
        print("   Make sure the CSV file is in the same folder as this script.")
        return

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Get camp_id for 2026
    cur.execute("SELECT camp_id FROM camps WHERE camp_year = ?", (CAMP_YEAR,))
    camp_row = cur.fetchone()
    if not camp_row:
        print(f"❌ ERROR: No camp record found for year {CAMP_YEAR}.")
        print("   Make sure you ran the schema SQL first.")
        conn.close()
        return
    camp_id = camp_row['camp_id']

    # Read CSV
    with open(CSV_PATH, newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    print(f"\n📋 Found {len(rows)} volunteer records to import...\n")

    imported = 0
    skipped  = 0
    errors   = []

    for i, row in enumerate(rows):
        try:
            # ── Column shortcuts ──────────────────────────────
            cols = list(row.keys())

            legal_name   = clean(row.get('Legal First and Last Name', ''))
            email        = clean(row.get('Email', ''))

            if not legal_name or not email:
                print(f"  ⚠️  Row {i+2}: Missing name or email — skipping")
                skipped += 1
                continue

            # Split legal name into first/last
            parts = legal_name.strip().split(' ', 1)
            first = parts[0]
            last  = parts[1] if len(parts) > 1 else ''

            # Check for duplicate by email
            cur.execute("SELECT person_id FROM people WHERE email = ?", (email,))
            existing = cur.fetchone()
            if existing:
                print(f"  ⏭️  {legal_name} ({email}) — already in DB, skipping")
                skipped += 1
                continue

            # ── 1. INSERT INTO people ─────────────────────────
            cur.execute("""
                INSERT INTO people (
                    legal_first_name, legal_last_name, preferred_name,
                    email, phone_primary,
                    pronouns, race_ethnicity, date_of_birth,
                    photo_ref,
                    is_volunteer, is_camper,
                    created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,1,0,date('now'),date('now'))
            """, (
                first,
                last,
                clean(row.get('Preferred Name')),
                email,
                clean(row.get('Primary Phone Number')),
                clean(row.get(cols[6])),   # pronouns (long column name)
                clean(row.get(cols[7])),   # race/ethnicity
                parse_date(row.get('Date of Birth')),
                clean(row.get(cols[5])),   # photo ref / headshot
            ))
            person_id = cur.lastrowid

            # ── 2. INSERT INTO volunteer_details ──────────────
            patch_consent, patch_status = map_patch_status(row.get(cols[27], ''))
            cur.execute("""
                INSERT INTO volunteer_details (
                    person_id,
                    availability_tier,
                    is_18_or_older,
                    patch_consent_given,
                    patch_consent_date,
                    interference_notes,
                    other_skills,
                    workshop_description,
                    tshirt_size,
                    website_feature_ok,
                    other_notes,
                    volunteered_before
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                person_id,
                map_availability(row.get('How much of a time commitment do you anticipate being able to provide?')),
                yes_no(row.get('Will you be 18 or older by the first day of the session you wish to volunteer for? If you will not be 18 by the first day of camp, you are not eligible to volunteer.')),
                patch_consent,
                date.today().isoformat() if patch_consent else None,
                clean(row.get('Is there anything that you feel could interfere with your participation at camp?')),
                clean(row.get(cols[21])),  # other skills
                clean(row.get('If you would like to be a workshop presenter, please describe the 60-minute workshop you would like to produce (1000 words or less).')),
                clean(row.get('Unisex T-Shirt Size. Rad CREW shirts will be available at-cost for all volunteers. ($10 max)')),
                yes_no(row.get('Would you like to be featured on our website under our Soul Squad?')),
                clean(row.get('What else would you like us to know about you?')),
                yes_no(row.get('Have you volunteered at Scranton Girls Rock summer camp in the past?')),
            ))

            # ── 3. Emergency contact ───────────────────────────
            ec_name  = clean(row.get('Emergency Contact Name'))
            ec_phone = clean(row.get('Emergency Contact Phone Number'))
            if ec_name:
                cur.execute("""
                    INSERT INTO emergency_contacts (person_id, contact_order, contact_name, phone_primary)
                    VALUES (?,1,?,?)
                """, (person_id, ec_name, ec_phone))

            # ── 4. Background check (PATCH consent recorded) ──
            cur.execute("""
                INSERT INTO background_checks (person_id, check_type, status, submitted_date)
                VALUES (?,?,?,?)
            """, (
                person_id,
                'PATCH',
                patch_status,
                date.today().isoformat() if patch_consent else None,
            ))

            # ── 5. Roles ───────────────────────────────────────
            roles_raw = row.get(cols[15], '')
            for role_name in split_roles(roles_raw):
                cur.execute("SELECT role_id FROM roles WHERE role_name = ?", (role_name,))
                role_row = cur.fetchone()
                if role_row:
                    # Check for instrument instructor notes
                    notes = None
                    if 'Riff Leader' in role_name:
                        notes = clean(row.get(cols[16]))  # teaching level
                    elif 'Workshop' in role_name:
                        notes = clean(row.get(cols[18]))  # workshop description
                    cur.execute("""
                        INSERT OR IGNORE INTO volunteer_roles (person_id, role_id, camp_id, notes)
                        VALUES (?,?,?,?)
                    """, (person_id, role_row['role_id'], camp_id, notes))

            # ── 6. Certifications ──────────────────────────────
            for cert_name in split_certs(row.get(cols[22], '')):
                cur.execute("SELECT certification_id FROM certifications WHERE name = ?", (cert_name,))
                cert_row = cur.fetchone()
                if cert_row:
                    cur.execute("""
                        INSERT OR IGNORE INTO volunteer_certifications (person_id, certification_id)
                        VALUES (?,?)
                    """, (person_id, cert_row['certification_id']))

            # ── 7. Age group preferences ───────────────────────
            for age_group in split_age_groups(row.get(cols[17], '')):
                cur.execute("""
                    INSERT INTO volunteer_age_preferences (person_id, age_group)
                    VALUES (?,?)
                """, (person_id, age_group))

            # ── 8. Training preference ─────────────────────────
            training_val = clean(row.get(cols[19], ''))
            if training_val and 'agree' in training_val.lower():
                # They agreed to attend both trainings — mark them as registered
                # for the first session of each (they can update which session later)
                cur.execute("""
                    SELECT training_id FROM trainings 
                    WHERE training_name IN ('Soul Squad Training #1', 'Soul Squad Training #2')
                    AND camp_id = ?
                """, (camp_id,))
                for t in cur.fetchall():
                    cur.execute("""
                        INSERT OR IGNORE INTO training_attendance (person_id, training_id, attended)
                        VALUES (?,?,0)
                    """, (person_id, t['training_id']))

            # ── 9. Mixer RSVP ──────────────────────────────────
            mixer_val = row.get(cols[20], '')
            cur.execute("""
                INSERT INTO mixer_attendance (person_id, camp_id, attended)
                VALUES (?,?,?)
            """, (person_id, camp_id, map_mixer(mixer_val)))

            # ── 10. Camp attendance record ─────────────────────
            cur.execute("""
                INSERT OR IGNORE INTO camp_attendance (person_id, camp_id, role_type)
                VALUES (?,?,'Volunteer')
            """, (person_id, camp_id))

            print(f"  ✅ Imported: {first} {last}")
            imported += 1

        except Exception as e:
            errors.append((i+2, legal_name if 'legal_name' in locals() else '?', str(e)))
            print(f"  ❌ Row {i+2} ERROR: {e}")

    conn.commit()
    conn.close()

    # ── Summary ────────────────────────────────────────────────
    print(f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Import complete!
  ✅ Imported:  {imported}
  ⏭️  Skipped:   {skipped}  (already in DB)
  ❌ Errors:    {len(errors)}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━""")

    if errors:
        print("\nError details:")
        for row_num, name, msg in errors:
            print(f"  Row {row_num} ({name}): {msg}")

    print("\nDone! Open DB Browser and refresh to see your data.\n")


if __name__ == '__main__':
    main()

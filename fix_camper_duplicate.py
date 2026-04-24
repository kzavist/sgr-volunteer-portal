"""
SCRANTON GIRLS ROCK — Fix Duplicate Camper Records
======================================================
Finds and merges any duplicate Camper records regardless
of which SGR IDs they have. Keeps the earliest record (SGR-00XX)
and merges the most recent form data into it.

HOW TO USE:
1. Close DB Browser if open
2. Run: python3 fix_camper_duplicate.py
"""

import sqlite3
import os

DB_PATH = "sgr_people.db"

def main():
    if not os.path.exists(DB_PATH):
        print(f"❌ Database not found: '{DB_PATH}'")
        return

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur  = conn.cursor()

    # Find all camper records with first name Camper + Parent's email
    cur.execute("""
        SELECT p.person_id, p.sgr_id, p.legal_first_name, p.legal_last_name,
               p.date_of_birth, p.created_at
        FROM people p
        WHERE LOWER(p.legal_first_name) = 'camper'
          AND LOWER(p.email) = 'fake@email.com'
          AND p.is_camper = 1
        ORDER BY p.person_id ASC
    """)
    records = cur.fetchall()

    if not records:
        print("✅ No Camper records found — nothing to fix.")
        conn.close()
        return

    if len(records) == 1:
        r = records[0]
        print(f"✅ Only one record: {r['sgr_id']} ({r['legal_first_name']} {r['legal_last_name']}) — no duplicate.")
        conn.close()
        return

    print(f"\nFound {len(records)} Camper records:")
    for r in records:
        print(f"  {r['sgr_id']} — {r['legal_first_name']} {r['legal_last_name']} (DOB: {r['date_of_birth']}, created: {r['created_at']})")

    keep    = dict(records[0])
    mergers = [dict(r) for r in records[1:]]
    keep_id = keep['person_id']

    print(f"\n  Keeping:  {keep['sgr_id']} (person_id={keep_id})")
    for m in mergers:
        print(f"  Merging:  {m['sgr_id']} (person_id={m['person_id']})")

    for merge in mergers:
        merge_id = merge['person_id']

        cur.execute("SELECT * FROM camper_details WHERE person_id = ?", (merge_id,))
        new_cd = cur.fetchone()
        if new_cd:
            new_cd = dict(new_cd)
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
                    tshirt_size=?, takes_lessons_school=?,
                    takes_lessons_outside=?, self_taught=?,
                    loves_to_sing=?, sings_in_choir=?,
                    plays_in_band=?, written_original_music=?,
                    can_read_music=?, attended_open_mic=?,
                    attended_sgr_show=?
                WHERE person_id=?
            """, (
                new_cd['school_name'], new_cd['grade_level'], new_cd['guardian_name'],
                new_cd['guardian_relationship'], new_cd['guardian_phone_primary'],
                new_cd['guardian_phone_alt'], new_cd['best_contact_method'],
                new_cd['referral_source'], new_cd['personality_notes'],
                new_cd['additional_staff_notes'], new_cd['favorite_musicians'],
                new_cd['favorite_song'], new_cd['live_music_experience'],
                new_cd['hobbies_interests'], new_cd['favorite_ice_cream'],
                new_cd['music_experience_description'], new_cd['memory_memorabilia_note'],
                new_cd['tshirt_size'], new_cd['takes_lessons_school'],
                new_cd['takes_lessons_outside'], new_cd['self_taught'],
                new_cd['loves_to_sing'], new_cd['sings_in_choir'],
                new_cd['plays_in_band'], new_cd['written_original_music'],
                new_cd['can_read_music'], new_cd['attended_open_mic'],
                new_cd['attended_sgr_show'], keep_id
            ))
            print(f"  ✅ Merged camper_details from {merge['sgr_id']}")

        cur.execute("UPDATE people SET legal_last_name='Last', date_of_birth='YYYY/MM/DD', updated_at=date('now') WHERE person_id=?", (keep_id,))

        cur.execute("SELECT * FROM medical WHERE person_id=?", (merge_id,))
        new_med = cur.fetchone()
        if new_med:
            new_med = dict(new_med)
            cur.execute("SELECT COUNT(*) FROM medical WHERE person_id=?", (keep_id,))
            if cur.fetchone()[0] > 0:
                cur.execute("UPDATE medical SET medical_conditions=?,medications=?,allergies=?,food_preferences=?,brings_own_food=?,updated_at=date('now') WHERE person_id=?",
                    (new_med['medical_conditions'],new_med['medications'],new_med['allergies'],new_med['food_preferences'],new_med['brings_own_food'],keep_id))
            else:
                cur.execute("INSERT INTO medical (person_id,medical_conditions,medications,allergies,food_preferences,brings_own_food,updated_at) VALUES (?,?,?,?,?,?,date('now'))",
                    (keep_id,new_med['medical_conditions'],new_med['medications'],new_med['allergies'],new_med['food_preferences'],new_med['brings_own_food']))
            print(f"  ✅ Merged medical from {merge['sgr_id']}")

        cur.execute("SELECT COUNT(*) FROM emergency_contacts WHERE person_id=?", (keep_id,))
        if cur.fetchone()[0] == 0:
            cur.execute("UPDATE emergency_contacts SET person_id=? WHERE person_id=?", (keep_id, merge_id))
            print(f"  ✅ Moved emergency contacts")

        cur.execute("DELETE FROM camper_instrument_interests WHERE person_id=?", (keep_id,))
        cur.execute("UPDATE camper_instrument_interests SET person_id=? WHERE person_id=?", (keep_id, merge_id))

        cur.execute("INSERT OR IGNORE INTO camp_attendance (person_id,camp_id,role_type) SELECT ?,camp_id,role_type FROM camp_attendance WHERE person_id=?", (keep_id, merge_id))

        cur.execute("PRAGMA table_info(people_change_history)")
        ch_cols = [r[1] for r in cur.fetchall()]
        fc  = 'field_name' if 'field_name' in ch_cols else 'changed_field'
        tbc = ', db_table' if 'db_table' in ch_cols else ''
        tbv = ", 'people'" if 'db_table' in ch_cols else ''
        cur.execute(f"INSERT INTO people_change_history (person_id,changed_at{tbc},{fc},old_value,new_value,is_safety_critical) VALUES (?,datetime('now'){tbv},'MERGE',?,'Merged into {keep['sgr_id']} — duplicate',0)",
            (keep_id, f"{merge['sgr_id']} ({merge['legal_first_name']} {merge['legal_last_name']})"))

        for table in ['camper_details','medical','emergency_contacts','camp_attendance','camper_instrument_interests']:
            cur.execute(f"DELETE FROM {table} WHERE person_id=?", (merge_id,))
        cur.execute("DELETE FROM people WHERE person_id=?", (merge_id,))
        print(f"  ✅ Deleted {merge['sgr_id']}")

    conn.commit()

    cur.execute("SELECT sgr_id,legal_first_name,legal_last_name,date_of_birth FROM people WHERE person_id=?", (keep_id,))
    r = cur.fetchone()
    cur.execute("SELECT COUNT(*) FROM people WHERE is_camper=1")
    campers = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM people")
    total = cur.fetchone()[0]
    conn.close()

    print(f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Done!
  ✅ {r['sgr_id']} — {r['legal_first_name']} {r['legal_last_name']} (DOB: {r['date_of_birth']})
  ✅ Campers: {campers}
  ✅ Total people: {total}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

⚠️  Reminder: Confirm Camper's birthday with Parent.
    We have <DOB> on file.
""")

if __name__ == '__main__':
    main()

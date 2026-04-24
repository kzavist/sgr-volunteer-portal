"""
SCRANTON GIRLS ROCK — Master Sync Script
=========================================
Runs both volunteer and camper imports in one command.

HOW TO USE:
1. Make sure your CSVs are in the same folder as this script
2. Close DB Browser if open
3. Open Terminal, navigate to your DB folder
4. Run: python3 sgr_sync.py

This script will:
1. Import / update volunteers from the volunteer CSV
2. Import / update campers from the camper CSV
3. Show a combined summary of what changed

FUTURE: When Google Forms API access is set up, this script
will pull fresh CSVs automatically before importing.
"""

import os
import sys
import importlib.util
from datetime import datetime

# ─────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────

DB_PATH         = "sgr_people.db"
VOL_CSV         = "2026 SGRC Volunteer Registration Form (Responses) - Form Responses 1.csv"
CAMPER_CSV      = "2026 SGRC Camper Registration Form (Responses) - Form Responses 1.csv"
VOL_SCRIPT      = "sgr_update.py"
CAMPER_SCRIPT   = "import_campers.py"

# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────

def section(title):
    width = 44
    print(f"\n{'━' * width}")
    print(f"  {title}")
    print(f"{'━' * width}")

def check_files():
    """Verify all required files exist before starting."""
    missing = []
    if not os.path.exists(DB_PATH):
        missing.append(f"❌ Database not found: '{DB_PATH}'")
    if not os.path.exists(VOL_SCRIPT):
        missing.append(f"❌ Volunteer script not found: '{VOL_SCRIPT}'")
    if not os.path.exists(CAMPER_SCRIPT):
        missing.append(f"❌ Camper script not found: '{CAMPER_SCRIPT}'")
    if not os.path.exists(VOL_CSV):
        missing.append(f"⚠️  Volunteer CSV not found: '{VOL_CSV}' — skipping volunteers")
    if not os.path.exists(CAMPER_CSV):
        missing.append(f"⚠️  Camper CSV not found: '{CAMPER_CSV}' — skipping campers")
    return missing

def run_module(script_path, db_override=None, vol_csv_override=None, camper_csv_override=None):
    """
    Load and run a script as a module, capturing its output.
    Overrides DB_PATH and CSV_PATH constants before running.
    """
    spec   = importlib.util.spec_from_file_location("mod", script_path)
    mod    = importlib.util.module_from_spec(spec)

    # Override config constants
    mod.DB_PATH = DB_PATH
    if vol_csv_override and 'sgr_update' in script_path:
        mod.CSV_PATH = vol_csv_override
    if camper_csv_override and 'camper' in script_path:
        mod.CSV_PATH = camper_csv_override

    spec.loader.exec_module(mod)
    mod.main()

# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

def main():
    print(f"\n⚡ SGR SYNC — {datetime.now().strftime('%B %d, %Y at %I:%M %p')}")

    # Check files
    issues = check_files()
    errors = [i for i in issues if i.startswith('❌')]
    warns  = [i for i in issues if i.startswith('⚠️')]

    if errors:
        print("\nCannot continue — missing required files:")
        for e in errors:
            print(f"  {e}")
        print("\nMake sure sgr_people.db, sgr_update.py and import_campers.py")
        print("are all in the same folder as this script.\n")
        sys.exit(1)

    if warns:
        print("\nWarnings:")
        for w in warns:
            print(f"  {w}")

    run_vol    = os.path.exists(VOL_CSV)
    run_camper = os.path.exists(CAMPER_CSV)

    # ── VOLUNTEERS ────────────────────────────
    if run_vol:
        section("STEP 1 OF 2 — VOLUNTEERS")
        try:
            run_module(VOL_SCRIPT, vol_csv_override=VOL_CSV)
        except SystemExit:
            pass
        except Exception as e:
            print(f"\n❌ Volunteer sync failed: {e}")
            import traceback; traceback.print_exc()
    else:
        section("STEP 1 OF 2 — VOLUNTEERS")
        print(f"  ⏭️  Skipped — CSV not found")

    # ── CAMPERS ───────────────────────────────
    if run_camper:
        section("STEP 2 OF 2 — CAMPERS")
        try:
            run_module(CAMPER_SCRIPT, camper_csv_override=CAMPER_CSV)
        except SystemExit:
            pass
        except Exception as e:
            print(f"\n❌ Camper sync failed: {e}")
            import traceback; traceback.print_exc()
    else:
        section("STEP 2 OF 2 — CAMPERS")
        print(f"  ⏭️  Skipped — CSV not found")

    # ── FINAL SUMMARY ─────────────────────────
    section("SYNC COMPLETE")
    try:
        import sqlite3
        conn = sqlite3.connect(DB_PATH)
        cur  = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM people WHERE is_volunteer = 1")
        vols = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM people WHERE is_camper = 1")
        camp = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM people")
        total = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM background_checks WHERE status = 'Pending'")
        bg_pending = cur.fetchone()[0]
        cur.execute("""
            SELECT COUNT(*) FROM people p
            LEFT JOIN background_checks b ON p.person_id = b.person_id
            WHERE p.is_volunteer = 1 AND b.check_id IS NULL
        """)
        bg_missing = cur.fetchone()[0]
        conn.close()

        print(f"""
  📊 Database totals:
     Volunteers:  {vols}
     Campers:     {camp}
     Total people:{total}

  🔍 Action items:
     BG checks pending:  {bg_pending}
     BG checks missing:  {bg_missing}
""")
        if bg_pending > 0 or bg_missing > 0:
            print(f"  ⚠️  Open the admin portal to review background check status.")
    except Exception as e:
        print(f"  Could not load summary: {e}")

    print(f"  Completed at {datetime.now().strftime('%I:%M:%S %p')}\n")


if __name__ == '__main__':
    main()

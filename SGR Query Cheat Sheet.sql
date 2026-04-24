-- ============================================================
-- SCRANTON GIRLS ROCK — Query Cheat Sheet
-- ============================================================
-- HOW TO USE IN DB BROWSER:
-- 1. Open DB Browser, click "Execute SQL" tab
-- 2. Paste any query below into the window
-- 3. Click the Play button (▶) to run it
-- 4. To save: click the floppy disk icon, give it a name
-- ============================================================


-- ────────────────────────────────────────────────────────────
-- COMPLIANCE & SAFETY
-- ────────────────────────────────────────────────────────────

-- [1] Background check status for all volunteers
-- Shows: name, check type, completed date, expiry, status, validity flag
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS full_name,
    p.email,
    b.check_type,
    b.completed_date,
    b.expiry_date,
    b.status,
    CASE
        WHEN b.check_id IS NULL                         THEN '❌ NO CHECK ON FILE'
        WHEN b.status = 'Banned'                        THEN '🚫 BANNED'
        WHEN b.status = 'Failed'                        THEN '❌ FAILED'
        WHEN b.status = 'Pending'                       THEN '⏳ PENDING'
        WHEN b.expiry_date < date('now')                THEN '❌ EXPIRED'
        WHEN b.expiry_date <= date('now', '+60 days')   THEN '⚠️ EXPIRING SOON'
        ELSE '✅ Valid'
    END AS validity_flag
FROM people p
LEFT JOIN background_checks b ON p.person_id = b.person_id
WHERE p.is_volunteer = 1
ORDER BY
    CASE b.status
        WHEN 'Banned'  THEN 1
        WHEN 'Failed'  THEN 2
        WHEN 'Pending' THEN 3
        ELSE 4
    END,
    b.expiry_date;


-- [2] Volunteers missing or with expired/expiring background checks (action list)
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS full_name,
    p.email,
    COALESCE(b.check_type, 'NONE')                  AS check_type,
    COALESCE(b.expiry_date, 'N/A')                  AS expiry_date,
    COALESCE(b.status, 'NO RECORD')                 AS status
FROM people p
LEFT JOIN background_checks b ON p.person_id = b.person_id
WHERE p.is_volunteer = 1
  AND (
    b.check_id IS NULL
    OR b.status IN ('Failed', 'Banned', 'Pending')
    OR b.expiry_date <= date('now', '+60 days')
  )
ORDER BY p.legal_last_name;


-- [3] All camper medical conditions and allergies (for nurse)
-- Only shows campers who have something flagged
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS camper_name,
    p.preferred_name,
    m.medical_conditions,
    m.medications,
    m.allergies,
    m.food_preferences,
    m.brings_own_food
FROM people p
JOIN medical m ON p.person_id = m.person_id
WHERE p.is_camper = 1
  AND (
    m.medical_conditions IS NOT NULL
    OR m.medications IS NOT NULL
    OR m.allergies IS NOT NULL
  )
ORDER BY p.legal_last_name;


-- [4] All camper medical info including food (full nurse reference sheet)
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS camper_name,
    p.preferred_name,
    p.pronouns,
    CAST((julianday('now') - julianday(p.date_of_birth)) / 365.25 AS INTEGER) AS age,
    m.medical_conditions,
    m.medications,
    m.allergies,
    m.food_preferences,
    m.brings_own_food,
    -- Emergency contact 1
    ec1.contact_name    AS ec1_name,
    ec1.relationship    AS ec1_relationship,
    ec1.phone_primary   AS ec1_phone,
    -- Emergency contact 2
    ec2.contact_name    AS ec2_name,
    ec2.relationship    AS ec2_relationship,
    ec2.phone_primary   AS ec2_phone
FROM people p
LEFT JOIN medical m          ON p.person_id = m.person_id
LEFT JOIN emergency_contacts ec1 ON p.person_id = ec1.person_id AND ec1.contact_order = 1
LEFT JOIN emergency_contacts ec2 ON p.person_id = ec2.person_id AND ec2.contact_order = 2
WHERE p.is_camper = 1
ORDER BY p.legal_last_name;


-- [5] Safety-critical change history (medical + interference notes)
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS full_name,
    h.changed_field,
    h.old_value,
    h.new_value,
    h.changed_at
FROM people_change_history h
JOIN people p ON h.person_id = p.person_id
WHERE h.is_safety_critical = 1
ORDER BY h.changed_at DESC;


-- ────────────────────────────────────────────────────────────
-- VOLUNTEER OPERATIONS
-- ────────────────────────────────────────────────────────────

-- [6] Full volunteer roster with availability and roles for 2026
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS full_name,
    p.preferred_name,
    p.pronouns,
    p.email,
    p.phone_primary,
    vd.availability_tier,
    vd.volunteered_before,
    GROUP_CONCAT(r.role_name, ' | ')                AS roles
FROM people p
JOIN volunteer_details vd   ON p.person_id = vd.person_id
LEFT JOIN volunteer_roles vr ON p.person_id = vr.person_id
    AND vr.camp_id = (SELECT camp_id FROM camps WHERE camp_year = 2026)
LEFT JOIN roles r            ON vr.role_id = r.role_id
WHERE p.is_volunteer = 1
GROUP BY p.person_id
ORDER BY vd.availability_tier, p.legal_last_name;


-- [7] Volunteers by role (who signed up for what)
SELECT
    r.role_name,
    r.crew_type,
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS full_name,
    p.preferred_name,
    vd.availability_tier,
    vr.completion_status,
    vr.completion_notes
FROM volunteer_roles vr
JOIN people p           ON vr.person_id = p.person_id
JOIN roles r            ON vr.role_id = r.role_id
JOIN volunteer_details vd ON p.person_id = vd.person_id
WHERE vr.camp_id = (SELECT camp_id FROM camps WHERE camp_year = 2026)
ORDER BY r.crew_type, r.role_name, p.legal_last_name;


-- [8] Role coverage summary (how many volunteers per role)
SELECT
    r.role_name,
    r.crew_type,
    COUNT(vr.id)    AS volunteer_count
FROM roles r
LEFT JOIN volunteer_roles vr ON r.role_id = vr.role_id
    AND vr.camp_id = (SELECT camp_id FROM camps WHERE camp_year = 2026)
GROUP BY r.role_id
ORDER BY r.crew_type, volunteer_count DESC;


-- [9] Volunteers by availability tier
SELECT
    vd.availability_tier,
    COUNT(*)        AS volunteer_count,
    GROUP_CONCAT(p.legal_first_name || ' ' || p.legal_last_name, ', ') AS names
FROM volunteer_details vd
JOIN people p ON vd.person_id = p.person_id
WHERE p.is_volunteer = 1
GROUP BY vd.availability_tier
ORDER BY
    CASE vd.availability_tier
        WHEN 'Full Time Plus' THEN 1
        WHEN 'Full Time'      THEN 2
        WHEN 'Part Time'      THEN 3
        WHEN 'Limited Time'   THEN 4
    END;


-- [10] Training attendance — who is registered for which session
SELECT
    t.training_name,
    t.session_date,
    t.session_time,
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS full_name,
    ta.attended
FROM training_attendance ta
JOIN people p    ON ta.person_id = p.person_id
JOIN trainings t ON ta.training_id = t.training_id
ORDER BY t.session_date, p.legal_last_name;


-- [11] Training completion summary (who has done both required trainings)
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS full_name,
    SUM(CASE WHEN t.training_name LIKE '%#1%' AND ta.attended = 1 THEN 1 ELSE 0 END) AS training_1_done,
    SUM(CASE WHEN t.training_name LIKE '%#2%' AND ta.attended = 1 THEN 1 ELSE 0 END) AS training_2_done,
    CASE
        WHEN SUM(ta.attended) >= 2 THEN '✅ Complete'
        WHEN SUM(ta.attended) = 1  THEN '⚠️ Partial'
        ELSE '❌ None'
    END AS training_status
FROM people p
LEFT JOIN training_attendance ta ON p.person_id = ta.person_id
LEFT JOIN trainings t            ON ta.training_id = t.training_id
WHERE p.is_volunteer = 1
GROUP BY p.person_id
ORDER BY training_status, p.legal_last_name;


-- [12] Mixer RSVP list
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS full_name,
    p.email,
    CASE ma.attended WHEN 1 THEN '✅ Yes' ELSE '❌ No / Unknown' END AS mixer_rsvp
FROM people p
LEFT JOIN mixer_attendance ma ON p.person_id = ma.person_id
    AND ma.camp_id = (SELECT camp_id FROM camps WHERE camp_year = 2026)
WHERE p.is_volunteer = 1
ORDER BY ma.attended DESC, p.legal_last_name;


-- [13] Volunteer instruments — what each riff leader can teach and at what level
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS full_name,
    i.name          AS instrument,
    vi.teaching_comfort,
    vi.notes
FROM volunteer_instruments vi
JOIN people p      ON vi.person_id = p.person_id
JOIN instruments i ON vi.instrument_id = i.instrument_id
ORDER BY i.name, vi.teaching_comfort;


-- [14] Volunteers with any interference notes flagged
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS full_name,
    vd.interference_notes
FROM volunteer_details vd
JOIN people p ON vd.person_id = p.person_id
WHERE vd.interference_notes IS NOT NULL
  AND LOWER(vd.interference_notes) != 'no'
  AND LOWER(vd.interference_notes) != 'none';


-- [15] Returning volunteers vs new this year
SELECT
    CASE vd.volunteered_before WHEN 1 THEN 'Returning' ELSE 'New' END AS volunteer_type,
    COUNT(*) AS count,
    GROUP_CONCAT(p.legal_first_name || ' ' || p.legal_last_name, ', ') AS names
FROM volunteer_details vd
JOIN people p ON vd.person_id = p.person_id
WHERE p.is_volunteer = 1
GROUP BY vd.volunteered_before;


-- ────────────────────────────────────────────────────────────
-- CAMPER OPERATIONS
-- ────────────────────────────────────────────────────────────

-- [16] Full camper roster with guardian contact info
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS camper_name,
    p.preferred_name,
    p.pronouns,
    CAST((julianday('now') - julianday(p.date_of_birth)) / 365.25 AS INTEGER) AS age,
    cd.school_name,
    cd.grade_level,
    cd.tshirt_size,
    cd.guardian_name,
    cd.guardian_relationship,
    cd.guardian_phone_primary,
    cd.best_contact_method,
    cd.referral_source
FROM people p
JOIN camper_details cd ON p.person_id = cd.person_id
WHERE p.is_camper = 1
ORDER BY p.legal_last_name;


-- [17] Camper ages at time of 2026 camp
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS camper_name,
    p.date_of_birth,
    CAST((julianday('2026-06-23') - julianday(p.date_of_birth)) / 365.25 AS INTEGER) AS age_at_camp
FROM people p
WHERE p.is_camper = 1
ORDER BY age_at_camp;


-- [18] Campers with instruments they want to bring to camp
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS camper_name,
    i.name          AS instrument,
    ci.owns_instrument
FROM camper_instruments ci
JOIN people p      ON ci.person_id = p.person_id
JOIN instruments i ON ci.instrument_id = i.instrument_id
WHERE ci.source = 'Before Camp'
  AND ci.camp_id = (SELECT camp_id FROM camps WHERE camp_year = 2026)
ORDER BY i.name;


-- [19] Instruments campers are excited to try at camp
SELECT
    i.name          AS instrument,
    COUNT(*)        AS interest_count,
    GROUP_CONCAT(p.legal_first_name || ' ' || p.legal_last_name, ', ') AS campers_interested
FROM camper_instrument_interests cii
JOIN people p      ON cii.person_id = p.person_id
JOIN instruments i ON cii.instrument_id = i.instrument_id
WHERE cii.camp_id = (SELECT camp_id FROM camps WHERE camp_year = 2026)
GROUP BY i.instrument_id
ORDER BY interest_count DESC;


-- [20] Camper musical background summary
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS camper_name,
    cd.takes_lessons_school,
    cd.takes_lessons_outside,
    cd.self_taught,
    cd.loves_to_sing,
    cd.sings_in_choir,
    cd.plays_in_band,
    cd.written_original_music,
    cd.can_read_music,
    cd.attended_open_mic,
    cd.attended_sgr_show,
    cd.music_experience_description
FROM camper_details cd
JOIN people p ON cd.person_id = p.person_id
WHERE p.is_camper = 1
ORDER BY p.legal_last_name;


-- [21] Campers who have attended an SGR show before (warm leads for social/engagement)
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS camper_name,
    cd.attended_sgr_show,
    cd.attended_open_mic,
    cd.live_music_experience
FROM camper_details cd
JOIN people p ON cd.person_id = p.person_id
WHERE p.is_camper = 1
  AND (cd.attended_sgr_show = 1 OR cd.attended_open_mic = 1)
ORDER BY p.legal_last_name;


-- [22] Volunteers who are also parents of campers (guardian links)
-- Note: guardian_volunteer_id column is added when you run import_campers.py
SELECT
    v.sgr_id                                            AS volunteer_sgr,
    v.legal_first_name || ' ' || v.legal_last_name     AS volunteer_name,
    c.sgr_id                                            AS camper_sgr,
    c.legal_first_name || ' ' || c.legal_last_name     AS camper_name,
    cd.guardian_relationship
FROM camper_details cd
JOIN people c ON cd.person_id = c.person_id
JOIN people v ON cd.guardian_volunteer_id = v.person_id
WHERE cd.guardian_volunteer_id IS NOT NULL
ORDER BY v.legal_last_name;


-- ────────────────────────────────────────────────────────────
-- LONGITUDINAL / SPONSOR STORYTELLING
-- ────────────────────────────────────────────────────────────

-- [23] How many camps has each person attended (volunteers + campers)
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS full_name,
    CASE WHEN p.is_volunteer = 1 AND p.is_camper = 1 THEN 'Both'
         WHEN p.is_volunteer = 1 THEN 'Volunteer'
         ELSE 'Camper' END                          AS person_type,
    COUNT(ca.camp_id)                               AS total_camps_attended
FROM people p
LEFT JOIN camp_attendance ca ON p.person_id = ca.person_id
GROUP BY p.person_id
ORDER BY total_camps_attended DESC, p.legal_last_name;


-- [24] Camper-to-volunteer pipeline (former campers now volunteering)
SELECT
    p.sgr_id,
    p.legal_first_name || ' ' || p.legal_last_name  AS full_name,
    p.camper_to_volunteer_year                      AS year_became_volunteer,
    COUNT(DISTINCT ca_c.camp_id)                    AS years_as_camper,
    COUNT(DISTINCT ca_v.camp_id)                    AS years_as_volunteer
FROM people p
LEFT JOIN camp_attendance ca_c ON p.person_id = ca_c.person_id AND ca_c.role_type = 'Camper'
LEFT JOIN camp_attendance ca_v ON p.person_id = ca_v.person_id AND ca_v.role_type = 'Volunteer'
WHERE p.was_camper_first = 1
GROUP BY p.person_id
ORDER BY p.camper_to_volunteer_year;


-- [25] Demographic summary for sponsor reporting (race/ethnicity)
SELECT
    COALESCE(p.race_ethnicity, 'Not specified')     AS race_ethnicity,
    COUNT(*)                                        AS count,
    CASE WHEN p.is_volunteer = 1 AND p.is_camper = 0 THEN 'Volunteer'
         WHEN p.is_camper = 1 AND p.is_volunteer = 0 THEN 'Camper'
         ELSE 'Both' END                            AS person_type
FROM people p
GROUP BY p.race_ethnicity, person_type
ORDER BY person_type, count DESC;


-- [26] Instrument discovery at camp (before vs. found at camp) — sponsor story
SELECT
    i.name                  AS instrument,
    SUM(CASE WHEN ci.source = 'Before Camp'       THEN 1 ELSE 0 END) AS brought_from_home,
    SUM(CASE WHEN ci.source = 'Discovered at Camp' THEN 1 ELSE 0 END) AS discovered_at_camp
FROM camper_instruments ci
JOIN instruments i ON ci.instrument_id = i.instrument_id
GROUP BY i.instrument_id
ORDER BY discovered_at_camp DESC;


-- [27] Year-over-year headcount (once you have multiple years of data)
SELECT
    c.camp_year,
    SUM(CASE WHEN ca.role_type = 'Volunteer' THEN 1 ELSE 0 END) AS volunteer_count,
    SUM(CASE WHEN ca.role_type = 'Camper'    THEN 1 ELSE 0 END) AS camper_count,
    COUNT(ca.id)                                                 AS total_people
FROM camps c
LEFT JOIN camp_attendance ca ON c.camp_id = ca.camp_id
GROUP BY c.camp_year
ORDER BY c.camp_year;


-- [28] Certifications on the volunteer team (skills inventory)
SELECT
    cert.name               AS certification,
    COUNT(vc.id)            AS volunteer_count,
    GROUP_CONCAT(p.legal_first_name || ' ' || p.legal_last_name, ', ') AS volunteers
FROM certifications cert
LEFT JOIN volunteer_certifications vc ON cert.certification_id = vc.certification_id
LEFT JOIN people p ON vc.person_id = p.person_id
GROUP BY cert.certification_id
ORDER BY volunteer_count DESC;


-- [29] T-shirt sizes needed (for ordering) — volunteers
SELECT
    vd.tshirt_size,
    COUNT(*) AS count
FROM volunteer_details vd
JOIN people p ON vd.person_id = p.person_id
WHERE p.is_volunteer = 1
  AND vd.tshirt_size IS NOT NULL
GROUP BY vd.tshirt_size
ORDER BY count DESC;


-- [30] T-shirt sizes needed — campers
SELECT
    cd.tshirt_size,
    COUNT(*) AS count
FROM camper_details cd
JOIN people p ON cd.person_id = p.person_id
WHERE p.is_camper = 1
  AND cd.tshirt_size IS NOT NULL
GROUP BY cd.tshirt_size
ORDER BY count DESC;


-- ============================================================
-- END OF QUERY CHEAT SHEET
-- ============================================================
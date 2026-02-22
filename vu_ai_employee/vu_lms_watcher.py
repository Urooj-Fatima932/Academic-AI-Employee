# vu_lms_watcher.py
# Bronze Tier: Logs into VULMS, scans all courses for pending quizzes
# and open assignments, then writes .md files to the Obsidian vault.

from playwright.sync_api import sync_playwright
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
import os
import sys
import json

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

load_dotenv()

VAULT = Path(os.getenv("VAULT_PATH"))
VU_USER = os.getenv("VU_USERNAME")
VU_PASS = os.getenv("VU_PASSWORD")
DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"

# Ensure vault folders exist
for folder in ["Quizzes", "Needs_Action", "Logs", "Notices"]:
    (VAULT / folder).mkdir(parents=True, exist_ok=True)


def safe_text(page, selector):
    """Return trimmed inner text of an element, or empty string if missing."""
    el = page.query_selector(selector)
    return el.inner_text().strip() if el else ""


def count_repeater_rows(page, id_prefix):
    """Count rows in an ASP.NET repeater by checking panel divs."""
    count = 0
    while page.query_selector(f"#{id_prefix}{count}"):
        count += 1
    return count


def enumerate_courses(page):
    """Use JS evaluation to get all courses and their button states from the dashboard."""
    return page.evaluate("""
        () => {
            const cards = document.querySelectorAll('#MainContent_divCourseList > div.col-lg-6');
            return Array.from(cards).map((card, i) => {
                const heading = card.querySelector('h3.m-portlet__head-text');
                const quizBtn = card.querySelector('input[id^="MainContent_gvCourseList_ibtnQuizzes_"]');
                const assignBtn = card.querySelector('input[id^="MainContent_gvCourseList_ibtnAssignments_"]');
                return {
                    index: i,
                    name: heading ? heading.innerText.trim() : 'unknown',
                    quizEnabled: quizBtn ? !quizBtn.closest('a').classList.contains('aspNetDisabled') : false,
                    assignEnabled: assignBtn ? !assignBtn.closest('a').classList.contains('aspNetDisabled') : false,
                    quizBtnId: quizBtn ? quizBtn.id : null,
                    assignBtnId: assignBtn ? assignBtn.id : null,
                };
            });
        }
    """)


def extract_course_code(course_name):
    """Extract course code like 'CS101' from 'CS101 - Introduction to Computing'."""
    return course_name.split(" - ")[0].strip() if " - " in course_name else course_name.strip()


def scan_quizzes(page, course_name):
    """Scan the quiz list page for active, unsubmitted quizzes."""
    course_code = extract_course_code(course_name)
    row_count = count_repeater_rows(page, "MainContent_gvTileRepeaterQuiz_pnl_")
    found = []

    print(f"  [QUIZ] Found {row_count} quiz rows for {course_code}")

    for i in range(row_count):
        title = safe_text(page, f"#MainContent_gvTileRepeaterQuiz_lblTitle_{i}")
        start_date = safe_text(page, f"#MainContent_gvTileRepeaterQuiz_lblStartDate_{i}")
        end_date = safe_text(page, f"#MainContent_gvTileRepeaterQuiz_lblEndDate_{i}")
        total_marks = safe_text(page, f"#MainContent_gvTileRepeaterQuiz_lblTotalMarks_{i}")
        result_marks = safe_text(page, f"#MainContent_gvTileRepeaterQuiz_lblGetMarks_{i}")

        # Status is inside a child <span> with color styling
        status_el = page.query_selector(f"#MainContent_gvTileRepeaterQuiz_lblStatus_{i} span")
        status = status_el.inner_text().strip() if status_el else safe_text(page, f"#MainContent_gvTileRepeaterQuiz_lblStatus_{i}")

        submitted_el = page.query_selector(f"#MainContent_gvTileRepeaterQuiz_lblSubmitted_{i} span")
        submitted = submitted_el.inner_text().strip() if submitted_el else safe_text(page, f"#MainContent_gvTileRepeaterQuiz_lblSubmitted_{i}")

        print(f"    [{i}] {title} | Status: {status} | Submitted: {submitted} | Due: {end_date}")

        # A quiz needs attention when: Active AND Not Submitted
        is_active = status.lower() == "active"
        is_not_submitted = "not submitted" in submitted.lower()

        if is_active and is_not_submitted:
            found.append({
                "course": course_code,
                "course_full": course_name,
                "title": title,
                "start_date": start_date,
                "end_date": end_date,
                "total_marks": total_marks,
                "status": status,
            })

    return found


def scan_assignments(page, course_name):
    """Scan the assignment list page for open (not submitted, not expired) assignments."""
    course_code = extract_course_code(course_name)
    row_count = count_repeater_rows(page, "MainContent_gvTileRepeaterAssignment_pnl_")
    found = []

    print(f"  [ASSIGN] Found {row_count} assignment rows for {course_code}")

    for i in range(row_count):
        title = safe_text(page, f"#MainContent_gvTileRepeaterAssignment_Label3_{i}")
        due_date = safe_text(page, f"#MainContent_gvTileRepeaterAssignment_lblDueDate_{i}")
        total_marks = safe_text(page, f"#MainContent_gvTileRepeaterAssignment_lblTotalMarks_{i}")
        lesson = safe_text(page, f"#MainContent_gvTileRepeaterAssignment_lblPayableAmount_{i}")
        score = safe_text(page, f"#MainContent_gvTileRepeaterAssignment_lblScore_{i}")

        # Check submission status — three possible states:
        # 1. Submitted: lblsubmitted_N exists with class txtGreen
        # 2. Expired: lblExpired_N exists with red text
        # 3. Open: neither exists — this assignment needs action
        submitted_el = page.query_selector(f"#MainContent_gvTileRepeaterAssignment_lblsubmitted_{i}")
        expired_el = page.query_selector(f"#MainContent_gvTileRepeaterAssignment_lblExpired_{i}")

        submitted_text = submitted_el.inner_text().strip() if submitted_el else ""
        expired_text = expired_el.inner_text().strip() if expired_el else ""

        if submitted_text:
            state = "Submitted"
        elif expired_text:
            state = "Expired"
        else:
            state = "Open"

        print(f"    [{i}] {title} | State: {state} | Due: {due_date} | Score: {score}")

        # Only flag assignments that are Open (not submitted AND not expired)
        if state == "Open":
            found.append({
                "course": course_code,
                "course_full": course_name,
                "title": title,
                "due_date": due_date,
                "total_marks": total_marks,
                "lesson": lesson,
            })

    return found


def scan_notice_board(page):
    """Scrape the public notice board (pre-login, no auth needed)."""
    print("[NOTICE] Opening notice board...")
    page.goto("https://vulms.vu.edu.pk/NoticeBoard/NoticeBoard2.aspx")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(2000)

    found = []

    # VULMS notice board uses a timeline layout:
    #   .m-timeline-3__item           — each notice item
    #     .m-timeline-3__item-time    — short date (e.g. "Feb 19 2026")
    #     a.newstext                  — notice title/link
    #     .m-timeline-3__item-link    — full date (e.g. "February 19, 2026")
    items = page.query_selector_all(".m-timeline-3__item")

    if items:
        for i, item in enumerate(items):
            # Extract title from the <a> link with class "newstext"
            title_el = item.query_selector("a.newstext")
            title = title_el.inner_text().strip() if title_el else ""

            # Extract full date from the item-link span
            date_el = item.query_selector(".m-timeline-3__item-link")
            date_text = date_el.inner_text().strip() if date_el else ""

            if not title:
                continue

            found.append({
                "title": title[:200],
                "date": date_text,
                "content_preview": "",
            })
            print(f"  [{i}] {title[:80]} | Date: {date_text}")
    else:
        # Structure not found — dump page for debugging
        print("[NOTICE] No timeline items found. Saving page HTML for debugging...")
        debug_dir = Path(__file__).parent / "debug_output"
        debug_dir.mkdir(exist_ok=True)
        html = page.content()
        debug_path = debug_dir / "notice_board_page.html"
        debug_path.write_text(html, encoding="utf-8")
        print(f"  [DEBUG] Saved to: {debug_path}")

    print(f"[NOTICE] Found {len(found)} notices")
    return found


def check_handbook(page):
    """Check if the student handbook site is accessible and capture basic info."""
    print("[HANDBOOK] Checking handbook.vu.edu.pk...")
    handbook_info = {"accessible": False, "title": "", "url": "http://handbook.vu.edu.pk"}

    try:
        page.goto("http://handbook.vu.edu.pk", timeout=15000)
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_timeout(2000)

        handbook_info["accessible"] = True
        handbook_info["title"] = page.title() or "VU Student Handbook"

        # Capture any visible heading or update text
        heading = page.query_selector("h1, h2, .title, .heading")
        if heading:
            handbook_info["heading"] = heading.inner_text().strip()[:200]

        print(f"  [OK] Handbook accessible: {handbook_info['title']}")
    except Exception as e:
        print(f"  [WARN] Handbook not accessible: {e}")

    return handbook_info


def create_quiz_file(quiz):
    """Write a quiz detection markdown file to the vault."""
    course = quiz["course"]
    title = quiz["title"]
    end_date = quiz["end_date"]
    safe_title = title.replace(" ", "_").replace("#", "").replace("/", "-")
    filename = f"QUIZ_{course}_{safe_title}_{datetime.now().strftime('%Y%m%d')}.md"
    filepath = VAULT / "Quizzes" / filename

    if filepath.exists():
        print(f"  [SKIP] Already exists: {filename}")
        return

    content = f"""---
type: quiz
course: {course}
course_full: {quiz['course_full']}
title: {title}
start_date: {quiz['start_date']}
deadline: {end_date}
total_marks: {quiz['total_marks']}
status: pending
detected: {datetime.now().isoformat()}
---

## Quiz Detected: {title}
**Course:** {course}
**Deadline:** {end_date}
**Total Marks:** {quiz['total_marks']}

## Reminder
- [ ] Study the relevant chapter
- [ ] Attempt quiz before deadline
"""
    if DRY_RUN:
        print(f"  [DRY RUN] Would create: {filename}")
    else:
        filepath.write_text(content, encoding="utf-8")
        print(f"  [QUIZ SAVED] {filename}")


def create_assignment_file(assign):
    """Write an assignment detection markdown file to the vault."""
    course = assign["course"]
    title = assign["title"]
    due_date = assign["due_date"]
    safe_title = title.replace(" ", "_").replace("#", "").replace("/", "-")
    filename = f"ASSIGN_{course}_{safe_title}_{datetime.now().strftime('%Y%m%d')}.md"
    filepath = VAULT / "Needs_Action" / filename

    if filepath.exists():
        print(f"  [SKIP] Already exists: {filename}")
        return

    content = f"""---
type: assignment
course: {course}
course_full: {assign['course_full']}
title: {title}
deadline: {due_date}
total_marks: {assign['total_marks']}
lesson: {assign['lesson']}
status: needs_draft
detected: {datetime.now().isoformat()}
---

## Assignment Detected: {title}
**Course:** {course}
**Deadline:** {due_date}
**Total Marks:** {assign['total_marks']}
**Lesson:** {assign['lesson']}

## Claude's Task
Read the assignment details above.
Prepare a complete draft solution.
Save draft to /Assignments/Drafts/
Update this file status to: draft_ready
"""
    if DRY_RUN:
        print(f"  [DRY RUN] Would create: {filename}")
    else:
        filepath.write_text(content, encoding="utf-8")
        print(f"  [ASSIGNMENT SAVED] {filename}")


def create_notice_file(notice):
    """Write a notice detection markdown file to the vault."""
    title = notice["title"]
    date_text = notice["date"]
    content_preview = notice.get("content_preview", "")
    safe_title = title[:60].replace(" ", "_").replace("#", "").replace("/", "-").replace("\\", "-")
    safe_title = "".join(c for c in safe_title if c.isalnum() or c in "_-")
    filename = f"NOTICE_{safe_title}_{datetime.now().strftime('%Y%m%d')}.md"
    filepath = VAULT / "Notices" / filename

    if filepath.exists():
        print(f"  [SKIP] Already exists: {filename}")
        return

    content = f"""---
type: notice
title: "{title}"
notice_date: "{date_text}"
status: pending
detected: {datetime.now().isoformat()}
---

## Notice: {title}
**Date:** {date_text}

{content_preview}

## Action
Check if this notice affects your courses, deadlines, or schedule.
"""
    if DRY_RUN:
        print(f"  [DRY RUN] Would create: {filename}")
    else:
        filepath.write_text(content, encoding="utf-8")
        print(f"  [NOTICE SAVED] {filename}")


def create_handbook_file(handbook_info):
    """Write or update the handbook reference file."""
    filepath = VAULT / "Notices" / "HANDBOOK_reference.md"

    if filepath.exists():
        print(f"  [SKIP] Handbook reference already exists")
        return

    title = handbook_info.get("title", "VU Student Handbook")
    heading = handbook_info.get("heading", "")
    url = handbook_info.get("url", "http://handbook.vu.edu.pk")

    content = f"""---
type: handbook
url: "{url}"
accessible: {str(handbook_info['accessible']).lower()}
title: "{title}"
last_checked: {datetime.now().isoformat()}
---

## Student Handbook
**URL:** {url}
**Title:** {title}
{f"**Heading:** {heading}" if heading else ""}

## Notes
The student handbook contains university policies, rules, and regulations.
Check it periodically for updates that may affect your studies.
"""
    if DRY_RUN:
        print(f"  [DRY RUN] Would create: HANDBOOK_reference.md")
    else:
        filepath.write_text(content, encoding="utf-8")
        print(f"  [HANDBOOK SAVED] HANDBOOK_reference.md")


def check_vulms():
    all_quizzes = []
    all_assignments = []
    all_notices = []
    handbook_info = {"accessible": False}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})

        # ── Pre-login: Notice Board & Handbook ───────────────────
        # These pages are publicly accessible — scrape before login
        all_notices = scan_notice_board(page)
        handbook_info = check_handbook(page)

        # ── Login ─────────────────────────────────────────────────
        print("[VULMS] Opening login page...")
        page.goto("https://vulms.vu.edu.pk")
        page.wait_for_load_state("networkidle")

        print("[VULMS] Logging in...")
        page.fill("#txtStudentID", VU_USER)
        page.fill("#txtPassword", VU_PASS)
        page.click("#ibtnLogin")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(5000)

        # ── Dashboard — enumerate courses ─────────────────────────
        print("[VULMS] Reading dashboard courses...")
        courses = enumerate_courses(page)
        print(f"[VULMS] Found {len(courses)} courses")

        for c in courses:
            quiz_tag = "ENABLED" if c["quizEnabled"] else "disabled"
            assign_tag = "ENABLED" if c["assignEnabled"] else "disabled"
            print(f"  [{c['index']}] {c['name']} | Quiz: {quiz_tag} | Assign: {assign_tag}")

        # ── Scan each course for quizzes ──────────────────────────
        for c in courses:
            if not c["quizEnabled"]:
                continue

            print(f"\n[QUIZ SCAN] {c['name']}...")
            quiz_btn = page.query_selector(f"#{c['quizBtnId']}")
            if not quiz_btn:
                print(f"  [WARN] Quiz button not found: {c['quizBtnId']}")
                continue

            quiz_btn.click()
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(2000)

            quizzes = scan_quizzes(page, c["name"])
            all_quizzes.extend(quizzes)

            # Navigate back to dashboard
            back_link = page.query_selector('a[href="../home.aspx"]')
            if back_link:
                back_link.click()
            else:
                page.go_back()
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(2000)

        # ── Scan each course for assignments ──────────────────────
        for c in courses:
            if not c["assignEnabled"]:
                continue

            print(f"\n[ASSIGN SCAN] {c['name']}...")
            assign_btn = page.query_selector(f"#{c['assignBtnId']}")
            if not assign_btn:
                print(f"  [WARN] Assignment button not found: {c['assignBtnId']}")
                continue

            assign_btn.click()
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(2000)

            assignments = scan_assignments(page, c["name"])
            all_assignments.extend(assignments)

            # Navigate back to dashboard
            back_link = page.query_selector('a[href="../home.aspx"]')
            if back_link:
                back_link.click()
            else:
                page.go_back()
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(2000)

        browser.close()

    # ── Create vault files ────────────────────────────────────────
    print(f"\n[RESULTS] {len(all_quizzes)} active quizzes, {len(all_assignments)} open assignments, {len(all_notices)} notices")

    for q in all_quizzes:
        create_quiz_file(q)

    for a in all_assignments:
        create_assignment_file(a)

    for n in all_notices:
        create_notice_file(n)

    if handbook_info.get("accessible"):
        create_handbook_file(handbook_info)

    # ── Write scan log ────────────────────────────────────────────
    log = {
        "timestamp": datetime.now().isoformat(),
        "courses_scanned": len(courses),
        "active_quizzes": len(all_quizzes),
        "open_assignments": len(all_assignments),
        "notices_found": len(all_notices),
        "handbook_accessible": handbook_info.get("accessible", False),
        "quizzes": all_quizzes,
        "assignments": all_assignments,
        "notices": all_notices,
    }
    log_path = VAULT / "Logs" / f"vulms_scan_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    log_path.write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[LOG] Scan log saved to: {log_path.name}")

    if DRY_RUN:
        print("\n[DRY RUN] No files were actually written to the vault.")
        print("[DRY RUN] Set DRY_RUN=false in .env to enable file creation.")

    print("[VULMS] Scan complete.")


if __name__ == "__main__":
    check_vulms()

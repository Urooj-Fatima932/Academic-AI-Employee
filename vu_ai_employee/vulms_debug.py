# vulms_debug.py
# Phase 2: Logs into VULMS, captures dashboard, then clicks into
# a course's Quiz and Assignment pages to capture their HTML structure.
# This reveals the selectors needed for vu_lms_watcher.py.

from playwright.sync_api import sync_playwright
from pathlib import Path
from dotenv import load_dotenv
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

load_dotenv()

VU_USER = os.getenv("VU_USERNAME")
VU_PASS = os.getenv("VU_PASSWORD")

OUTPUT = Path("debug_output")
OUTPUT.mkdir(exist_ok=True)


def save_page(page, name):
    """Save screenshot + HTML for the current page state."""
    page.screenshot(path=str(OUTPUT / f"{name}.png"), full_page=True)
    (OUTPUT / f"{name}.html").write_text(page.content(), encoding="utf-8")
    size_png = (OUTPUT / f"{name}.png").stat().st_size
    size_html = (OUTPUT / f"{name}.html").stat().st_size
    print(f"  -> Saved {name}.png ({size_png:,}b) + {name}.html ({size_html:,}b)")


def debug_vulms():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page(viewport={"width": 1280, "height": 900})

        # ── STEP 1: Login ──────────────────────────────────────────
        print("[1/7] Opening VULMS login page...")
        page.goto("https://vulms.vu.edu.pk")
        page.wait_for_load_state("networkidle")
        save_page(page, "01_login_page")

        print("[2/7] Logging in...")
        page.fill("#txtStudentID", VU_USER)
        page.fill("#txtPassword", VU_PASS)
        page.click("#ibtnLogin")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(5000)

        # ── STEP 2: Dashboard ──────────────────────────────────────
        print("[3/7] Capturing dashboard...")
        save_page(page, "02_dashboard")

        # ── STEP 3: List all courses and their button states ───────
        print("[4/7] Enumerating courses and button states...")
        course_info = page.evaluate("""
            () => {
                const cards = document.querySelectorAll('#MainContent_divCourseList > div.col-lg-6');
                return Array.from(cards).map((card, i) => {
                    const heading = card.querySelector('h3.m-portlet__head-text');
                    const quizBtn = card.querySelector('input[id^="MainContent_gvCourseList_ibtnQuizzes_"]');
                    const assignBtn = card.querySelector('input[id^="MainContent_gvCourseList_ibtnAssignments_"]');
                    const gdbBtn = card.querySelector('input[id^="MainContent_gvCourseList_ibtnGDB_"]');
                    return {
                        index: i,
                        name: heading ? heading.innerText.trim() : 'unknown',
                        quizEnabled: quizBtn ? !quizBtn.closest('a').classList.contains('aspNetDisabled') : false,
                        assignEnabled: assignBtn ? !assignBtn.closest('a').classList.contains('aspNetDisabled') : false,
                        gdbEnabled: gdbBtn ? !gdbBtn.closest('a').classList.contains('aspNetDisabled') : false,
                        quizBtnId: quizBtn ? quizBtn.id : null,
                        assignBtnId: assignBtn ? assignBtn.id : null,
                    };
                });
            }
        """)

        for c in course_info:
            quiz_state = "ENABLED" if c['quizEnabled'] else "disabled"
            assign_state = "ENABLED" if c['assignEnabled'] else "disabled"
            gdb_state = "ENABLED" if c['gdbEnabled'] else "disabled"
            print(f"  [{c['index']}] {c['name']} | Quiz: {quiz_state} | Assign: {assign_state} | GDB: {gdb_state}")

        # Find first course with enabled quizzes
        quiz_course = next((c for c in course_info if c['quizEnabled']), None)
        # Find first course with enabled assignments
        assign_course = next((c for c in course_info if c['assignEnabled']), None)

        # ── STEP 4: Click into Quiz page ───────────────────────────
        if quiz_course:
            print(f"\n[5/7] Clicking Quiz button for: {quiz_course['name']}...")
            quiz_btn = page.query_selector(f"#{quiz_course['quizBtnId']}")
            if quiz_btn:
                quiz_btn.click()
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(3000)
                save_page(page, "03_quiz_page")

                # Also dump all table/list structures on this page
                quiz_structure = page.evaluate("""
                    () => {
                        const tables = document.querySelectorAll('table');
                        const tableInfo = Array.from(tables).map((t, i) => ({
                            index: i,
                            id: t.id,
                            class: t.className,
                            rows: t.rows.length,
                            headerCells: t.rows.length > 0
                                ? Array.from(t.rows[0].cells).map(c => c.innerText.trim())
                                : [],
                            firstDataRow: t.rows.length > 1
                                ? Array.from(t.rows[1].cells).map(c => c.innerText.trim().substring(0, 80))
                                : []
                        }));

                        const grids = document.querySelectorAll('[id*="GridView"], [id*="gv"], [id*="Grid"]');
                        const gridInfo = Array.from(grids).map(g => ({
                            id: g.id,
                            tag: g.tagName,
                            class: g.className,
                            childCount: g.children.length
                        }));

                        return { tables: tableInfo, grids: gridInfo };
                    }
                """)
                import json
                (OUTPUT / "03_quiz_structure.json").write_text(
                    json.dumps(quiz_structure, indent=2), encoding="utf-8"
                )
                print(f"  -> Found {len(quiz_structure['tables'])} tables, {len(quiz_structure['grids'])} grid elements")

                # Go back to dashboard for assignment capture
                page.go_back()
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(3000)
        else:
            print("\n[5/7] No course has quizzes enabled — skipping")

        # ── STEP 5: Click into Assignment page ─────────────────────
        if assign_course:
            print(f"\n[6/7] Clicking Assignment button for: {assign_course['name']}...")
            assign_btn = page.query_selector(f"#{assign_course['assignBtnId']}")
            if assign_btn:
                assign_btn.click()
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(3000)
                save_page(page, "04_assignment_page")

                # Dump table/list structures
                assign_structure = page.evaluate("""
                    () => {
                        const tables = document.querySelectorAll('table');
                        const tableInfo = Array.from(tables).map((t, i) => ({
                            index: i,
                            id: t.id,
                            class: t.className,
                            rows: t.rows.length,
                            headerCells: t.rows.length > 0
                                ? Array.from(t.rows[0].cells).map(c => c.innerText.trim())
                                : [],
                            firstDataRow: t.rows.length > 1
                                ? Array.from(t.rows[1].cells).map(c => c.innerText.trim().substring(0, 80))
                                : []
                        }));

                        const grids = document.querySelectorAll('[id*="GridView"], [id*="gv"], [id*="Grid"]');
                        const gridInfo = Array.from(grids).map(g => ({
                            id: g.id,
                            tag: g.tagName,
                            class: g.className,
                            childCount: g.children.length
                        }));

                        return { tables: tableInfo, grids: gridInfo };
                    }
                """)
                import json
                (OUTPUT / "04_assignment_structure.json").write_text(
                    json.dumps(assign_structure, indent=2), encoding="utf-8"
                )
                print(f"  -> Found {len(assign_structure['tables'])} tables, {len(assign_structure['grids'])} grid elements")
        else:
            print("\n[6/7] No course has assignments enabled — skipping")

        # ── STEP 6: Summary ────────────────────────────────────────
        print("\n[7/7] Done!")
        browser.close()

    print(f"\nAll files saved to: {OUTPUT.resolve()}")
    print("Files created:")
    for f in sorted(OUTPUT.glob("*")):
        print(f"  {f.name} ({f.stat().st_size:,} bytes)")


if __name__ == "__main__":
    debug_vulms()

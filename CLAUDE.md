# VU Academic AI Employee — Project Architecture

## What This System Does

This is a **Bronze Tier Digital Employee** that helps Virtual University of Pakistan students manage their academic workload by:

1. **Detecting** new quizzes and assignments on VULMS automatically
2. **Scanning** email for academic opportunities (scholarships, internships, competitions)
3. **Preparing** draft solutions and filtering opportunities based on student profile
4. **Updating** a central dashboard so nothing gets missed

At Bronze tier, everything runs **manually** — you trigger the scripts when you want them to run. The system does not run on its own yet (that's Silver+).

---

## System Architecture — How It All Connects

```
┌─────────────────────────────────────────────────────────────────┐
│                   EXTERNAL SOURCES (What We Watch)              │
│                                                                 │
│   VULMS Portal          Gmail Inbox         Your Actions        │
│   (quizzes, assignments) (opportunities)    (goals, files)      │
└─────────┬────────────────────┬────────────────────┬────────────┘
          │                    │                    │
          │ Watchers scrape    │ Watchers scan      │ Manual input
          │ and detect         │ and filter         │
          ▼                    ▼                    ▼
┌─────────────────────────────────────────────────────────────────┐
│                   PYTHON WATCHER SCRIPTS                        │
│                                                                 │
│  vulms_watcher.py       opportunity_hunter.py    (future)       │
│  Logs into VULMS        Scans Gmail API          File watcher  │
│  Detects new items      Filters by keywords                    │
│  Creates .md files      Creates .md files                       │
└─────────────────────────┬───────────────────────────────────────┘
                          │ Writes files to vault
                          ▼
┌─────────────────────────────────────────────────────────────────┐
│              OBSIDIAN VAULT (The Shared Memory)                 │
│                                                                 │
│  /Needs_Action/      ← New assignments to process               │
│  /Quizzes/           ← Detected quizzes with deadlines          │
│  /Opportunities/     ← Filtered opportunities                   │
│  /Assignments/Drafts/ ← Claude's draft solutions                │
│  /Pending_Approval/  ← Actions awaiting your OK                 │
│  /Done/              ← Archive of completed items               │
│  Dashboard.md        ← Current status (Claude updates this)     │
│  Profile.md          ← Your info (Claude reads this)            │
│  CLAUDE.md           ← Instructions for Claude                  │
└─────────────────────────┬───────────────────────────────────────┘
                          │ Claude reads and writes
                          ▼
┌─────────────────────────────────────────────────────────────────┐
│                   CLAUDE CODE (The Brain)                       │
│                                                                 │
│  1. Reads files in /Needs_Action/                               │
│  2. Reads Profile.md to understand you                          │
│  3. Prepares draft solutions for assignments                    │
│  4. Filters opportunities against your profile                  │
│  5. Updates Dashboard.md with current status                    │
│  6. Moves processed files to /Done/                             │
└─────────────────────────┬───────────────────────────────────────┘
                          │ Creates outputs
                          ▼
┌─────────────────────────────────────────────────────────────────┐
│                      OUTPUTS (What You Get)                     │
│                                                                 │
│  Draft assignment solutions in /Assignments/Drafts/             │
│  Updated Dashboard.md showing all pending items                 │
│  Filtered opportunities with match scores                       │
│  Approval requests in /Pending_Approval/                        │
└─────────────────────────────────────────────────────────────────┘
```

---

## File Structure — What Lives Where

```
vu_ai_employee/                    ← Your Python project (outside vault)
├── .env                           ← Credentials (NEVER commit to Git)
├── .gitignore                     ← Excludes .env and sensitive files
├── vulms_watcher.py               ← Detects VULMS quizzes/assignments
├── opportunity_hunter.py          ← Scans Gmail for opportunities
├── orchestrator.py                ← (Silver+) Coordinates everything
├── pyproject.toml                 ← UV project config
└── uv.lock                        ← UV dependency lock

~/Documents/AI_Employee_Vault/     ← Your Obsidian vault
├── Needs_Action/                  ← Watchers write new items here
├── Quizzes/                       ← Detected quizzes
├── Assignments/
│   ├── Drafts/                    ← Claude writes draft solutions here
│   └── Approved/                  ← You move drafts here after review
├── Opportunities/                 ← Detected opportunities
├── Pending_Approval/              ← Approval requests from Claude
├── Approved/                      ← You move approval files here
├── Done/                          ← Archive of completed tasks
├── Logs/                          ← System logs
├── Skills/
│   └── assignment_drafter/
│       └── SKILL.md               ← Instructions for drafting assignments
├── Dashboard.md                   ← Central status view
├── Profile.md                     ← Your personal info
├── CLAUDE.md                      ← Instructions for Claude Code
└── PROJECT.md                     ← This file
```

---

## The Scripts — What Each One Does

### 1. `vulms_watcher.py`

**Purpose:** Logs into VULMS, checks your courses for new quizzes and assignments.

**What it does:**
1. Reads your VU credentials from `.env`
2. Launches a browser (Playwright) and logs into VULMS
3. Navigates through each of your courses
4. Looks for quiz/assignment items with "pending" status
5. For quizzes: Creates a file in `/Quizzes/`
6. For assignments: Downloads the file, creates a file in `/Needs_Action/`

**When to run:**
```bash
cd ~/Projects/vu_ai_employee
uv run python vulms_watcher.py
```

**Expected output:**
```
[QUIZ DETECTED] CS301 Quiz 4 - Due: 2026-01-20
[ASSIGNMENT DETECTED] CS401 Assignment 1 - Due: 2026-01-25
VULMS scan complete.
```

**What it creates:**
- `/Quizzes/QUIZ_CS301_20260117.md`
- `/Needs_Action/ASSIGN_CS401_20260117.md`

**Troubleshooting:**
- If it finds nothing: Check your VU_USERNAME and VU_PASSWORD in `.env`
- If login fails: CSS selectors may need updating (VULMS changed their HTML)
- If it crashes: Make sure Playwright browser is installed: `uv run playwright install chromium`

---

### 2. `opportunity_hunter.py`

**Purpose:** Scans your Gmail for emails containing opportunity keywords.

**What it does:**
1. Reads Gmail API credentials from `.env`
2. Connects to Gmail (first time: opens browser for login)
3. Searches for unread emails containing keywords like:
   - scholarship, internship, competition, hackathon, fellowship, grant, award
4. For each match: Creates a file in `/Opportunities/`
5. Marks the email as read so it won't process it again

**When to run:**
```bash
cd ~/Projects/vu_ai_employee
uv run python opportunity_hunter.py
```

**Expected output:**
```
Found 3 potential opportunity emails
[OPPORTUNITY SAVED] Google STEP Internship 2026
[OPPORTUNITY SAVED] HEC Indigenous Scholarship
[OPPORTUNITY SAVED] ACM Student Research Competition
```

**What it creates:**
- `/Opportunities/OPP_20260117_103045.md` (timestamp-based names)

**Troubleshooting:**
- First run: Browser will open for Google login — this is normal
- If it finds 0 emails: Send yourself a test email with "scholarship" in the subject
- If "403 Forbidden": Enable Gmail API in Google Cloud Console

---

### 3. Claude Code (You run this manually)

**Purpose:** The reasoning engine that processes detected items and prepares outputs.

**What it does:**
1. Reads files from `/Needs_Action/`, `/Quizzes/`, `/Opportunities/`
2. Reads `CLAUDE.md` to understand its role
3. Reads `Profile.md` to understand who you are
4. For assignments: Prepares draft outlines
5. For opportunities: Matches against your profile
6. Updates `Dashboard.md`
7. Moves processed files to `/Done/`

**When to run:**
```bash
cd ~/Documents/AI_Employee_Vault
claude
```

Then type:
```
Check /Needs_Action/, /Quizzes/, and /Opportunities/.
Process everything following your CLAUDE.md instructions.
Update Dashboard.md when done.
```

**Expected behavior:**
Claude will:
- List what it found
- Show what files it created
- Update Dashboard.md
- Tell you where to find drafts for review

**Troubleshooting:**
- If Claude doesn't follow instructions: Make sure `CLAUDE.md` exists in vault root
- If Claude can't find files: Wrong vault path — run `pwd` to confirm
- If outputs are vague: Explicitly ask for specific file paths in your prompt

---

### 4. `orchestrator.py` (Silver+ only)

**Purpose:** Runs everything on a schedule so you don't have to trigger manually.

**Status at Bronze:** Not used yet. You run scripts manually.

**What it will do later:**
- Runs `vulms_watcher.py` every 2 hours
- Runs `opportunity_hunter.py` every 4 hours
- Triggers Claude automatically after each scan
- Checks `/Approved/` folder every 15 minutes

**When you'll use it:** After completing Bronze and moving to Silver tier.

---

## The Workflow — Step by Step

### **Morning Routine (Bronze Tier)**

**Step 1: Scan VULMS**
```bash
cd ~/Projects/vu_ai_employee
uv run python vulms_watcher.py
```
→ Creates files in `/Quizzes/` and `/Needs_Action/`

**Step 2: Scan Gmail**
```bash
uv run python opportunity_hunter.py
```
→ Creates files in `/Opportunities/`

**Step 3: Process Everything**
```bash
cd ~/Documents/AI_Employee_Vault
claude
```

Prompt:
```
Process all new items. Update Dashboard.md. Give me a summary.
```

**Step 4: Review Outputs**
Open Obsidian:
- Check `Dashboard.md` for current status
- Review drafts in `/Assignments/Drafts/`
- Review opportunities in `/Opportunities/`

**Step 5: Take Action**
- Read the assignment draft
- If satisfied: Submit on VULMS yourself
- If opportunity is relevant: Apply manually

---

## Key Files Explained

### `.env` — Your Credentials

```bash
# Path to your Obsidian vault
VAULT_PATH=/Users/yourname/Documents/AI_Employee_Vault

# VU login credentials
VU_USERNAME=your_email@vu.edu.pk
VU_PASSWORD=your_password

# Gmail API credentials file location
GMAIL_CREDENTIALS_PATH=./credentials.json

# Safety flag — set to false only when confident
DRY_RUN=true
```

**Critical:** Never commit this to Git. It's already in `.gitignore`.

---

### `Dashboard.md` — Your Status View

This is what you open in Obsidian to see everything at a glance.

Claude updates this automatically. You just read it.

Example:
```markdown
# VU Academic AI Employee Dashboard
_Last updated: 2026-01-17 10:30 AM_

## Quizzes Pending
| Course | Title | Deadline | Days Left | Status |
|--------|-------|----------|-----------|--------|
| CS301 | Quiz 4 | 2026-01-20 | 3 | Active |
| MTH301 | Quiz 2 | 2026-01-22 | 5 | Active |

## Assignments
| Course | Title | Deadline | Draft Ready? |
|--------|-------|----------|--------------|
| CS401 | Assignment 1 | 2026-01-25 | ✅ Yes |

## Opportunities
| Title | Type | Deadline | Match |
|-------|------|----------|-------|
| Google STEP | Internship | 2026-02-15 | High |
| HEC Scholarship | Scholarship | 2026-02-01 | Medium |

## This Week
- Quizzes due: 2
- Assignments to submit: 1
- Opportunities to review: 2
```

---

### `Profile.md` — Who You Are

Claude reads this to understand your context.

Fill it in accurately:

```markdown
# Profile

---
name: Your Name
degree: BS Computer Science
semester: 4
gpa: 3.2
university: Virtual University of Pakistan
skills: [Python, JavaScript, HTML, CSS, Git]
interests: [AI, Web Development, Automation]
---

## About Me
CS student at VU, currently in 4th semester.
Building AI agents and automation tools.

## Current Goals
- Maintain GPA above 3.0
- Complete hackathon successfully
- Land a software internship by June 2026
```

---

### `CLAUDE.md` — Instructions for Claude

This tells Claude exactly how to behave. It defines:
- Workflows for assignments, quizzes, opportunities
- Response style
- What it can and cannot do
- How to update Dashboard

Claude reads this automatically when running in the vault.

---

## Common Commands Reference

### Run watchers manually (Bronze)
```bash
# Navigate to project
cd ~/Projects/vu_ai_employee

# Check VULMS
uv run python vulms_watcher.py

# Check Gmail
uv run python opportunity_hunter.py
```

### Run Claude
```bash
# Navigate to vault
cd ~/Documents/AI_Employee_Vault

# Start Claude Code
claude
```

### Check what's pending
Open Obsidian and look at:
- `Dashboard.md` — overall status
- `/Needs_Action/` — items waiting to be processed
- `/Assignments/Drafts/` — drafts waiting for your review

### Approve a draft
1. Read the draft in `/Assignments/Drafts/`
2. Edit if needed
3. Submit manually on VULMS
4. Move the draft file to `/Done/` (or delete it)

---

## Bronze vs Silver vs Gold — What Changes

| Feature | Bronze | Silver | Gold |
|---------|--------|--------|------|
| **How you trigger it** | Manually run scripts | Runs on schedule (PM2) | Fully autonomous |
| **VULMS scanning** | You run the script | Auto every 2 hours | Auto + Ralph loop |
| **Gmail scanning** | You run the script | Auto every 4 hours | Auto + Ralph loop |
| **Claude processing** | You prompt manually | Auto after each scan | Autonomous completion |
| **Dashboard updates** | Claude when asked | Claude automatically | Claude continuously |
| **Approval workflow** | You review files | Folder-based HITL | Folder-based HITL |
| **Error recovery** | Manual restart | PM2 auto-restart | Watchdog + recovery |
| **Weekly audit** | None | None | Sunday night report |

---

## Testing Checklist — Bronze Tier

Before considering Bronze complete, verify:

- [ ] VULMS watcher detects at least one quiz or assignment
- [ ] Files appear in `/Quizzes/` or `/Needs_Action/`
- [ ] Opportunity hunter finds at least one email (send yourself a test if needed)
- [ ] Files appear in `/Opportunities/`
- [ ] Claude can read and process files from all folders
- [ ] Claude creates draft in `/Assignments/Drafts/`
- [ ] Claude updates `Dashboard.md` correctly
- [ ] Claude moves processed files to `/Done/`
- [ ] You can manually review and approve drafts
- [ ] All credentials in `.env` are correct and working

---

## Troubleshooting — Common Issues

### "VULMS watcher finds nothing"
**Likely cause:** CSS selectors don't match VULMS HTML  
**Fix:** Open VULMS in Chrome, right-click an element, inspect it, find the actual class names, update the script

### "Gmail API returns 403"
**Likely cause:** Gmail API not enabled  
**Fix:** Go to console.cloud.google.com → APIs & Services → Enable Gmail API

### "Claude doesn't follow CLAUDE.md instructions"
**Likely cause:** File not in vault root  
**Fix:** Move `CLAUDE.md` to `~/Documents/AI_Employee_Vault/CLAUDE.md`

### "Playwright crashes immediately"
**Likely cause:** Browser not installed  
**Fix:** Run `uv run playwright install chromium`

### "Nothing happens when I run scripts"
**Likely cause:** Wrong Python environment  
**Fix:** Always prefix with `uv run` — example: `uv run python vulms_watcher.py`

---

## Security Reminders

- ✅ `.env` is in `.gitignore` — never commit it
- ✅ Never share your VULMS password with anyone
- ✅ Gmail token stored locally — treat it like a password
- ✅ Run with `DRY_RUN=true` first before allowing real actions
- ✅ Review every draft before submitting
- ✅ Keep Playwright session files private (don't upload to GitHub)

---

## Next Steps After Bronze

Once Bronze is working reliably:

1. **Move to Silver:** Set up `orchestrator.py` with PM2 so it runs automatically
2. **Add scheduling:** Use `schedule` library to run watchers on a timer
3. **Implement HITL properly:** Folder-based approval workflow
4. **Add WhatsApp watcher:** Monitor your VU class groups for announcements
5. **Weekly briefing:** Automated Monday morning summary

But first — get Bronze working perfectly. Automation on top of a broken foundation is just automated failure.

---

## Project Philosophy

This system is designed around three principles:

1. **Local-first:** Your data stays on your machine, in plain text files you can read
2. **Human-in-the-loop:** The AI prepares, you approve — never the other way around
3. **Incremental automation:** Start manual (Bronze), then automate gradually (Silver/Gold)

You should always be in control. The AI removes friction, not responsibility.

---

## Questions to Ask Yourself

Before moving to the next tier:

- Can I explain what each script does and when to run it?
- Do I trust the VULMS watcher to detect things correctly?
- Am I comfortable with the drafts Claude produces?
- Do I understand the folder structure and why each folder exists?
- Have I tested the system with real VULMS data?

If any answer is "no" — stay at Bronze longer. A solid foundation matters more than speed
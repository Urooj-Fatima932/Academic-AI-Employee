# opportunity_hunter.py
# This script scans your Gmail inbox for academic opportunities.

from pathlib import Path                                    # Clean way to handle file paths
from datetime import datetime                               # For timestamps in filenames
from dotenv import load_dotenv                              # Reads your .env file
import os                                                   # Access environment variables
import sys                                                  # For fixing Windows console encoding
import time                                                 # Brief pause between saves

# Fix Windows console encoding so emojis in email subjects don't crash print()
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from google.oauth2.credentials import Credentials           # Handle OAuth tokens
from google_auth_oauthlib.flow import InstalledAppFlow      # First-time login flow
from google.auth.transport.requests import Request          # Refresh expired tokens
from googleapiclient.discovery import build                 # Build Gmail API client

# This line reads your .env file and loads all values into os.environ
# Without this, os.getenv() would return None for everything
load_dotenv()

# Read config from environment (never hardcode these values in code)
VAULT = Path(os.getenv("VAULT_PATH"))          # Where to write detected opportunities
CREDS_PATH = os.getenv("GMAIL_CREDENTIALS_PATH", "./Credentials.json")
TOKEN_PATH = Path("token.json")                # Stores your login token after first auth

# Gmail API scope — modify allows reading AND marking emails as read
SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]

# Keywords that signal an academic opportunity in an email
KEYWORDS = [
    "scholarship", "internship", "competition", "hackathon",
    "fellowship", "grant", "award", "job opening", "hiring",
    "apply now", "deadline", "opportunity"
]


def get_gmail_service():
    """Authenticate with Gmail and return the service object."""
    creds = None

    # Check if we already have a saved token from a previous run
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)

    # If no valid token, start the login flow
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            # Token expired — refresh it without opening browser
            creds.refresh(Request())
        else:
            # No token at all — open browser for first-time login
            print("Opening browser for Google login (first time only)...")
            flow = InstalledAppFlow.from_client_secrets_file(CREDS_PATH, SCOPES)
            creds = flow.run_local_server(port=0)

        # Save the token so we don't have to login every time
        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")

    # Build and return the Gmail API service
    return build("gmail", "v1", credentials=creds)


def search_opportunities(service):
    """Search Gmail for unread emails containing opportunity keywords."""
    # Build a Gmail search query:
    # "is:unread (scholarship OR internship OR competition OR ...)"
    keyword_query = " OR ".join(KEYWORDS)
    query = f"is:unread ({keyword_query})"

    results = service.users().messages().list(
        userId="me",
        q=query,
        maxResults=20  # Limit to 20 per run to avoid overload
    ).execute()

    messages = results.get("messages", [])
    return messages


def get_email_details(service, msg_id):
    """Fetch subject, sender, date, and body snippet from an email."""
    msg = service.users().messages().get(
        userId="me",
        id=msg_id,
        format="full"
    ).execute()

    headers = msg.get("payload", {}).get("headers", [])
    subject = ""
    sender = ""
    date = ""

    for header in headers:
        name = header.get("name", "").lower()
        if name == "subject":
            subject = header.get("value", "No Subject")
        elif name == "from":
            sender = header.get("value", "Unknown")
        elif name == "date":
            date = header.get("value", "")

    # Get the email body snippet (short preview text Gmail provides)
    snippet = msg.get("snippet", "")

    return {
        "id": msg_id,
        "subject": subject,
        "sender": sender,
        "date": date,
        "snippet": snippet
    }


def save_opportunity(email_data):
    """Save an opportunity as a markdown file in the vault."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = VAULT / "Opportunities" / f"OPP_{timestamp}.md"

    filepath.write_text(f"""---
type: opportunity
source: gmail
subject: "{email_data['subject']}"
sender: "{email_data['sender']}"
date: "{email_data['date']}"
status: needs_review
detected: {datetime.now().isoformat()}
---

## Opportunity Detected

**Subject:** {email_data['subject']}
**From:** {email_data['sender']}
**Date:** {email_data['date']}

## Email Preview
{email_data['snippet']}

## Claude's Task
Read this opportunity and compare against Profile.md.
Assign a match score (High / Medium / Low).
Update Dashboard.md with relevant opportunities.
""", encoding="utf-8")
    print(f"[OPPORTUNITY SAVED] {email_data['subject']}")


def mark_as_read(service, msg_id):
    """Mark an email as read so it won't be processed again."""
    service.users().messages().modify(
        userId="me",
        id=msg_id,
        body={"removeLabelIds": ["UNREAD"]}
    ).execute()


def scan_gmail():
    """Main function: authenticate, search, save, and mark emails."""
    service = get_gmail_service()

    print("Scanning Gmail for opportunities...")
    messages = search_opportunities(service)

    if not messages:
        print("[NO NEW OPPORTUNITIES] No matching unread emails found.")
        return

    print(f"Found {len(messages)} potential opportunity emails")

    for msg in messages:
        email_data = get_email_details(service, msg["id"])
        save_opportunity(email_data)
        mark_as_read(service, msg["id"])
        time.sleep(1)  # Avoid timestamp collisions in filenames

    print(f"Gmail scan complete. {len(messages)} opportunities saved.")


# Entry point — runs when you execute: python opportunity_hunter.py
if __name__ == "__main__":
    scan_gmail()

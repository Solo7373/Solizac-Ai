"""Seed data for the simulated phone.

The persona is fictional. Nothing here is read from a real phone, contact list,
message store or SACCO system; every record is inserted into the prototype's
own SQLite file so the consent flow can be demonstrated safely.

Rows are scoped to one account session. Demo mode is off in production, so a
hosted account starts with a clean workspace.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from . import db


PERSONA = {
    "name": "Joan Namusoke",
    "short_name": "Joan",
    "role": "Final-year student & thrift seller",
    "location": "Kampala",
}


def _minutes_ago(minutes: int) -> str:
    return (datetime.now().astimezone() - timedelta(minutes=minutes)).isoformat(
        timespec="seconds"
    )


def _next_weekday(weekday: int, hour: int, minute: int = 0) -> str:
    now = datetime.now().astimezone()
    days = (weekday - now.weekday()) % 7
    target = (now + timedelta(days=days)).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )
    if target <= now:
        target += timedelta(days=7)
    return target.isoformat(timespec="seconds")


def seed_for_session(session_id: str) -> bool:
    """Seed the fictional demo device once for one session.

    Returns ``True`` when rows were inserted. The marker lives in ``meta`` so a
    reset or restart cannot duplicate the demo inbox.
    """
    key = f"seed_session:{session_id}"
    row = db.fetchone("SELECT value FROM meta WHERE key = ?", (key,))
    if row:
        return False
    seed_all(session_id)
    db.execute(
        "INSERT INTO meta (key, value) VALUES (?, '1') "
        "ON CONFLICT(key) DO UPDATE SET value = '1'",
        (key,),
    )
    return True


def seed_all(session_id: str) -> None:
    now = db.now_iso()

    contacts = [
        ("Mama", "+256 772 555 001", "family", "Call on Sunday evenings."),
        ("Amina K.", "+256 772 555 014", "customer", "Bought a dress in November."),
        ("Mr. Ssemakula", "+256 701 555 082", "landlord", "Rent balance UGX 300,000."),
        ("Brian", "+256 782 555 119", "friend", "Runs sound for the Saturday gig."),
        ("Dr. Kigozi", "+256 700 555 233", "lecturer", "Supervises the final proposal."),
        ("Joel", "+256 759 555 407", "client", "Design client; deposit paid."),
    ]
    for name, phone, relationship, notes in contacts:
        db.execute(
            "INSERT INTO contacts (session_id, name, phone, relationship, notes) "
            "VALUES (?, ?, ?, ?, ?)",
            (session_id, name, phone, relationship, notes),
        )

    contact_ids = {
        row["name"]: row["id"]
        for row in db.fetchall(
            "SELECT id, name FROM contacts WHERE session_id = ?", (session_id,)
        )
    }

    inbox = [
        (
            "Amina K.",
            contact_ids["Amina K."],
            "+256 772 555 014",
            "sms",
            "Hi, is the denim jacket still available? Can I get it for 45k?",
            _minutes_ago(45),
            1,
        ),
        (
            "Mr. Ssemakula",
            contact_ids["Mr. Ssemakula"],
            "+256 701 555 082",
            "sms",
            "Please clear the remaining 300k by Friday or vacate. I have been patient.",
            _minutes_ago(120),
            1,
        ),
        (
            "Brian",
            contact_ids["Brian"],
            "+256 782 555 119",
            "whatsapp",
            "Are we still on for the gig Saturday? I can bring the speakers.",
            _minutes_ago(20 * 60),
            1,
        ),
        (
            "Dr. Kigozi",
            contact_ids["Dr. Kigozi"],
            "+256 700 555 233",
            "sms",
            "Your proposal is due Thursday. Use the template on Moodle.",
            _minutes_ago(27 * 60),
            0,
        ),
        (
            "MTN Mobile Money",
            None,
            None,
            "sms",
            "You have received UGX 30,000 from Joel for the design deposit. "
            "Your new balance is UGX 112,500.",
            _minutes_ago(2 * 24 * 60),
            0,
        ),
    ]
    for sender, contact_id, phone, channel, body, received_at, unread in inbox:
        db.execute(
            "INSERT INTO inbox "
            "(session_id, contact_id, sender, phone, channel, body, received_at, unread) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, contact_id, sender, phone, channel, body, received_at, unread),
        )

    notes = [
        (
            "Wholesaler order",
            "Order 20 more denim jackets from the wholesaler on Kikuubo Lane.",
        ),
        (
            "Moodle quiz",
            "The quiz closes Friday at 23:59. Finish it before the gig.",
        ),
    ]
    for title, body in notes:
        db.execute(
            "INSERT INTO notes (session_id, title, body, created_at) VALUES (?, ?, ?, ?)",
            (session_id, title, body, now),
        )

    db.execute(
        "INSERT INTO alarms (session_id, time, label, enabled, created_at) "
        "VALUES (?, ?, ?, 1, ?)",
        (session_id, "06:30", "Wake up", now),
    )

    events = [
        ("Proposal due", _next_weekday(3, 17, 0), 60),
        ("Client call with Joel", _next_weekday(4, 10, 0), 30),
    ]
    for title, start_at, duration in events:
        db.execute(
            "INSERT INTO events (session_id, title, start_at, duration_min, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (session_id, title, start_at, duration, now),
        )

    memories = [
        ("Joan is a final-year student at Makerere University.", "seed"),
        ("She sells thrift clothing on Instagram and WhatsApp.", "seed"),
        ("The denim jacket is listed at UGX 60,000.", "seed"),
        ("She prefers polite, warm replies.", "seed"),
        ("Her landlord is Mr. Ssemakula; the rent balance is UGX 300,000.", "seed"),
    ]
    for text, source in memories:
        db.execute(
            "INSERT INTO memories (session_id, text, source, created_at) "
            "VALUES (?, ?, ?, ?)",
            (session_id, text, source, now),
        )

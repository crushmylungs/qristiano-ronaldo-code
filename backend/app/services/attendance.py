import hmac
import time
from datetime import datetime, timezone

QR_SECONDS = 30


def timestamp(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def qr_token(secret: str, slot: int) -> str:
    return hmac.digest(bytes.fromhex(secret), str(slot).encode(), "sha256").hex()[:32]


def valid_qr(secret: str, token: str, now: int) -> bool:
    slot = now // QR_SECONDS
    return any(hmac.compare_digest(token, qr_token(secret, s)) for s in (slot, slot - 1))


def lesson_summary(lesson, now: int | None = None) -> dict:
    now = int(time.time()) if now is None else now
    return {
        "id": lesson["id"],
        "subject": lesson["subject"],
        "group": lesson["group_code"],
        "starts_at": timestamp(lesson["starts_at"]),
        "closes_at": timestamp(lesson["closes_at"]),
        "closed_at": timestamp(lesson["closed_at"]),
        "accepts_marks": lesson["closed_at"] is None and now < lesson["closes_at"],
    }


def attendance_rows(db, lesson_id: int):
    return db.execute(
        "SELECT * FROM attendance WHERE lesson_id = ? ORDER BY name, student_id", (lesson_id,)
    ).fetchall()

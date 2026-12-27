"""One log line per thing that happens to the rotation, in the API log.

Every route that starts a song or moves the turn calls `log_turn` after its
change is committed, so a night can be read back from app.log:

    Session BJWA: Jess starts 'Hey, Man'. Up next: Jess → Spencer
    Session BJWA: skip turn. Up next: Spencer → Jess

"Up next" is who the TV's handoff screen names, before and after.
"""

import logging
from typing import Optional

from sqlalchemy.orm import Session

from app.db.models import SessionPerformer

logger = logging.getLogger(__name__)


def _name(db: Session, performer_id: Optional[int]) -> str:
    if performer_id is None:
        return "nobody"
    performer = db.get(SessionPerformer, performer_id)
    return performer.name if performer is not None else f"#{performer_id}"


def log_turn(
    db: Session,
    session_id: str,
    what: str,
    before_id: Optional[int],
    after_id: Optional[int],
) -> None:
    """Log `what` happened, and who was up next before and after it."""
    before, after = _name(db, before_id), _name(db, after_id)
    up_next = after if before == after else f"{before} → {after}"
    logger.info("Session %s: %s. Up next: %s", session_id, what, up_next)


def up_next_id(db: Session, session_id: str) -> Optional[int]:
    """Who the handoff screen names right now."""
    # Imported here: turn_service is the module whose moves this logs.
    from app.services.turn_service import compute_turn

    performer = compute_turn(db, session_id).performer
    return performer.id if performer is not None else None

import uuid

import structlog
from procrastinate.exceptions import AlreadyEnqueued

from app.jobs import tasks

log = structlog.get_logger()


class EnqueueError(Exception):
    pass


async def enqueue_verification_email(user_id: uuid.UUID) -> None:
    try:
        await tasks.send_verification_email.configure(
            queueing_lock=f"verify-email:{user_id}"
        ).defer_async(user_id=str(user_id))
    except AlreadyEnqueued:
        log.info("verification_email_already_queued")  # the waiting job will send a fresh link
    except Exception as exc:
        log.exception("enqueue_failed", task="send_verification_email")
        raise EnqueueError from exc


async def enqueue_turn_followups(
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    user_message_id: uuid.UUID,
    assistant_message_id: uuid.UUID,
) -> None:
    """Memory extraction and summary for one answered question. Never fails the request."""
    ids = {"user_message_id": str(user_message_id), "assistant_message_id": str(assistant_message_id)}
    try:
        await tasks.extract_memories.configure(lock=f"memory:{user_id}").defer_async(
            user_id=str(user_id), **ids
        )
    except Exception:
        log.exception("enqueue_failed", task="extract_memories")
    try:
        await tasks.update_summary.configure(lock=f"summary:{conversation_id}").defer_async(
            conversation_id=str(conversation_id), **ids
        )
    except Exception:
        log.exception("enqueue_failed", task="update_summary")


async def enqueue_account_exists_email(user_id: uuid.UUID) -> None:
    """Never raises: a failure here must not change the signup response."""
    try:
        await tasks.send_account_exists_email.configure(
            queueing_lock=f"account-exists:{user_id}"
        ).defer_async(user_id=str(user_id))
    except AlreadyEnqueued:
        pass
    except Exception:
        log.exception("enqueue_failed", task="send_account_exists_email")


async def enqueue_password_reset_email(user_id: uuid.UUID) -> None:
    """Never raises: the forgot-password response must be the same for every email."""
    try:
        await tasks.send_password_reset_email.configure(
            queueing_lock=f"password-reset:{user_id}"
        ).defer_async(user_id=str(user_id))
    except AlreadyEnqueued:
        pass
    except Exception:
        log.exception("enqueue_failed", task="send_password_reset_email")


async def enqueue_password_changed_email(user_id: uuid.UUID) -> None:
    try:
        await tasks.send_password_changed_email.defer_async(user_id=str(user_id))
    except Exception:
        log.exception("enqueue_failed", task="send_password_changed_email")


async def enqueue_sign_in_code_email(user_id: uuid.UUID) -> None:
    """Never raises: the response must be the same for every email."""
    try:
        await tasks.send_sign_in_code_email.configure(
            queueing_lock=f"sign-in-code:{user_id}"
        ).defer_async(user_id=str(user_id))
    except AlreadyEnqueued:
        pass
    except Exception:
        log.exception("enqueue_failed", task="send_sign_in_code_email")

async def enqueue_account_deletion_code_email(user_id: uuid.UUID) -> None:
    """Raises EnqueueError: the signed-in user is told the code could not be sent."""
    try:
        await tasks.send_account_deletion_code_email.configure(
            queueing_lock=f"account-deletion-code:{user_id}"
        ).defer_async(user_id=str(user_id))
    except AlreadyEnqueued:
        pass  # the waiting job will send a fresh code
    except Exception as exc:
        log.exception("enqueue_failed", task="send_account_deletion_code_email")
        raise EnqueueError from exc

import uuid

import procrastinate
from procrastinate import builtin_tasks

from app.jobs.queue import queue

EMAIL_RETRY = procrastinate.RetryStrategy(max_attempts=5, exponential_wait=5)  # 5s, 25s, 125s, 625s
AI_RETRY = procrastinate.RetryStrategy(max_attempts=3, exponential_wait=10)  # 10s, 100s


@queue.task(name="send_verification_email", queue="email", retry=EMAIL_RETRY)
async def send_verification_email(user_id: str) -> None:
    from app.services.auth import deliver_verification_email

    await deliver_verification_email(uuid.UUID(user_id))


@queue.task(name="extract_memories", queue="ai", retry=AI_RETRY)
async def extract_memories(user_id: str, user_message_id: str, assistant_message_id: str) -> None:
    from app.memory.extract import extract_from_messages

    await extract_from_messages(
        uuid.UUID(user_id), uuid.UUID(user_message_id), uuid.UUID(assistant_message_id)
    )


@queue.task(name="update_summary", queue="ai", retry=AI_RETRY)
async def update_summary(conversation_id: str, user_message_id: str, assistant_message_id: str) -> None:
    from app.services.conversations import update_summary_from_messages

    await update_summary_from_messages(
        uuid.UUID(conversation_id), uuid.UUID(user_message_id), uuid.UUID(assistant_message_id)
    )


@queue.periodic(cron="17 3 * * *")
@queue.task(name="cleanup_expired_rows", queueing_lock="cleanup_expired_rows")
async def cleanup_expired_rows(timestamp: int) -> None:
    from app.services.maintenance import cleanup_expired_rows as run_cleanup

    await run_cleanup()


@queue.periodic(cron="47 3 * * *")
@queue.task(name="remove_old_jobs", queueing_lock="remove_old_jobs", pass_context=True)
async def remove_old_jobs(context: procrastinate.JobContext, timestamp: int) -> None:
    # Keeps failed jobs so they can be investigated; removes finished ones after 7 days.
    await builtin_tasks.remove_old_jobs(context, max_hours=168)

@queue.task(name="send_account_exists_email", queue="email", retry=EMAIL_RETRY)
async def send_account_exists_email(user_id: str) -> None:
    from app.services.auth import deliver_account_exists_email

    await deliver_account_exists_email(uuid.UUID(user_id))


@queue.task(name="send_password_reset_email", queue="email", retry=EMAIL_RETRY)
async def send_password_reset_email(user_id: str) -> None:
    from app.services.passwords import deliver_reset_email

    await deliver_reset_email(uuid.UUID(user_id))


@queue.task(name="send_password_changed_email", queue="email", retry=EMAIL_RETRY)
async def send_password_changed_email(user_id: str) -> None:
    from app.services.passwords import deliver_password_changed_email

    await deliver_password_changed_email(uuid.UUID(user_id))
@queue.task(name="send_sign_in_code_email", queue="email", retry=EMAIL_RETRY)
async def send_sign_in_code_email(user_id: str) -> None:
    from app.services.sign_in_codes import deliver_sign_in_code

    await deliver_sign_in_code(uuid.UUID(user_id))
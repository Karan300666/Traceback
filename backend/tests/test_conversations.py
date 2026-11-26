import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.agent.citations import AnswerCheck, SentenceCheck
from app.agent.evidence import Evidence
from app.agent.plan import RetrievalPlan, Route, SearchStep, Source, TimeRange
from app.db.models import Conversation, Message, MessageRole
from app.db.session import SessionLocal
from app.schemas.conversations import TurnMetadata
from app.services.conversations import make_title

MakeUser = Callable[[], Awaitable[uuid.UUID]]
SignIn = Callable[[uuid.UUID], None]

BASE_TIME = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _metadata() -> TurnMetadata:
    plan = RetrievalPlan(
        reasoning="Search email for the deadline.",
        route=Route.EXTERNAL,
        memory_query=None,
        steps=[
            SearchStep(
                source=Source.GMAIL,
                keywords=["Project X", "deadline"],
                status=None,
                person=None,
                time_range=TimeRange.LAST_7_DAYS,
            )
        ],
    )
    sources = [
        Evidence(
            ref="gmail:1",
            source=Source.GMAIL,
            title="Deadline moved",
            snippet="The deadline moved to Friday.",
            url="https://mail.google.com/mail/u/0/#all/1",
            author="a@example.invalid",
            timestamp=BASE_TIME,
            cite_id="GMAIL-1",
        )
    ]
    check = AnswerCheck(
        checked=True,
        sentences=[SentenceCheck(text="It moved to Friday. [GMAIL-1]", verified=True, issues=[])],
    )
    return TurnMetadata.build(plan, sources, check)


async def _conversation(
    user_id: uuid.UUID,
    *,
    title: str | None = "Test conversation",
    messages: int = 2,
    tie_at: int | None = None,
) -> tuple[uuid.UUID, list[uuid.UUID]]:
    """Creates a conversation with alternating user/assistant messages.

    Returns its id and the message ids in the order the API must return them. With
    `tie_at`, message `tie_at` gets the same created_at as the one before it.
    """
    async with SessionLocal() as session:
        conversation = Conversation(user_id=user_id, title=title)
        session.add(conversation)
        await session.flush()
        rows: list[Message] = []
        for i in range(messages):
            seconds = i - 1 if tie_at is not None and i >= tie_at else i
            is_user = i % 2 == 0
            rows.append(
                Message(
                    conversation_id=conversation.id,
                    role=MessageRole.USER if is_user else MessageRole.ASSISTANT,
                    content=f"message {i}",
                    meta=None if is_user else _metadata().to_json(),
                    created_at=BASE_TIME + timedelta(seconds=seconds),
                )
            )
        session.add_all(rows)
        await session.commit()
    ordered = sorted(rows, key=lambda m: (m.created_at, m.id))
    return conversation.id, [m.id for m in ordered]


async def _message_count(conversation_id: uuid.UUID) -> int:
    async with SessionLocal() as session:
        stmt = select(func.count()).where(Message.conversation_id == conversation_id)
        return int((await session.execute(stmt)).scalar_one())


# ---------- titles ----------


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("  What are the   blockers\non Project X?  ", "What are the blockers on Project X?"),
        ("a" * 200, "a" * 80),
        ("word " * 40, ("word " * 16).strip()),  # cut at 80, trailing space removed
        ("   \n\t ", None),
    ],
)
def test_make_title(question: str, expected: str | None) -> None:
    title = make_title(question)
    assert title == expected
    assert title is None or len(title) <= 80


# ---------- auth and ownership ----------


async def test_requires_authentication(client: httpx.AsyncClient) -> None:
    conversation_id = uuid.uuid4()
    assert (await client.get("/conversations")).status_code == 401
    assert (await client.get(f"/conversations/{conversation_id}/messages")).status_code == 401
    assert (await client.delete(f"/conversations/{conversation_id}")).status_code == 401


async def test_other_users_conversation_is_404_on_read(
    client: httpx.AsyncClient, make_user: MakeUser, sign_in: SignIn
) -> None:
    owner, stranger = await make_user(), await make_user()
    conversation_id, _ = await _conversation(owner)

    sign_in(stranger)
    response = await client.get(f"/conversations/{conversation_id}/messages")
    assert response.status_code == 404
    assert response.json() == {"detail": "Conversation not found"}

    listed = (await client.get("/conversations")).json()
    assert listed["items"] == []

    sign_in(owner)
    assert (await client.get(f"/conversations/{conversation_id}/messages")).status_code == 200


async def test_other_users_conversation_is_404_on_delete(
    client: httpx.AsyncClient, make_user: MakeUser, sign_in: SignIn
) -> None:
    owner, stranger = await make_user(), await make_user()
    conversation_id, message_ids = await _conversation(owner)

    sign_in(stranger)
    response = await client.delete(f"/conversations/{conversation_id}")
    assert response.status_code == 404

    # Nothing of the owner's was touched.
    assert await _message_count(conversation_id) == len(message_ids)
    sign_in(owner)
    page = (await client.get(f"/conversations/{conversation_id}/messages")).json()
    assert [uuid.UUID(m["id"]) for m in page["items"]] == message_ids


async def test_unknown_conversation_is_404(
    client: httpx.AsyncClient, make_user: MakeUser, sign_in: SignIn
) -> None:
    sign_in(await make_user())
    missing = uuid.uuid4()
    assert (await client.get(f"/conversations/{missing}/messages")).status_code == 404
    assert (await client.delete(f"/conversations/{missing}")).status_code == 404


# ---------- deleting ----------


async def test_owner_deletes_conversation_and_messages(
    client: httpx.AsyncClient, make_user: MakeUser, sign_in: SignIn
) -> None:
    owner = await make_user()
    conversation_id, _ = await _conversation(owner, messages=4)
    sign_in(owner)

    response = await client.delete(f"/conversations/{conversation_id}")
    assert response.status_code == 204
    assert response.content == b""

    assert await _message_count(conversation_id) == 0
    assert (await client.get(f"/conversations/{conversation_id}/messages")).status_code == 404
    assert (await client.delete(f"/conversations/{conversation_id}")).status_code == 404


# ---------- message pagination ----------


@pytest.mark.parametrize("limit", [1, 2, 3, 7, 100])
async def test_pagination_returns_every_message_exactly_once(
    client: httpx.AsyncClient, make_user: MakeUser, sign_in: SignIn, limit: int
) -> None:
    owner = await make_user()
    # Messages 2 and 3 share a timestamp, so the id tie-breaker is exercised.
    conversation_id, expected = await _conversation(owner, messages=7, tie_at=3)
    sign_in(owner)

    seen: list[uuid.UUID] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, str | int] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        response = await client.get(f"/conversations/{conversation_id}/messages", params=params)
        assert response.status_code == 200
        body = response.json()
        assert len(body["items"]) <= limit
        seen.extend(uuid.UUID(m["id"]) for m in body["items"])
        pages += 1
        cursor = body["next_cursor"]
        if cursor is None:
            break
        assert pages <= len(expected), "pagination did not terminate"

    assert seen == expected  # every message, exactly once, oldest first
    assert len(set(seen)) == len(seen)


async def test_invalid_cursor_is_400(
    client: httpx.AsyncClient, make_user: MakeUser, sign_in: SignIn
) -> None:
    owner = await make_user()
    conversation_id, _ = await _conversation(owner)
    sign_in(owner)
    for bad in ("not-a-cursor", "eyJ0IjogIm5vcGUifQ=="):
        response = await client.get(
            f"/conversations/{conversation_id}/messages", params={"cursor": bad}
        )
        assert response.status_code == 400
    assert (await client.get("/conversations", params={"cursor": "nope"})).status_code == 400


# ---------- response shape ----------


async def test_messages_have_metadata_only_for_assistant(
    client: httpx.AsyncClient, make_user: MakeUser, sign_in: SignIn
) -> None:
    owner = await make_user()
    conversation_id, _ = await _conversation(owner, messages=2)
    sign_in(owner)

    items = (await client.get(f"/conversations/{conversation_id}/messages")).json()["items"]
    user_msg, assistant_msg = items
    assert set(user_msg) == {"id", "role", "content", "created_at", "metadata"}
    assert user_msg["role"] == "user"
    assert user_msg["metadata"] is None

    assert assistant_msg["role"] == "assistant"
    meta = assistant_msg["metadata"]
    assert set(meta) == {"route", "plan", "sources", "check"}
    assert meta["route"] == "external"
    assert set(meta["plan"]) == {"route", "reasoning", "steps"}
    assert meta["plan"]["steps"][0] == {
        "source": "gmail",
        "keywords": ["Project X", "deadline"],
        "status": None,
        "person": None,
        "time_range": "last_7_days",
    }
    assert meta["sources"][0]["cite_id"] == "GMAIL-1"
    assert meta["check"]["sentences"][0]["verified"] is True


async def test_list_conversations_includes_title(
    client: httpx.AsyncClient, make_user: MakeUser, sign_in: SignIn
) -> None:
    owner = await make_user()
    titled, _ = await _conversation(owner, title="Blockers on Project X")
    untitled, _ = await _conversation(owner, title=None, messages=0)
    sign_in(owner)

    body = (await client.get("/conversations")).json()
    titles = {uuid.UUID(c["id"]): c["title"] for c in body["items"]}
    assert titles == {titled: "Blockers on Project X", untitled: None}
    assert set(body["items"][0]) == {"id", "title", "summary", "created_at", "updated_at"}

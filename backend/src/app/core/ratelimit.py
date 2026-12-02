import hashlib
import ipaddress
import math
import secrets
import time
from dataclasses import dataclass

import structlog
from fastapi import HTTPException, Request, status
from redis.exceptions import RedisError

from app.core.redis import get_redis as _redis

log = structlog.get_logger()


@dataclass(frozen=True)
class Rule:
    name: str
    limit: int
    window_seconds: int
    # Auth rules fail closed: if Redis is down, refuse rather than allow unlimited attempts.
    fail_open: bool = True


# Chat, per user
CHAT_PER_MINUTE = Rule("chat_minute", 5, 60)
CHAT_PER_DAY = Rule("chat_day", 100, 86_400)
# Memory deletes, per user
MEMORY_DELETE = Rule("memory_delete", 10, 60)
# Signup
SIGNUP_IP = Rule("signup_ip", 3, 3_600, fail_open=False)
SIGNUP_EMAIL = Rule("signup_email", 3, 3_600, fail_open=False)
# Failed logins
LOGIN_FAIL_ACCOUNT = Rule("login_fail_account", 5, 900, fail_open=False)
LOGIN_FAIL_IP = Rule("login_fail_ip", 20, 900, fail_open=False)
# Email verification attempts
VERIFY_IP = Rule("verify_ip", 10, 3_600, fail_open=False)
VERIFY_TOKEN = Rule("verify_token", 5, 3_600, fail_open=False)
# Resending the verification email
RESEND_EMAIL = Rule("resend_email", 1, 60, fail_open=False)
RESEND_IP = Rule("resend_ip", 5, 3_600, fail_open=False)
# Session upkeep
REFRESH_IP = Rule("refresh_ip", 30, 60)
LOGOUT_IP = Rule("logout_ip", 30, 60)
WS_TICKET = Rule("ws_ticket", 20, 60)
VERIFY_CODE_EMAIL = Rule("verify_code_email", 10, 3_600, fail_open=False)
# Password reset and account security
RESET_REQUEST_IP = Rule("reset_request_ip", 10, 3_600, fail_open=False)
RESET_REQUEST_EMAIL = Rule("reset_request_email", 3, 3_600, fail_open=False)
RESET_IP = Rule("reset_ip", 10, 3_600, fail_open=False)
RESET_TOKEN = Rule("reset_token", 5, 3_600, fail_open=False)
PASSWORD_CHANGE_FAIL = Rule("password_change_fail", 5, 900, fail_open=False)
ACCOUNT_SECURITY = Rule("account_security", 10, 3_600)
# Google and email-code sign-in
GOOGLE_IP = Rule("google_ip", 20, 600, fail_open=False)
SIGNIN_CODE_REQUEST_IP = Rule("signin_code_request_ip", 10, 3_600, fail_open=False)
SIGNIN_CODE_REQUEST_EMAIL = Rule("signin_code_request_email", 5, 3_600, fail_open=False)
SIGNIN_CODE_VERIFY_IP = Rule("signin_code_verify_ip", 20, 3_600, fail_open=False)
SIGNIN_CODE_VERIFY_EMAIL = Rule("signin_code_verify_email", 10, 3_600, fail_open=False)
CONNECT = Rule("connect", 20, 3_600)
# Account deletion, per user
DELETION_CODE_REQUEST = Rule("deletion_code_request", 5, 3_600, fail_open=False)
ACCOUNT_DELETE_FAIL = Rule("account_delete_fail", 5, 900, fail_open=False)

@dataclass(frozen=True)
class Verdict:
    allowed: bool
    retry_after: int
    degraded: bool = False  # Redis could not be reached


_CONSUME_SCRIPT = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1] - ARGV[2])
local count = redis.call('ZCARD', KEYS[1])
if count >= tonumber(ARGV[3]) then
  local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  local retry = 0
  if oldest[2] then
    retry = math.max(tonumber(oldest[2]) + tonumber(ARGV[2]) - tonumber(ARGV[1]), 0)
  end
  return {0, retry}
end
redis.call('ZADD', KEYS[1], ARGV[1], ARGV[4])
redis.call('PEXPIRE', KEYS[1], ARGV[2])
return {1, 0}
"""

_PEEK_SCRIPT = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1] - ARGV[2])
local count = redis.call('ZCARD', KEYS[1])
if count >= tonumber(ARGV[3]) then
  local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  local retry = 0
  if oldest[2] then
    retry = math.max(tonumber(oldest[2]) + tonumber(ARGV[2]) - tonumber(ARGV[1]), 0)
  end
  return {0, retry}
end
return {1, 0}
"""

_RESET_SCRIPT = """
return redis.call('DEL', KEYS[1])
"""


async def _run(script: str, rule: Rule, identifier: str, *, consume: bool) -> Verdict:
    now = int(time.time() * 1000)
    args: list[str | int] = [now, rule.window_seconds * 1000, rule.limit]
    if consume:
        args.append(f"{now}-{secrets.token_hex(4)}")
    try:
        allowed, retry_ms = await _redis().eval(script, 1, _key(rule, identifier), *args)
    except (RedisError, OSError):
        log.error("rate_limit_unavailable", rule=rule.name, fail_open=rule.fail_open)
        return Verdict(allowed=rule.fail_open, retry_after=0, degraded=True)
    return Verdict(allowed=bool(allowed), retry_after=math.ceil(int(retry_ms) / 1000))


def _unavailable() -> HTTPException:
    return HTTPException(
        status.HTTP_503_SERVICE_UNAVAILABLE, "Temporarily unavailable. Please try again shortly."
    )


def _reject(rule: Rule, verdict: Verdict) -> HTTPException:
    if verdict.degraded:
        return _unavailable()
    log.warning("rate_limited", rule=rule.name)
    return _too_many(verdict.retry_after)


async def enforce(*checks: tuple[Rule, str]) -> None:
    """Count this request against every rule. Raise at the first rule that refuses it."""
    for rule, identifier in checks:
        verdict = await consume(rule, identifier)
        if not verdict.allowed:
            raise _reject(rule, verdict)


async def enforce_peek(*checks: tuple[Rule, str]) -> None:
    """Raise if any rule refuses, without counting this request."""
    for rule, identifier in checks:
        verdict = await peek(rule, identifier)
        if not verdict.allowed:
            raise _reject(rule, verdict)


def _key(rule: Rule, identifier: str) -> str:
    digest = hashlib.sha256(identifier.encode("utf-8")).hexdigest()
    return f"rate_limit:{rule.name}:{digest}"


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        candidate = forwarded.split(",", 1)[0].strip()
        try:
            ipaddress.ip_address(candidate)
            return candidate
        except ValueError:
            pass

    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def consume(rule: Rule, identifier: str) -> Verdict:
    """Atomically count one request against a sliding Redis window."""
    return await _run(_CONSUME_SCRIPT, rule, identifier, consume=True)


async def peek(rule: Rule, identifier: str) -> Verdict:
    """Check whether a request is allowed without counting it."""
    return await _run(_PEEK_SCRIPT, rule, identifier, consume=False)


async def reset(rule: Rule, identifier: str) -> None:
    """Clear rate-limit history for an identifier."""
    try:
        await _redis().eval(_RESET_SCRIPT, 1, _key(rule, identifier))
    except (RedisError, OSError):
        log.error("rate_limit_reset_failed", rule=rule.name)


def _too_many(retry_after: int) -> HTTPException:
    retry_after = max(1, retry_after)
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        "Too many requests. Please try again later.",
        headers={"Retry-After": str(retry_after)},
    )
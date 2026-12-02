from dataclasses import dataclass
from html import escape


@dataclass(frozen=True)
class EmailContent:
    subject: str
    html: str
    text: str


def _layout(preheader: str, content: str) -> str:
    return f"""<!doctype html>
<html><body style="margin:0;background:#f6f4ef;font-family:Inter,Arial,sans-serif;color:#18181b">
<span style="display:none;max-height:0;overflow:hidden">{escape(preheader)}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:32px 16px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:480px;background:#ffffff;border:1px solid #e4e1d8;border-radius:16px">
<tr><td style="padding:32px">
<p style="margin:0 0 24px;font-size:18px;font-weight:600">Traceback</p>
{content}
</td></tr></table>
</td></tr></table>
</body></html>"""


def _button(url: str, label: str) -> str:
    return (
        f'<a href="{escape(url)}" style="display:inline-block;background:#18181b;color:#f4f4f5;'
        f'text-decoration:none;padding:12px 20px;border-radius:10px;font-weight:600">{escape(label)}</a>'
    )


def verification_email(name: str, link: str, code: str, ttl_minutes: int) -> EmailContent:
    content = f"""
<p style="margin:0 0 16px">Hi {escape(name)},</p>
<p style="margin:0 0 8px">Enter this code to verify your email:</p>
<p style="margin:0 0 24px;font-size:32px;font-weight:700;letter-spacing:8px">{escape(code)}</p>
<p style="margin:0 0 16px">Or open this button on the device you want to use:</p>
<p style="margin:0 0 24px">{_button(link, "Verify my email")}</p>
<p style="margin:0;color:#6b6a70;font-size:14px">The code and button expire in {ttl_minutes} minutes and work once.
If you did not sign up, you can ignore this email.</p>"""
    text = (
        f"Hi {name},\n\nYour Traceback verification code is {code}\n\n"
        f"Or open this link: {link}\n\n"
        f"It expires in {ttl_minutes} minutes and works once. If you did not sign up, ignore this email.\n"
    )
    return EmailContent(
        subject=f"{code} is your Traceback verification code",
        html=_layout(f"Your code is {code}", content),
        text=text,
    )


def account_exists_email(name: str, login_url: str, reset_url: str) -> EmailContent:
    content = f"""
<p style="margin:0 0 16px">Hi {escape(name)},</p>
<p style="margin:0 0 16px">Someone tried to create a Traceback account with this email address.
You already have an account, so nothing was changed.</p>
<p style="margin:0 0 16px">{_button(login_url, "Log in")}</p>
<p style="margin:0 0 24px">Forgot your password? <a href="{escape(reset_url)}">Reset it here</a>.</p>
<p style="margin:0;color:#6b6a70;font-size:14px">If this was not you, you can ignore this email. Your account is safe.</p>"""
    text = (
        f"Hi {name},\n\nSomeone tried to create a Traceback account with this email address. "
        f"You already have an account, so nothing was changed.\n\nLog in: {login_url}\n"
        f"Forgot your password? {reset_url}\n\nIf this was not you, ignore this email. Your account is safe.\n"
    )
    return EmailContent("You already have a Traceback account", _layout("You already have an account", content), text)


def password_reset_email(name: str, link: str, ttl_minutes: int) -> EmailContent:
    content = f"""
<p style="margin:0 0 16px">Hi {escape(name)},</p>
<p style="margin:0 0 24px">We received a request to reset your Traceback password.</p>
<p style="margin:0 0 24px">{_button(link, "Reset password")}</p>
<p style="margin:0;color:#6b6a70;font-size:14px">This link expires in {ttl_minutes} minutes and works once.
If you did not ask for this, ignore this email. Your password will not change.</p>"""
    text = (
        f"Hi {name},\n\nReset your Traceback password: {link}\n\n"
        f"This link expires in {ttl_minutes} minutes and works once. "
        "If you did not ask for this, ignore this email. Your password will not change.\n"
    )
    return EmailContent("Reset your Traceback password", _layout("Reset your password", content), text)


def password_changed_email(name: str, reset_url: str) -> EmailContent:
    content = f"""
<p style="margin:0 0 16px">Hi {escape(name)},</p>
<p style="margin:0 0 16px">Your Traceback password was just changed, and your other devices were signed out.</p>
<p style="margin:0 0 24px">If this was you, there is nothing else to do. If it was not, reset your password now.</p>
<p style="margin:0">{_button(reset_url, "Reset password")}</p>"""
    text = (
        f"Hi {name},\n\nYour Traceback password was just changed, and your other devices were signed out.\n\n"
        f"If this was not you, reset your password now: {reset_url}\n"
    )
    return EmailContent("Your Traceback password was changed", _layout("Your password was changed", content), text)


def sign_in_code_email(name: str, code: str, ttl_minutes: int) -> EmailContent:
    content = f"""
<p style="margin:0 0 16px">Hi {escape(name)},</p>
<p style="margin:0 0 8px">Use this code to sign in to Traceback:</p>
<p style="margin:0 0 24px;font-size:32px;font-weight:700;letter-spacing:8px">{escape(code)}</p>
<p style="margin:0;color:#6b6a70;font-size:14px">It expires in {ttl_minutes} minutes and works once.
If you did not try to sign in, ignore this email. Nobody can sign in without this code.</p>"""
    text = (
        f"Hi {name},\n\nYour Traceback sign-in code is {code}\n\n"
        f"It expires in {ttl_minutes} minutes and works once. If you did not try to sign in, ignore this email.\n"
    )
    return EmailContent(f"{code} is your Traceback sign-in code", _layout(f"Your code is {code}", content), text)


def account_deletion_code_email(name: str, code: str, ttl_minutes: int) -> EmailContent:
    content = f"""
<p style="margin:0 0 16px">Hi {escape(name)},</p>
<p style="margin:0 0 8px">Enter this code to confirm that you want to delete your Traceback account:</p>
<p style="margin:0 0 24px;font-size:32px;font-weight:700;letter-spacing:8px">{escape(code)}</p>
<p style="margin:0;color:#6b6a70;font-size:14px">It expires in {ttl_minutes} minutes and works once.
If you did not ask to delete your account, ignore this email: nothing happens without this code.
Someone may be signed in to your account, so consider logging out of all devices in Settings.</p>"""
    text = (
        f"Hi {name},\n\nYour code to confirm deleting your Traceback account is {code}\n\n"
        f"It expires in {ttl_minutes} minutes and works once. If you did not ask to delete your account, "
        "ignore this email: nothing happens without this code. Someone may be signed in to your account, "
        "so consider logging out of all devices in Settings.\n"
    )
    return EmailContent(
        f"{code} is your Traceback account deletion code",
        _layout(f"Your code is {code}", content),
        text,
    )


def account_deleted_email(name: str, deleted_at: str, signup_url: str, jira_apps_url: str | None) -> EmailContent:
    jira_html = (
        f'<p style="margin:0 0 16px">Atlassian offers no way for apps to remove their own access to Jira, so '
        f'remove Traceback from your <a href="{escape(jira_apps_url)}">Atlassian connected apps</a>.</p>'
        if jira_apps_url
        else ""
    )
    jira_text = (
        "Atlassian offers no way for apps to remove their own access to Jira, so remove Traceback "
        f"from your Atlassian connected apps: {jira_apps_url}\n\n"
        if jira_apps_url
        else ""
    )
    content = f"""
<p style="margin:0 0 16px">Hi {escape(name)},</p>
<p style="margin:0 0 16px">Your Traceback account was deleted on {escape(deleted_at)}.</p>
<p style="margin:0 0 16px">Your conversations, memories and sign-in sessions were removed, along with any
connections to Gmail, Notion and Jira (we asked Google and Notion to revoke Traceback's access). This cannot be undone.</p>
{jira_html}<p style="margin:0 0 16px">You can create a new account at any time.</p>
<p style="margin:0 0 24px">{_button(signup_url, "Create a new account")}</p>
<p style="margin:0;color:#6b6a70;font-size:14px"><strong>Was this not you?</strong> Someone could sign in to your
account, so your password or your email account may be compromised. Change the password of this email account
(and of your Google account, if you signed in with Google), and check which devices are signed in to it.
Your Traceback data cannot be recovered.</p>"""
    text = (
        f"Hi {name},\n\nYour Traceback account was deleted on {deleted_at}.\n\n"
        "Your conversations, memories and sign-in sessions were removed, along with any connections to Gmail, "
        "Notion and Jira (we asked Google and Notion to revoke Traceback's access). This cannot be undone.\n\n"
        f"{jira_text}"
        f"You can create a new account at any time: {signup_url}\n\n"
        "Was this not you? Someone could sign in to your account, so your password or your email account may be "
        "compromised. Change the password of this email account (and of your Google account, if you signed in "
        "with Google), and check which devices are signed in to it. Your Traceback data cannot be recovered.\n"
    )
    return EmailContent(
        "Your Traceback account was deleted", _layout("Your Traceback account was deleted", content), text
    )

"""Operator configuration for the shared-platform calling service.

Read from the environment on each access so a restart is the only step needed
to change a value. No value here is ever returned to a tenant.
"""

import os
from dataclasses import dataclass


def _csv(name: str) -> tuple[str, ...]:
    return tuple(v.strip() for v in os.getenv(name, "").split(",") if v.strip())


@dataclass(frozen=True)
class PlatformSettings:
    enabled: bool
    twilio_account_sid: str
    twilio_auth_token: str
    # Phone numbers owned by the platform Twilio account that the operator may
    # give to an account for inbound calls. A number is never shared.
    number_pool: tuple[str, ...]
    openai_api_key: str
    deepgram_api_key: str
    # Optional. When set, speech uses xAI (Grok) voices; otherwise Deepgram.
    xai_api_key: str
    # OpenAI chat model that holds the conversation on every account.
    llm_model: str
    tts_voice: str
    stt_model: str
    # How many caller ID verification calls one account may start in 24 hours.
    # Each attempt makes Twilio phone the number the user typed.
    caller_id_daily_attempts: int
    free_seconds: int
    billing_url: str
    # The page of the web site where a person signs in with their phone and
    # connects an assistant to their account. The consent page sends the
    # browser there, and "Allow" with no sign-in is refused. Empty: each
    # "Allow" makes a new account with no phone.
    account_consent_url: str
    # Where this service asks the billing system for a minute pack, and the
    # secret that signs the request. Empty: no request is sent.
    billing_webhook_url: str
    billing_webhook_secret: str
    sms_from: str
    # A phone number of the main Twilio account that phones a user to bring
    # them into their own call. Not a pool number: a pool number moves to an
    # account's subaccount. Empty: the agent cannot bring the user in.
    conference_from: str
    otp_daily_per_number: int
    otp_hourly_per_address: int
    otp_exempt_numbers: tuple[str, ...]
    oauth_daily_per_address: int
    oauth_hourly_total: int
    oauth_unverified_hours: float
    # The words of a call are deleted when the call is this old.
    transcript_days: float
    # Version 1 sells outbound calls only. When true, the MCP server also
    # shows the tools and the fields for inbound calls.
    inbound_tools: bool
    max_call_seconds: int
    # The longest call when a part of it was on hold. Hold time does not
    # count for ``max_call_seconds``.
    max_call_seconds_with_hold: int
    daily_call_limit: int
    # E.164 prefixes users may dial, e.g. "+1". Empty means no restriction.
    allowed_prefixes: tuple[str, ...]
    # When set, only these exact numbers (plus the platform's own pool) can be
    # dialled. Used before public launch to keep calls to approved test lines.
    destination_allowlist: tuple[str, ...]
    public_mcp_url: str
    # Shared secret for the operator endpoints. Empty closes them.
    operator_token: str

    @property
    def missing(self) -> list[str]:
        required = {
            "PLATFORM_TWILIO_ACCOUNT_SID": self.twilio_account_sid,
            "PLATFORM_TWILIO_AUTH_TOKEN": self.twilio_auth_token,
            "PLATFORM_OPENAI_API_KEY": self.openai_api_key,
            "PLATFORM_DEEPGRAM_API_KEY": self.deepgram_api_key,
        }
        return [name for name, value in required.items() if not value]


def get_platform_settings() -> PlatformSettings:
    from api.constants import BACKEND_API_ENDPOINT

    return PlatformSettings(
        enabled=os.getenv("PLATFORM_MODE", "false").lower() == "true",
        twilio_account_sid=os.getenv("PLATFORM_TWILIO_ACCOUNT_SID", ""),
        twilio_auth_token=os.getenv("PLATFORM_TWILIO_AUTH_TOKEN", ""),
        number_pool=_csv("PLATFORM_TWILIO_NUMBER_POOL"),
        openai_api_key=os.getenv("PLATFORM_OPENAI_API_KEY", ""),
        deepgram_api_key=os.getenv("PLATFORM_DEEPGRAM_API_KEY", ""),
        xai_api_key=os.getenv("PLATFORM_XAI_API_KEY", ""),
        llm_model=os.getenv("PLATFORM_LLM_MODEL", "") or "gpt-4.1",
        tts_voice=os.getenv("PLATFORM_TTS_VOICE", ""),
        stt_model=os.getenv("PLATFORM_STT_MODEL", "flux-general-multi"),
        caller_id_daily_attempts=int(
            os.getenv("PLATFORM_CALLER_ID_DAILY_ATTEMPTS", "3")
        ),
        free_seconds=int(os.getenv("PLATFORM_FREE_SECONDS", "600")),
        billing_url=os.getenv("PLATFORM_BILLING_URL", ""),
        account_consent_url=os.getenv("PLATFORM_ACCOUNT_CONSENT_URL", ""),
        billing_webhook_url=os.getenv("PLATFORM_BILLING_WEBHOOK_URL", ""),
        billing_webhook_secret=os.getenv("PLATFORM_BILLING_WEBHOOK_SECRET", ""),
        sms_from=os.getenv("PLATFORM_SMS_FROM", ""),
        conference_from=os.getenv("PLATFORM_CONFERENCE_FROM", "").strip(),
        otp_daily_per_number=int(os.getenv("PLATFORM_OTP_DAILY_PER_NUMBER", "6")),
        otp_hourly_per_address=int(os.getenv("PLATFORM_OTP_HOURLY_PER_ADDRESS", "20")),
        otp_exempt_numbers=_csv("PLATFORM_OTP_EXEMPT_NUMBERS"),
        oauth_daily_per_address=int(os.getenv("PLATFORM_OAUTH_DAILY_PER_ADDRESS", "5")),
        oauth_hourly_total=int(os.getenv("PLATFORM_OAUTH_HOURLY_TOTAL", "60")),
        oauth_unverified_hours=float(
            os.getenv("PLATFORM_OAUTH_UNVERIFIED_HOURS", "24")
        ),
        transcript_days=float(os.getenv("PLATFORM_TRANSCRIPT_DAYS", "30")),
        inbound_tools=os.getenv("PLATFORM_INBOUND_TOOLS", "false").lower() == "true",
        max_call_seconds=int(os.getenv("PLATFORM_MAX_CALL_SECONDS", "600")),
        max_call_seconds_with_hold=int(
            os.getenv("PLATFORM_MAX_CALL_SECONDS_WITH_HOLD", "1800")
        ),
        daily_call_limit=int(os.getenv("PLATFORM_DAILY_CALL_LIMIT", "20")),
        allowed_prefixes=_csv("PLATFORM_ALLOWED_PREFIXES"),
        destination_allowlist=_csv("PLATFORM_DESTINATION_ALLOWLIST"),
        public_mcp_url=os.getenv("PLATFORM_PUBLIC_MCP_URL")
        or f"{BACKEND_API_ENDPOINT.rstrip('/')}/mcp",
        operator_token=os.getenv("PLATFORM_OPERATOR_TOKEN", ""),
    )

"""Official Python client for the DiOTP OTP API.

Send one-time passwords by SMS or WhatsApp and verify them::

    from diotp import DiOTP

    client = DiOTP()  # reads DIOTP_API_KEY
    otp = client.send_otp("9876543210")
    client.verify_otp(otp.request_id, "482913")

Docs: https://diotp.diorbit.com/docs
"""

from ._client import DEFAULT_BASE_URL, AsyncDiOTP, Channel, DiOTP
from ._version import __version__
from .errors import (
    AuthenticationError,
    ConfigurationError,
    ConflictError,
    DiOTPError,
    ExpiredError,
    InsufficientBalanceError,
    InvalidCodeError,
    NetworkError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    ServerError,
    TrialError,
    ValidationError,
    WebhookSignatureError,
)
from .models import (
    Account,
    AccountClient,
    AccountKey,
    SendResult,
    Usage,
    VerifyResult,
    WebhookEvent,
)
from .webhooks import compute_signature, verify_webhook, verify_webhook_headers

__all__ = [
    "DEFAULT_BASE_URL",
    "Account",
    "AccountClient",
    "AccountKey",
    "AsyncDiOTP",
    "AuthenticationError",
    "Channel",
    "ConfigurationError",
    "ConflictError",
    "DiOTP",
    "DiOTPError",
    "ExpiredError",
    "InsufficientBalanceError",
    "InvalidCodeError",
    "NetworkError",
    "NotFoundError",
    "PermissionDeniedError",
    "RateLimitError",
    "SendResult",
    "ServerError",
    "TrialError",
    "Usage",
    "ValidationError",
    "VerifyResult",
    "WebhookEvent",
    "WebhookSignatureError",
    "__version__",
    "compute_signature",
    "verify_webhook",
    "verify_webhook_headers",
]

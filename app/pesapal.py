import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import current_app
from app.url_validation import is_public_url


class PesapalError(Exception):
    def __init__(self, message, *, uncertain=False):
        super().__init__(message)
        self.uncertain = uncertain


def _base_url():
    environment = current_app.config.get("PESAPAL_ENV", "sandbox").lower()
    if environment == "sandbox":
        return "https://cybqa.pesapal.com/pesapalv3"
    if environment == "production":
        return "https://pay.pesapal.com/v3"
    raise PesapalError("PESAPAL_ENV must be sandbox or production.")


def is_configured():
    try:
        public_base_url = current_app.config.get("PUBLIC_BASE_URL", "")
        return bool(
            current_app.config.get("PESAPAL_CONSUMER_KEY")
            and current_app.config.get("PESAPAL_CONSUMER_SECRET")
            and current_app.config.get("PESAPAL_IPN_ID")
            and is_public_url(public_base_url, https_only=True)
            and current_app.config.get("PESAPAL_ENV", "sandbox").lower()
            in {"sandbox", "production"}
        )
    except (AttributeError, ValueError):
        return False


def _decode(response):
    try:
        data = json.loads(response.read().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PesapalError("Pesapal returned an invalid response.", uncertain=True) from error
    if not isinstance(data, dict):
        raise PesapalError("Pesapal returned an invalid response.", uncertain=True)
    if data.get("status") == "500" or data.get("error"):
        error = data.get("error")
        message = error.get("message") if isinstance(error, dict) else None
        raise PesapalError(message or data.get("message") or "Pesapal rejected the request.")
    return data


def _send(method, endpoint, token=None, payload=None):
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(
        f"{_base_url()}{endpoint}", data=body, headers=headers, method=method
    )
    try:
        with urlopen(request, timeout=20) as response:
            return _decode(response)
    except HTTPError as error:
        if error.code in {401, 403}:
            raise PesapalError("Pesapal credentials were rejected.") from error
        raise PesapalError(
            f"Pesapal returned HTTP {error.code}.", uncertain=error.code >= 500
        ) from error
    except (URLError, TimeoutError) as error:
        raise PesapalError(
            "Pesapal did not confirm whether it received the request.", uncertain=True
        ) from error


def _access_token():
    data = _send(
        "POST",
        "/api/Auth/RequestToken",
        payload={
            "consumer_key": current_app.config["PESAPAL_CONSUMER_KEY"],
            "consumer_secret": current_app.config["PESAPAL_CONSUMER_SECRET"],
        },
    )
    token = data.get("token")
    if not token:
        raise PesapalError("Pesapal did not return an access token.")
    return token


def submit_order(payment, event, attendee, callback_url):
    token = _access_token()
    name_parts = (attendee.name or "EventHub attendee").split(maxsplit=1)
    order_id = payment.merchant_request_id or f"EVENTHUB-{payment.id}"
    billing_address = {
        "email_address": attendee.email,
        "country_code": "KE",
        "first_name": name_parts[0][:50],
        "last_name": name_parts[1][:50] if len(name_parts) > 1 else "Attendee",
    }
    if payment.phone_number:
        billing_address["phone_number"] = payment.phone_number
    payload = {
        "id": order_id,
        "currency": "KES",
        "amount": payment.amount_kes,
        "description": f"{payment.quantity} ticket(s): {event.name}"[:100],
        "callback_url": callback_url,
        "notification_id": current_app.config["PESAPAL_IPN_ID"],
        "billing_address": billing_address,
    }
    data = _send(
        "POST", "/api/Transactions/SubmitOrderRequest", token, payload
    )
    if not data.get("order_tracking_id") or not data.get("redirect_url"):
        raise PesapalError("Pesapal did not return a checkout link.", uncertain=True)
    if not data["redirect_url"].startswith("https://"):
        raise PesapalError("Pesapal returned an invalid checkout link.")
    return data


def get_transaction_status(order_tracking_id):
    token = _access_token()
    return _send(
        "GET",
        "/api/Transactions/GetTransactionStatus?"
        + urlencode({"orderTrackingId": order_tracking_id}),
        token,
    )


def register_ipn(url):
    token = _access_token()
    return _send(
        "POST",
        "/api/URLSetup/RegisterIPN",
        token,
        {"url": url, "ipn_notification_type": "GET"},
    )

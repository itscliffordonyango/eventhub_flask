import base64
import json
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from flask import current_app
from app.url_validation import is_public_url


class MpesaError(Exception):
    def __init__(self, message, *, uncertain=False):
        super().__init__(message)
        self.uncertain = uncertain


def is_configured():
    configured = all(
        current_app.config.get(key)
        for key in (
            "MPESA_CONSUMER_KEY",
            "MPESA_CONSUMER_SECRET",
            "MPESA_SHORTCODE",
            "MPESA_PASSKEY",
            "MPESA_CALLBACK_URL",
            "MPESA_CALLBACK_TOKEN",
        )
    )
    if not configured:
        return False
    environment = current_app.config.get("MPESA_ENV", "sandbox").lower()
    if environment not in {"sandbox", "production"}:
        return False
    if not str(current_app.config["MPESA_SHORTCODE"]).isdigit():
        return False
    party_b = current_app.config.get("MPESA_PARTY_B")
    if party_b and not str(party_b).isdigit():
        return False
    try:
        callback_url = urlsplit(current_app.config["MPESA_CALLBACK_URL"])
    except ValueError:
        return False
    expected_path = (
        "/payments/mpesa/callback/"
        + current_app.config["MPESA_CALLBACK_TOKEN"]
    )
    if (
        not is_public_url(current_app.config["MPESA_CALLBACK_URL"])
        or callback_url.path.rstrip("/") != expected_path
    ):
        return False
    if environment == "production":
        return callback_url.scheme == "https"
    return callback_url.scheme in {"http", "https"}


def _base_url():
    environment = current_app.config.get("MPESA_ENV", "sandbox").lower()
    if environment not in {"sandbox", "production"}:
        raise MpesaError("MPESA_ENV must be sandbox or production.")
    return "https://sandbox.safaricom.co.ke" if environment == "sandbox" else "https://api.safaricom.co.ke"


def _post_json(url, payload, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    try:
        with urlopen(req, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        try:
            detail = error.read().decode("utf-8")[:300]
        except Exception:
            detail = ""
        raise MpesaError(
            f"Safaricom returned HTTP {error.code}. {detail}",
            uncertain=error.code >= 500,
        ) from error
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
        raise MpesaError(
            "M-Pesa did not confirm whether it received the request.", uncertain=True
        ) from error
    if not isinstance(data, dict):
        raise MpesaError("Safaricom returned an invalid response.")
    return data


def _access_token():
    key = current_app.config["MPESA_CONSUMER_KEY"]
    secret = current_app.config["MPESA_CONSUMER_SECRET"]
    basic = base64.b64encode(f"{key}:{secret}".encode("utf-8")).decode("ascii")
    req = Request(
        f"{_base_url()}/oauth/v1/generate?{urlencode({'grant_type': 'client_credentials'})}",
        headers={"Authorization": f"Basic {basic}"},
    )
    try:
        with urlopen(req, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
        raise MpesaError("Could not authenticate with M-Pesa.") from error
    token = result.get("access_token") if isinstance(result, dict) else None
    if not token:
        raise MpesaError("M-Pesa did not return an access token.")
    return token


def start_stk_push(payment, event_name):
    shortcode = str(current_app.config["MPESA_SHORTCODE"])
    if not shortcode.isdigit():
        raise MpesaError("MPESA_SHORTCODE must contain digits only.")
    party_b = str(current_app.config.get("MPESA_PARTY_B") or shortcode)
    if not party_b.isdigit():
        raise MpesaError("MPESA_PARTY_B must contain digits only.")
    transaction_type = current_app.config.get(
        "MPESA_TRANSACTION_TYPE", "CustomerPayBillOnline"
    )
    if transaction_type not in {"CustomerPayBillOnline", "CustomerBuyGoodsOnline"}:
        raise MpesaError("Unsupported M-Pesa transaction type.")
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    password = base64.b64encode(
        f"{shortcode}{current_app.config['MPESA_PASSKEY']}{timestamp}".encode("utf-8")
    ).decode("ascii")
    payload = {
        "BusinessShortCode": int(shortcode),
        "Password": password,
        "Timestamp": timestamp,
        "TransactionType": transaction_type,
        "Amount": payment.amount_kes,
        "PartyA": payment.phone_number,
        "PartyB": int(party_b),
        "PhoneNumber": payment.phone_number,
        "CallBackURL": current_app.config["MPESA_CALLBACK_URL"],
        "AccountReference": f"EH{payment.id}",
        "TransactionDesc": "Event tickets",
    }
    result = _post_json(
        f"{_base_url()}/mpesa/stkpush/v1/processrequest",
        payload,
        token=_access_token(),
    )
    if result.get("ResponseCode") != "0" or not result.get("CheckoutRequestID"):
        raise MpesaError(result.get("errorMessage") or result.get("ResponseDescription") or "M-Pesa did not accept the payment request.")
    return result

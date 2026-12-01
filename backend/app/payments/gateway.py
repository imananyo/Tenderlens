"""Modular payment gateway. Only the sandbox gateway is active; Razorpay is a documented adapter skeleton."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass

from app.core.config import get_settings


@dataclass
class Order:
    order_id: str
    amount_inr: float
    currency: str
    checkout: dict


class PaymentGateway:
    name = "base"

    def create_order(self, amount_inr: float, receipt: str, notes: dict) -> Order:
        raise NotImplementedError

    def verify(self, order_id: str, payment_id: str, signature: str) -> bool:
        raise NotImplementedError


class SandboxGateway(PaymentGateway):
    """Simulates a hosted checkout. Signature = HMAC(order|payment) with the app secret; card 4111… succeeds, 4000… fails."""

    name = "sandbox"

    def create_order(self, amount_inr, receipt, notes):
        oid = "sbx_order_" + secrets.token_hex(8)
        return Order(order_id=oid, amount_inr=amount_inr, currency="INR", checkout={"gateway": "sandbox", "order_id": oid, "amount": amount_inr,
                                                                                    "test_cards": {"success": "4111 1111 1111 1111", "failure": "4000 0000 0000 0002"}})

    @staticmethod
    def sign(order_id: str, payment_id: str) -> str:
        return hmac.new(get_settings().secret_key.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()

    def pay(self, order_id: str, card_number: str) -> dict:
        digits = "".join(ch for ch in card_number if ch.isdigit())
        if not digits.startswith("4111"):
            return {"ok": False, "error": "Card declined (sandbox)"}
        pid = "sbx_pay_" + secrets.token_hex(8)
        return {"ok": True, "payment_id": pid, "signature": self.sign(order_id, pid)}

    def verify(self, order_id, payment_id, signature):
        return hmac.compare_digest(self.sign(order_id, payment_id), signature or "")


class RazorpayGateway(PaymentGateway):  # pragma: no cover - not enabled without keys
    """Adapter skeleton: create orders via POST https://api.razorpay.com/v1/orders; verify HMAC(order_id|payment_id, key_secret)."""

    name = "razorpay"

    def __init__(self, key_id: str, key_secret: str):
        self.key_id, self.key_secret = key_id, key_secret

    def create_order(self, amount_inr, receipt, notes):
        raise NotImplementedError("Razorpay is not enabled in this build; use the sandbox gateway.")

    def verify(self, order_id, payment_id, signature):
        expected = hmac.new(self.key_secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)


def get_gateway() -> PaymentGateway:
    return SandboxGateway()

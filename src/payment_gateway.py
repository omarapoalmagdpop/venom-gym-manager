import json
import hmac
import hashlib
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, Any, Optional
import requests
import os

logger = logging.getLogger(__name__)

@dataclass
class PaymentResult:
    """
    Result of a payment initiation attempt.
    نتيجة محاولة بدء الدفع.
    """
    success: bool
    transaction_id: Optional[str] = None
    payment_url: Optional[str] = None
    reference_code: Optional[str] = None
    error_message: Optional[str] = None

@dataclass
class PaymentStatus:
    """
    Current status of a payment transaction.
    الحالة الحالية لمعاملة الدفع.
    """
    status: str  # 'SUCCESS', 'FAILED', 'PENDING', 'REFUNDED'
    amount: float
    currency: str
    paid_at: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass
class RefundResult:
    """
    Result of a refund attempt.
    نتيجة محاولة استرداد الأموال.
    """
    success: bool
    refund_id: Optional[str] = None
    error_message: Optional[str] = None


class PaymentGateway(ABC):
    """
    Abstract base class for all payment gateways.
    الفئة الأساسية لجميع بوابات الدفع.
    """

    @abstractmethod
    def initiate_payment(self, amount: float, currency: str, customer_info: Dict[str, str], metadata: Dict[str, Any] = None) -> PaymentResult:
        """
        Initiate a payment and return a payment URL or reference code.
        بدء الدفع وإرجاع رابط الدفع أو كود المرجع.
        """
        pass

    @abstractmethod
    def verify_payment(self, transaction_id: str) -> PaymentStatus:
        """
        Verify the status of a payment transaction.
        التحقق من حالة معاملة الدفع.
        """
        pass

    @abstractmethod
    def refund_payment(self, transaction_id: str, amount: float) -> RefundResult:
        """
        Refund a successful payment transaction.
        استرداد أموال معاملة دفع ناجحة.
        """
        pass

    @abstractmethod
    def generate_payment_link(self, amount: float, currency: str, description: str, customer_info: Dict[str, str]) -> str:
        """
        Generate a reusable payment link.
        إنشاء رابط دفع قابل لإعادة الاستخدام.
        """
        pass


class PaymobGateway(PaymentGateway):
    """
    Paymob Accept API integration (Egypt's primary payment processor).
    تكامل بوابة دفع Paymob (معالج الدفع الأساسي في مصر).
    """
    BASE_URL = "https://accept.paymob.com/api"

    def __init__(self, api_key: str = None, hmac_secret: str = None, integration_id: str = None, iframe_id: str = None, sandbox: bool = True):
        self.api_key = api_key or os.environ.get("PAYMOB_API_KEY", "")
        self.hmac_secret = hmac_secret or os.environ.get("PAYMOB_HMAC_SECRET", "")
        self.integration_id = integration_id or os.environ.get("PAYMOB_INTEGRATION_ID", "")
        self.iframe_id = iframe_id or os.environ.get("PAYMOB_IFRAME_ID", "")
        self.sandbox = sandbox
        self.timeout = 15

    def _authenticate(self) -> Optional[str]:
        """Authenticate with Paymob and return auth token."""
        try:
            response = requests.post(f"{self.BASE_URL}/auth/tokens", json={"api_key": self.api_key}, timeout=self.timeout)
            response.raise_for_status()
            return response.json().get("token")
        except Exception as e:
            logger.error(f"Paymob authentication failed: {e}")
            return None

    def _register_order(self, auth_token: str, amount_cents: int, currency: str, merchant_order_id: str = None) -> Optional[str]:
        """Register a new order in Paymob."""
        try:
            data = {
                "auth_token": auth_token,
                "delivery_needed": "false",
                "amount_cents": str(amount_cents),
                "currency": currency,
            }
            if merchant_order_id:
                data["merchant_order_id"] = merchant_order_id
            
            response = requests.post(f"{self.BASE_URL}/ecommerce/orders", json=data, timeout=self.timeout)
            response.raise_for_status()
            return response.json().get("id")
        except Exception as e:
            logger.error(f"Paymob order registration failed: {e}")
            return None

    def _generate_payment_key(self, auth_token: str, order_id: str, amount_cents: int, currency: str, customer_info: Dict[str, str], integration_id: str) -> Optional[str]:
        """Generate a payment key for the order."""
        try:
            data = {
                "auth_token": auth_token,
                "amount_cents": str(amount_cents),
                "expiration": 3600,
                "order_id": str(order_id),
                "billing_data": {
                    "apartment": customer_info.get("apartment", "NA"),
                    "email": customer_info.get("email", "test@test.com"),
                    "floor": customer_info.get("floor", "NA"),
                    "first_name": customer_info.get("first_name", "John"),
                    "street": customer_info.get("street", "NA"),
                    "building": customer_info.get("building", "NA"),
                    "phone_number": customer_info.get("phone_number", "01000000000"),
                    "shipping_method": "PKG",
                    "postal_code": customer_info.get("postal_code", "NA"),
                    "city": customer_info.get("city", "Cairo"),
                    "country": customer_info.get("country", "EG"),
                    "last_name": customer_info.get("last_name", "Doe"),
                    "state": customer_info.get("state", "NA")
                },
                "currency": currency,
                "integration_id": int(integration_id)
            }
            response = requests.post(f"{self.BASE_URL}/acceptance/payment_keys", json=data, timeout=self.timeout)
            response.raise_for_status()
            return response.json().get("token")
        except Exception as e:
            logger.error(f"Paymob payment key generation failed: {e}")
            return None

    def initiate_payment(self, amount: float, currency: str = "EGP", customer_info: Dict[str, str] = None, metadata: Dict[str, Any] = None) -> PaymentResult:
        if not customer_info:
            customer_info = {}
            
        amount_cents = int(amount * 100)
        
        # 1. Authenticate
        auth_token = self._authenticate()
        if not auth_token:
            return PaymentResult(success=False, error_message="Authentication failed")
            
        # 2. Register Order
        merchant_order_id = metadata.get("order_id") if metadata else None
        order_id = self._register_order(auth_token, amount_cents, currency, merchant_order_id)
        if not order_id:
            return PaymentResult(success=False, error_message="Order registration failed")
            
        # 3. Generate Payment Key
        # If mobile wallet (e.g. metadata['payment_method'] == 'wallet'), integration_id would differ.
        payment_method = metadata.get("payment_method", "card") if metadata else "card"
        current_integration_id = metadata.get("integration_id", self.integration_id) if metadata else self.integration_id
        
        payment_key = self._generate_payment_key(auth_token, order_id, amount_cents, currency, customer_info, current_integration_id)
        if not payment_key:
            return PaymentResult(success=False, error_message="Payment key generation failed")
            
        # 4. Generate Payment URL based on method
        if payment_method == "wallet":
            try:
                # Pay with wallet request
                wallet_data = {
                    "source": {
                        "identifier": customer_info.get("phone_number", ""),
                        "subtype": "WALLET"
                    },
                    "payment_token": payment_key
                }
                response = requests.post(f"{self.BASE_URL}/acceptance/payments/pay", json=wallet_data, timeout=self.timeout)
                response.raise_for_status()
                return PaymentResult(success=True, transaction_id=str(order_id), payment_url=response.json().get("iframe_redirection_url"))
            except Exception as e:
                logger.error(f"Paymob wallet payment failed: {e}")
                return PaymentResult(success=False, error_message="Wallet payment failed")
        else:
            # Card payment (iFrame)
            payment_url = f"{self.BASE_URL}/acceptance/iframes/{self.iframe_id}?payment_token={payment_key}"
            return PaymentResult(success=True, transaction_id=str(order_id), payment_url=payment_url)

    def verify_payment(self, transaction_id: str) -> PaymentStatus:
        auth_token = self._authenticate()
        if not auth_token:
            return PaymentStatus(status="FAILED", amount=0.0, currency="EGP", metadata={"error": "Auth failed"})
            
        try:
            headers = {"Authorization": f"Bearer {auth_token}"}
            response = requests.get(f"{self.BASE_URL}/acceptance/transactions/{transaction_id}", headers=headers, timeout=self.timeout)
            response.raise_for_status()
            data = response.json()
            
            status = "PENDING"
            if data.get("success") is True:
                status = "SUCCESS"
            elif data.get("is_void") or data.get("is_refunded"):
                status = "REFUNDED"
            elif data.get("pending") is False and data.get("success") is False:
                status = "FAILED"
                
            return PaymentStatus(
                status=status,
                amount=float(data.get("amount_cents", 0)) / 100.0,
                currency=data.get("currency", "EGP"),
                paid_at=data.get("created_at"),
                metadata=data
            )
        except Exception as e:
            logger.error(f"Paymob verification failed: {e}")
            return PaymentStatus(status="FAILED", amount=0.0, currency="EGP", metadata={"error": str(e)})

    def refund_payment(self, transaction_id: str, amount: float) -> RefundResult:
        auth_token = self._authenticate()
        if not auth_token:
            return RefundResult(success=False, error_message="Authentication failed")
            
        try:
            data = {
                "auth_token": auth_token,
                "transaction_id": transaction_id,
                "amount_cents": int(amount * 100)
            }
            response = requests.post(f"{self.BASE_URL}/acceptance/void_refund/refund", json=data, timeout=self.timeout)
            response.raise_for_status()
            res_data = response.json()
            if res_data.get("success"):
                return RefundResult(success=True, refund_id=str(res_data.get("id")))
            else:
                return RefundResult(success=False, error_message="Refund request denied by gateway")
        except Exception as e:
            logger.error(f"Paymob refund failed: {e}")
            return RefundResult(success=False, error_message=str(e))

    def generate_payment_link(self, amount: float, currency: str, description: str, customer_info: Dict[str, str]) -> str:
        # Simplistic generation by invoking initiate_payment
        result = self.initiate_payment(amount, currency, customer_info, metadata={"description": description})
        if result.success and result.payment_url:
            return result.payment_url
        return ""
        
    def verify_webhook_hmac(self, query_params: Dict[str, str], received_hmac: str) -> bool:
        """
        Verify the HMAC-SHA512 signature of a Paymob webhook.
        التحقق من توقيع HMAC-SHA512 لـ webhook من Paymob.
        """
        # Lexicographically sorted parameters required by Paymob
        keys = [
            "amount_cents", "created_at", "currency", "error_occured",
            "has_parent_transaction", "id", "integration_id", "is_3d_secure",
            "is_auth", "is_capture", "is_refunded", "is_standalone_payment",
            "is_voided", "order", "owner", "pending", "source_data.pan",
            "source_data.sub_type", "source_data.type", "success"
        ]
        
        hmac_string = ""
        for key in keys:
            hmac_string += str(query_params.get(key, ""))
            
        hashed = hmac.new(self.hmac_secret.encode('utf-8'), hmac_string.encode('utf-8'), hashlib.sha512).hexdigest()
        return hmac.compare_digest(hashed.lower(), received_hmac.lower())


class FawryGateway(PaymentGateway):
    """
    Fawry Pay integration (Egypt's secondary payment processor).
    تكامل بوابة الدفع فوري.
    """
    def __init__(self, merchant_code: str = None, security_key: str = None, sandbox: bool = True):
        self.merchant_code = merchant_code or os.environ.get("FAWRY_MERCHANT_CODE", "")
        self.security_key = security_key or os.environ.get("FAWRY_SECURITY_KEY", "")
        self.sandbox = sandbox
        self.base_url = "https://atfawry.fawrystaging.com" if sandbox else "https://www.atfawry.com"
        self.timeout = 15

    def _generate_signature(self, signature_string: str) -> str:
        """Generate SHA256 signature for Fawry API."""
        return hashlib.sha256((signature_string + self.security_key).encode('utf-8')).hexdigest()

    def initiate_payment(self, amount: float, currency: str = "EGP", customer_info: Dict[str, str] = None, metadata: Dict[str, Any] = None) -> PaymentResult:
        try:
            merchant_ref_num = metadata.get("merchant_ref_num") if metadata else None
            if not merchant_ref_num:
                import uuid
                merchant_ref_num = str(uuid.uuid4())[:16]
                
            customer_profile_id = customer_info.get("customer_profile_id", "GUEST") if customer_info else "GUEST"
            
            # Form signature: merchantCode + merchantRefNum + customerProfileId + returnUrl + itemId + quantity + price + secureKey
            # (Simplified for single item)
            item_id = "ITEM1"
            quantity = 1
            price = f"{amount:.2f}"
            
            signature_string = f"{self.merchant_code}{merchant_ref_num}{customer_profile_id}{item_id}{quantity}{price}"
            signature = self._generate_signature(signature_string)
            
            data = {
                "merchantCode": self.merchant_code,
                "merchantRefNum": merchant_ref_num,
                "customerProfileId": customer_profile_id,
                "customerName": customer_info.get("first_name", "") + " " + customer_info.get("last_name", "") if customer_info else "Guest",
                "customerMobile": customer_info.get("phone_number", "") if customer_info else "",
                "customerEmail": customer_info.get("email", "") if customer_info else "",
                "paymentMethod": "PAYATFAWRY",
                "amount": price,
                "currencyCode": currency,
                "description": "Gym Membership",
                "chargeItems": [
                    {
                        "itemId": item_id,
                        "description": "Membership",
                        "price": price,
                        "quantity": quantity
                    }
                ],
                "signature": signature
            }
            
            response = requests.post(f"{self.base_url}/ECommerceWeb/Fawry/payments/charge", json=data, timeout=self.timeout)
            response.raise_for_status()
            res_data = response.json()
            
            if str(res_data.get("statusCode")) == "200":
                reference_num = res_data.get("referenceNumber")
                return PaymentResult(success=True, transaction_id=merchant_ref_num, reference_code=reference_num)
            else:
                return PaymentResult(success=False, error_message=res_data.get("statusDescription"))
                
        except Exception as e:
            logger.error(f"Fawry payment initiation failed: {e}")
            return PaymentResult(success=False, error_message=str(e))

    def verify_payment(self, transaction_id: str) -> PaymentStatus:
        try:
            signature_string = f"{self.merchant_code}{transaction_id}"
            signature = self._generate_signature(signature_string)
            
            url = f"{self.base_url}/ECommerceWeb/Fawry/payments/status/v2"
            params = {
                "merchantCode": self.merchant_code,
                "merchantRefNumber": transaction_id,
                "signature": signature
            }
            
            response = requests.get(url, params=params, timeout=self.timeout)
            response.raise_for_status()
            data = response.json()
            
            status_mapping = {
                "NEW": "PENDING",
                "PAID": "SUCCESS",
                "CANCELED": "FAILED",
                "DELIVERED": "SUCCESS",
                "REFUNDED": "REFUNDED",
                "EXPIRED": "FAILED",
                "FAILED": "FAILED"
            }
            
            payment_status = data.get("paymentStatus", "FAILED")
            status = status_mapping.get(payment_status, "FAILED")
            
            return PaymentStatus(
                status=status,
                amount=float(data.get("paymentAmount", 0)),
                currency="EGP",
                metadata=data
            )
        except Exception as e:
            logger.error(f"Fawry verification failed: {e}")
            return PaymentStatus(status="FAILED", amount=0.0, currency="EGP", metadata={"error": str(e)})

    def refund_payment(self, transaction_id: str, amount: float) -> RefundResult:
        try:
            import uuid
            refund_ref = str(uuid.uuid4())[:16]
            signature_string = f"{self.merchant_code}{transaction_id}{refund_ref}{amount:.2f}"
            signature = self._generate_signature(signature_string)
            
            data = {
                "merchantCode": self.merchant_code,
                "referenceNumber": transaction_id,
                "refundAmount": f"{amount:.2f}",
                "reason": "Customer Request",
                "signature": signature
            }
            
            response = requests.post(f"{self.base_url}/ECommerceWeb/Fawry/payments/refund", json=data, timeout=self.timeout)
            response.raise_for_status()
            res_data = response.json()
            
            if str(res_data.get("statusCode")) == "200":
                return RefundResult(success=True, refund_id=refund_ref)
            else:
                return RefundResult(success=False, error_message=res_data.get("statusDescription"))
                
        except Exception as e:
            logger.error(f"Fawry refund failed: {e}")
            return RefundResult(success=False, error_message=str(e))

    def generate_payment_link(self, amount: float, currency: str, description: str, customer_info: Dict[str, str]) -> str:
        # Fawry can generate payment link via specific API or redirect
        return f"{self.base_url}/ECommerceWeb/Fawry/payments/pay"


class StripeGateway(PaymentGateway):
    """
    Stripe API integration stub (For future international expansion).
    تكامل بوابة الدفع Stripe (للتوسع الدولي المستقبلي).
    """
    def __init__(self, api_key: str = None, sandbox: bool = True):
        self.api_key = api_key
        self.sandbox = sandbox

    def initiate_payment(self, amount: float, currency: str, customer_info: Dict[str, str], metadata: Dict[str, Any] = None) -> PaymentResult:
        raise NotImplementedError("Stripe gateway is not yet fully implemented. بوابة Stripe غير مكتملة بعد.")

    def verify_payment(self, transaction_id: str) -> PaymentStatus:
        raise NotImplementedError("Stripe gateway is not yet fully implemented. بوابة Stripe غير مكتملة بعد.")

    def refund_payment(self, transaction_id: str, amount: float) -> RefundResult:
        raise NotImplementedError("Stripe gateway is not yet fully implemented. بوابة Stripe غير مكتملة بعد.")

    def generate_payment_link(self, amount: float, currency: str, description: str, customer_info: Dict[str, str]) -> str:
        raise NotImplementedError("Stripe gateway is not yet fully implemented. بوابة Stripe غير مكتملة بعد.")


class PaymentManager:
    """
    Factory class to manage and create payment gateway instances.
    فئة لإدارة وإنشاء مثيلات بوابات الدفع.
    """
    @staticmethod
    def get_gateway(gateway_name: str, config: Dict[str, Any] = None) -> PaymentGateway:
        """
        Get an instance of a payment gateway based on its name.
        الحصول على مثيل لبوابة الدفع بناءً على اسمها.
        """
        if config is None:
            config = {}
            
        sandbox = config.get("sandbox", True)
        
        if gateway_name.lower() == "paymob":
            return PaymobGateway(
                api_key=config.get("api_key"),
                hmac_secret=config.get("hmac_secret"),
                integration_id=config.get("integration_id"),
                iframe_id=config.get("iframe_id"),
                sandbox=sandbox
            )
        elif gateway_name.lower() == "fawry":
            return FawryGateway(
                merchant_code=config.get("merchant_code"),
                security_key=config.get("security_key"),
                sandbox=sandbox
            )
        elif gateway_name.lower() == "stripe":
            return StripeGateway(
                api_key=config.get("api_key"),
                sandbox=sandbox
            )
        else:
            raise ValueError(f"Unsupported payment gateway: {gateway_name}. بوابة الدفع غير مدعومة.")

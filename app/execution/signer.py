import hashlib
import hmac
from typing import Any
from urllib.parse import urlencode


class SignedRequestService:
    """
    Handles deterministic encoding of parameters and HMAC-SHA256 signing
    for Binance API requests.
    """
    def __init__(self, api_secret: str):
        self.api_secret = api_secret.encode("utf-8")
        
    def _encode_params(self, params: dict[str, Any]) -> str:
        """
        Deterministically encode parameters.
        Keys are sorted? Actually, urlencode handles ordering if we pass it a dict,
        but to be deterministic we should sort it. But actually Binance usually requires
        parameters in a specific order, or at least consistent.
        Wait, standard practice is that dict order is preserved in urlencode in Python 3.7+,
        and typically Binance doesn't require sorted keys, just that the signature is over
        the exact query string sent.
        However, for absolute determinism, we can just urlencode the dict directly.
        Let's format Decimal and float properly to avoid scientific notation.
        """
        encoded_params = []
        for k, v in params.items():
            if v is None:
                continue
                
            if isinstance(v, bool):
                val_str = "true" if v else "false"
            elif isinstance(v, float):
                val_str = f"{v:.8f}".rstrip("0").rstrip(".") # basic float formatting
            elif hasattr(v, "as_tuple"): # Decimal check without isinstance to avoid import overhead if possible, but actually we should just cast to str
                # For Decimal, converting to str is usually enough and avoids scientific notation if within normal bounds
                # But to be safe:
                val_str = format(v, "f")
            else:
                val_str = str(v)
                
            encoded_params.append((k, val_str))
            
        return urlencode(encoded_params)
        
    def sign_params(self, params: dict[str, Any]) -> str:
        """
        Takes a dict of parameters, encodes them to a query string,
        and generates an HMAC-SHA256 signature.
        Returns the signature hex string.
        """
        query_string = self._encode_params(params)
        signature = hmac.new(
            self.api_secret,
            query_string.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()
        
        return signature
        
    def generate_signed_query(self, params: dict[str, Any]) -> str:
        """
        Generates the full query string including the signature.
        """
        query_string = self._encode_params(params)
        signature = hmac.new(
            self.api_secret,
            query_string.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()
        
        if query_string:
            return f"{query_string}&signature={signature}"
        return f"signature={signature}"

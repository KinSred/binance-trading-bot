from decimal import Decimal

from app.execution.signer import SignedRequestService


def test_signed_request_service_encode_params():
    signer = SignedRequestService("test_secret")
    
    params = {
        "symbol": "BTCUSDT",
        "side": "BUY",
        "type": "LIMIT",
        "timeInForce": "GTC",
        "quantity": Decimal("1.00000000"),
        "price": 50000.5,
        "recvWindow": 5000,
        "timestamp": 1234567890123
    }
    
    encoded = signer._encode_params(params)
    assert "symbol=BTCUSDT" in encoded
    assert "quantity=1.00000000" in encoded
    assert "price=50000.5" in encoded
    
def test_signed_request_service_signature():
    signer = SignedRequestService("test_secret")
    
    params = {
        "symbol": "BTCUSDT",
        "timestamp": 1234567890123
    }
    
    query = signer.generate_signed_query(params)
    
    assert query.startswith("symbol=BTCUSDT&timestamp=1234567890123&signature=")
    assert len(query.split("signature=")[1]) == 64
    
def test_signed_request_service_null_values():
    signer = SignedRequestService("test_secret")
    
    params = {
        "symbol": "BTCUSDT",
        "timeInForce": None,
        "timestamp": 1234567890123
    }
    
    query = signer.generate_signed_query(params)
    assert "timeInForce" not in query

def test_signed_request_service_boolean():
    signer = SignedRequestService("test_secret")
    params = {"isTrue": True, "isFalse": False}
    encoded = signer._encode_params(params)
    assert "isTrue=true" in encoded
    assert "isFalse=false" in encoded

def test_signed_request_service_scientific_notation():
    signer = SignedRequestService("test_secret")
    params = {"small_float": 1e-8, "small_decimal": Decimal("1e-8"), "negative_dec": Decimal("-0.0001")}
    encoded = signer._encode_params(params)
    assert "small_float=0.00000001" in encoded
    assert "small_decimal=0.00000001" in encoded
    assert "negative_dec=-0.00010000" in encoded or "negative_dec=-0.0001" in encoded

def test_signed_request_service_empty_params():
    signer = SignedRequestService("test_secret")
    params = {}
    query = signer.generate_signed_query(params)
    assert query.startswith("signature=")
    assert len(query) == 10 + 64

def test_signed_request_service_sign_params_only():
    signer = SignedRequestService("test_secret")
    params = {"test": 123}
    sig = signer.sign_params(params)
    assert len(sig) == 64
    assert sig == signer.generate_signed_query(params).split("signature=")[1]

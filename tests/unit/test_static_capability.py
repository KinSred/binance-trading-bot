import ast
import os
import pytest

def test_no_create_or_cancel_order_in_gateway():
    gateway_path = os.path.join(os.path.dirname(__file__), "../../app/execution/gateway.py")
    
    with open(gateway_path, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read())
        
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            assert node.name != "create_order", "create_order capability is forbidden in Phase 5A"
            assert node.name != "cancel_order", "cancel_order capability is forbidden in Phase 5A"
            assert node.name != "cancel_replace", "cancel_replace capability is forbidden in Phase 5A"
            assert node.name != "order_list_create", "order_list_create capability is forbidden in Phase 5A"
            
        # We need to verify that POST /api/v3/order is not called.
        # But GET /api/v3/order is allowed (for query_order).
        # We can check that the string "/api/v3/order" is not passed as an argument 
        # to a POST or DELETE method.
        # Since _signed_request is used, let's just make sure "POST" and "/api/v3/order" don't appear in the same call.
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "_signed_request":
            args = [a for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if len(args) >= 2:
                method = args[0].value
                path = args[1].value
                
                if path == "/api/v3/order" and method in ("POST", "DELETE", "PUT"):
                    pytest.fail(f"{method} {path} is forbidden in Phase 5A")
                    
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert "listenKey" not in node.value, "Legacy listen-key endpoints are forbidden"

import json
from unittest.mock import MagicMock

from app.execution.user_data_stream import (
    BalanceUpdate,
    ExecutionReport,
    OutboundAccountPosition,
    UserDataStreamParser,
)


def test_stream_parser_outbound_position():
    parser = UserDataStreamParser()
    
    mock_handler = MagicMock()
    parser.register_handler("outboundAccountPosition", mock_handler)
    
    msg = {
        "e": "outboundAccountPosition",
        "E": 1564034571105,
        "u": 1564034571073,
        "B": [
            {
                "a": "ETH",
                "f": "10000.000000",
                "l": "0.000000"
            }
        ]
    }
    
    parser.parse_message(json.dumps(msg))
    
    mock_handler.assert_called_once()
    event = mock_handler.call_args[0][0]
    assert isinstance(event, OutboundAccountPosition)
    assert event.event_time == 1564034571105
    assert len(event.balances) == 1
    assert event.balances[0]["a"] == "ETH"

def test_stream_parser_balance_update():
    parser = UserDataStreamParser()
    
    mock_handler = MagicMock()
    parser.register_handler("balanceUpdate", mock_handler)
    
    msg = {
        "e": "balanceUpdate",
        "E": 1573200697110,
        "a": "BTC",
        "d": "100.00000000",
        "T": 1573200697068
    }
    
    parser.parse_message(json.dumps(msg))
    
    mock_handler.assert_called_once()
    event = mock_handler.call_args[0][0]
    assert isinstance(event, BalanceUpdate)
    assert event.asset == "BTC"
    assert event.balance_delta == "100.00000000"

def test_stream_parser_execution_report():
    parser = UserDataStreamParser()
    
    mock_handler = MagicMock()
    parser.register_handler("executionReport", mock_handler)
    
    msg = {
        "e": "executionReport",
        "E": 1499405658658,
        "s": "ETHBTC",
        "c": "mUvoqJxFIILMdfAW5iGSOW",
        "S": "BUY",
        "o": "LIMIT",
        "f": "GTC",
        "q": "1.00000000",
        "p": "0.10264410",
        "P": "0.00000000",
        "F": "0.00000000",
        "g": -1,
        "C": "",
        "x": "NEW",
        "X": "NEW",
        "r": "NONE",
        "i": 4293153,
        "l": "0.00000000",
        "z": "0.00000000",
        "L": "0.00000000",
        "n": "0",
        "N": None,
        "T": 1499405658657,
        "t": -1,
        "I": 8641984,
        "w": True,
        "m": False,
        "M": False,
        "O": 1499405658657,
        "Z": "0.00000000",
        "Y": "0.00000000",
        "Q": "0.00000000",
        "W": 1499405658657,
        "V": "NONE"
    }
    
    parser.parse_message(json.dumps(msg))
    
    mock_handler.assert_called_once()
    event = mock_handler.call_args[0][0]
    assert isinstance(event, ExecutionReport)
    assert event.symbol == "ETHBTC"
    assert event.order_status == "NEW"
    
def test_stream_parser_unhandled():
    parser = UserDataStreamParser()
    mock_handler = MagicMock()
    parser.register_handler("balanceUpdate", mock_handler)
    
    # Missing event type
    parser.parse_message('{"a": "b"}')
    
    # Unknown event type
    parser.parse_message('{"e": "unknown"}')
    
    # Registered but no model defined 
    parser.register_handler("unsupported_event", mock_handler)
    parser.parse_message('{"e": "unsupported_event"}')
    
    # Bad JSON
    parser.parse_message('{"e":')
    
    # List status (skipped)
    parser.parse_message('{"e": "listStatus"}')
    
    mock_handler.assert_not_called()

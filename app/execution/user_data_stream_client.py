import asyncio
import hashlib
import hmac
import json
import logging
import time
import uuid
from collections.abc import Callable
from enum import Enum
from typing import Any

import websockets

from app.config.settings import get_settings
from app.core.metrics import _default_metrics

logger = logging.getLogger(__name__)

class AuthStrategy(Enum):
    HMAC_SIGNATURE_SUBSCRIPTION = "HMAC_SIGNATURE_SUBSCRIPTION"
    ED25519_SESSION_AUTH = "ED25519_SESSION_AUTH"

class UserDataSubscriptionManager:
    """
    Authenticated WebSocket API transport for Binance User Data Stream.
    Manages connection lifecycle, authentication, subscription, reconnect, and graceful shutdown.
    """
    def __init__(self, message_handler: Callable[[str], None]):
        self.settings = get_settings()
        self.message_handler = message_handler
        self.auth_strategy = AuthStrategy.HMAC_SIGNATURE_SUBSCRIPTION
        
        self.ws: websockets.WebSocketClientProtocol | None = None
        self.subscription_id: str | None = None
        
        self.running = False
        self.is_ready = False
        self.reconnect_delay = 1.0
        self._loop_task: asyncio.Task[None] | None = None

        self.last_message_time: float = 0.0

    def _sign_payload(self, params: dict[str, Any]) -> str:
        # Binance WS API HMAC requires sorting params
        query_string = "&".join([f"{k}={v}" for k, v in sorted(params.items())])
        secret = self.settings.binance_api_secret.get_secret_value().encode('utf-8')
        signature = hmac.new(secret, query_string.encode('utf-8'), hashlib.sha256).hexdigest()
        return signature

    async def _send_subscription_request(self) -> str:
        if not self.ws:
            raise RuntimeError("WebSocket not connected")
            
        req_id = str(uuid.uuid4())
        timestamp = int(time.time() * 1000)
        
        params = {
            "apiKey": self.settings.binance_api_key.get_secret_value(),
            "timestamp": timestamp
        }
        
        # In Phase 5A, we only support HMAC
        if self.auth_strategy == AuthStrategy.HMAC_SIGNATURE_SUBSCRIPTION:
            params["signature"] = self._sign_payload(params)
        else:
            raise NotImplementedError("Only HMAC_SIGNATURE_SUBSCRIPTION is supported in Phase 5A")

        req = {
            "id": req_id,
            "method": "userDataStream.subscribe.signature",
            "params": params
        }
        
        # DO NOT log API key or signature
        safe_req = {
            "id": req_id,
            "method": req["method"],
            "params": {"timestamp": timestamp, "apiKey": "***", "signature": "***"}
        }
        logger.info(f"Sending User Data Stream subscription request: {safe_req}")
        
        await self.ws.send(json.dumps(req))
        return req_id

    async def _send_app_ping(self) -> str:
        # Application-level ping for metrics, not protocol keepalive
        if not self.ws:
            raise RuntimeError("WebSocket not connected")
        req_id = str(uuid.uuid4())
        req = {
            "id": req_id,
            "method": "ping"
        }
        await self.ws.send(json.dumps(req))
        return req_id

    async def _handle_messages(self) -> None:
        if self.ws is None:
            return
        try:
            async for raw_message in self.ws:
                message = (
                    raw_message.decode("utf-8")
                    if isinstance(raw_message, bytes)
                    else str(raw_message)
                )
                self.last_message_time = time.monotonic()
                # Handle connection-level JSON-RPC responses
                try:
                    data = json.loads(message)
                    if "id" in data and "result" in data:
                        # Could be response to userDataStream.subscribe.signature
                        if "listenKey" in data["result"]:
                            self.subscription_id = data["result"]["listenKey"]
                            self.is_ready = True
                            logger.info("Successfully subscribed to User Data Stream")
                            _default_metrics.increment_counter("user_stream_connections_total")

                        # Hand over all messages to handler (parser)
                        self.message_handler(message)
                        continue

                    # Handle normal user data events
                    _default_metrics.increment_counter("user_stream_events_total")
                    self.message_handler(message)
                except json.JSONDecodeError:
                    pass
        except websockets.ConnectionClosed:
            logger.warning("WebSocket connection closed by remote or timeout")

    async def _connection_loop(self) -> None:
        while self.running:
            try:
                self.is_ready = False
                logger.info(f"Connecting to {self.settings.binance_ws_api_base_url}")
                
                # We use websockets' native ping_interval/ping_timeout to handle protocol level keepalive.
                # The library will automatically send pings, await pongs, and close the connection if timeout occurs.
                # It also responds to server pings with pongs instantly.
                async with websockets.connect(
                    self.settings.binance_ws_api_base_url,
                    ping_interval=20,
                    ping_timeout=10
                ) as ws:
                    self.ws = ws
                    self.reconnect_delay = 1.0  # Reset on successful connection
                    self.last_message_time = time.monotonic()
                    
                    # Authenticate & Subscribe
                    await self._send_subscription_request()
                    
                    # Heartbeat task for application-level metrics only
                    async def app_heartbeat() -> None:
                        while True:
                            await asyncio.sleep(60)
                            if self.ws and self.is_ready:
                                await self._send_app_ping()
                                
                    hb_task = asyncio.create_task(app_heartbeat())
                    
                    try:
                        await self._handle_messages()
                    finally:
                        hb_task.cancel()
                        self.is_ready = False
                        self.ws = None
                        self.subscription_id = None
                        
            except Exception as e:
                logger.error(f"WebSocket error: {e}")
                self.is_ready = False
                
            if not self.running:
                break
                
            # Reconnect backoff
            logger.info(f"Reconnecting in {self.reconnect_delay} seconds...")
            _default_metrics.increment_counter("user_stream_reconnects_total")
            await asyncio.sleep(self.reconnect_delay)
            self.reconnect_delay = min(self.reconnect_delay * 2, 60.0)

    def start(self) -> None:
        if not self.running:
            self.running = True
            self._loop_task = asyncio.create_task(self._connection_loop())

    async def stop(self) -> None:
        self.running = False
        self.is_ready = False
        if self.ws:
            # Graceful unsubscribe
            if self.subscription_id:
                req = {
                    "id": str(uuid.uuid4()),
                    "method": "userDataStream.stop",
                    "params": {
                        "apiKey": self.settings.binance_api_key.get_secret_value(),
                        "listenKey": self.subscription_id
                    }
                }
                logger.info("Sending graceful unsubscribe")
                try:
                    await self.ws.send(json.dumps(req))
                    await asyncio.sleep(1.0) # give it time to send
                except Exception:
                    pass
            await self.ws.close()
            
        if self._loop_task:
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass

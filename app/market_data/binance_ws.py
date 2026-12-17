import asyncio
import json
import logging
import random
from collections.abc import Awaitable, Callable
from typing import Any

import websockets
from websockets.exceptions import ConnectionClosed, InvalidMessage

logger = logging.getLogger(__name__)

class BinanceWebSocketManager:
    def __init__(
        self,
        base_url: str,
        symbols: list[str],
        timeframes: list[str],
        message_handler: Callable[[dict[str, Any]], Awaitable[None]],
        reconnect_initial_seconds: int = 1,
        reconnect_max_seconds: int = 60,
        stable_reset_seconds: int = 120,
        proactive_reconnect_seconds: int = 82800,
    ):
        self.base_url = base_url
        self.symbols = [s.lower() for s in symbols]
        self.timeframes = timeframes
        self.message_handler = message_handler
        
        self.reconnect_initial = reconnect_initial_seconds
        self.reconnect_max = reconnect_max_seconds
        self.stable_reset = stable_reset_seconds
        self.proactive_reconnect = proactive_reconnect_seconds
        
        self.ws: websockets.ClientConnection | None = None
        self.is_running = False
        self.reconnect_delay = self.reconnect_initial

    def _build_stream_url(self) -> str:
        streams = []
        for s in self.symbols:
            for tf in self.timeframes:
                streams.append(f"{s}@kline_{tf}")
                
        if not streams:
            raise ValueError("No streams configured.")
            
        streams_joined = "/".join(streams)
        
        if self.base_url.endswith("/ws") or self.base_url.endswith("/stream"):
            base = self.base_url.replace("/ws", "/stream")
            return f"{base}?streams={streams_joined}"
            
        return f"{self.base_url}?streams={streams_joined}"

    async def connect_and_run(self) -> None:
        self.is_running = True
        url = self._build_stream_url()
        
        while self.is_running:
            try:
                logger.info(f"Connecting to WS: {url}")
                async with websockets.connect(url, ping_interval=180, ping_timeout=10) as ws:
                    self.ws = ws
                    
                    asyncio.create_task(self._reset_backoff_if_stable())
                    proactive_task = asyncio.create_task(asyncio.sleep(self.proactive_reconnect))
                    receive_task = asyncio.create_task(self._receive_loop(ws))
                    
                    done, pending = await asyncio.wait(
                        [receive_task, proactive_task],
                        return_when=asyncio.FIRST_COMPLETED
                    )
                    
                    for p in pending:
                        p.cancel()
                        
                    if proactive_task in done and self.is_running:
                        logger.warning("Proactive reconnect triggered (23h limit reached).")
                        
            except (ConnectionClosed, InvalidMessage, OSError) as e:
                logger.error(f"WebSocket error: {e}")
            except Exception as e:
                logger.exception(f"Unexpected WebSocket error: {e}")
                
            if self.is_running:
                await self._apply_backoff()

    @staticmethod
    def _is_ws_open(ws: websockets.ClientConnection | None) -> bool:
        if ws is None:
            return False
        if hasattr(ws, "closed"):
            return not bool(ws.closed)
        return getattr(ws, "close_code", None) is None

    async def _receive_loop(self, ws: websockets.ClientConnection) -> None:
        async for message in ws:
            if not self.is_running:
                break
            try:
                data = json.loads(message)
                await self.message_handler(data)
            except json.JSONDecodeError:
                logger.error("Invalid JSON received from WS")
            except Exception as e:
                logger.exception(f"Error handling WS message: {e}")

    async def _reset_backoff_if_stable(self) -> None:
        await asyncio.sleep(self.stable_reset)
        if self.is_running and self._is_ws_open(self.ws):
            self.reconnect_delay = self.reconnect_initial
            logger.info("WebSocket connection stable. Backoff reset.")

    async def _apply_backoff(self) -> None:
        jitter = random.uniform(0.8, 1.2)
        sleep_time = self.reconnect_delay * jitter
        logger.warning(f"Reconnecting in {sleep_time:.2f} seconds...")
        await asyncio.sleep(sleep_time)
        
        self.reconnect_delay = min(self.reconnect_delay * 2, self.reconnect_max)

    async def close(self) -> None:
        self.is_running = False
        if self.ws is not None and self._is_ws_open(self.ws):
            await self.ws.close()
            self.ws = None

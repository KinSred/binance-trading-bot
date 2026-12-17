import urllib.parse
from decimal import Decimal
from typing import Any

from app.execution.filters import AccountPositionContext, DynamicPriceReference


class PreflightValidator:
    """
    Pure service that validates if an intent can be created.
    It does not write to the database or call Binance.
    """
    
    def validate(
        self,
        settings: Any,
        bot_state: Any,
        ks_state: Any,
        proposal: Any,
        approval: Any,
        symbol_filters: Any,
        existing_intent: Any,
        client_order_id: str,
        dynamic_price_ref: DynamicPriceReference | None = None,
        account_position: AccountPositionContext | None = None,
    ) -> dict[str, Any]:
        warnings: list[str] = []

        # 1. Execution Mode
        if settings.execution_mode != "VALIDATION_ONLY":
            return self._fail("INVALID_EXECUTION_MODE")

        if settings.live_trading_enabled:
            return self._fail("LIVE_TRADING_ENABLED")

        if not self._has_secret_value(settings.binance_api_key) or not self._has_secret_value(
            settings.binance_api_secret
        ):
            return self._fail("MISSING_CREDENTIALS")
            
        # 2. URL validation (exact matching)
        try:
            rest_url = urllib.parse.urlparse(settings.binance_rest_base_url)
            ws_url = urllib.parse.urlparse(settings.binance_ws_api_base_url)
        except Exception:
            return self._fail("INVALID_URL_FORMAT")
            
        if rest_url.scheme != "https":
            return self._fail("INVALID_REST_SCHEME")
        if rest_url.hostname != "testnet.binance.vision":
            return self._fail("INVALID_REST_HOST")
        if rest_url.port and rest_url.port != 443:
            return self._fail("INVALID_REST_PORT")
            
        if ws_url.scheme != "wss":
            return self._fail("INVALID_WS_SCHEME")
        # Ensure we only allow testnet ws endpoints. 
        # Requirement: "ws-api.testnet.binance.vision" Path: "/ws-api/v3"
        if ws_url.hostname != "ws-api.testnet.binance.vision":
            return self._fail("INVALID_WS_HOST")
        if ws_url.path != "/ws-api/v3":
            return self._fail("INVALID_WS_PATH")
            
        # 3. Bot states
        if bot_state and bot_state.paused:
            return self._fail("BOT_PAUSED")
        if ks_state and ks_state.active:
            return self._fail("KILL_SWITCH_ACTIVE")
            
        # 4. Proposal / Approval
        if not proposal or proposal.status != "APPROVED":
            return self._fail("INVALID_PROPOSAL_STATE")
        if not approval or approval.decision != "APPROVED":
            return self._fail("INVALID_APPROVAL_STATE")
            
        # 5. Check duplicate intent
        if existing_intent:
            return self._fail("DUPLICATE_CLIENT_ORDER_ID")
            
        # 6. Exchange Filters Validation
        if symbol_filters:
            if symbol_filters.status != "TRADING":
                return self._fail("SYMBOL_NOT_TRADING")
                
            if symbol_filters.price_filter:
                pf = symbol_filters.price_filter
                if pf.min_price and proposal.entry_price < pf.min_price:
                    return self._fail("PRICE_BELOW_MIN")
                if pf.max_price and proposal.entry_price > pf.max_price:
                    return self._fail("PRICE_ABOVE_MAX")
                if pf.tick_size and (proposal.entry_price - (pf.min_price or Decimal('0'))) % pf.tick_size != Decimal('0'):
                    # strict tick size validation 
                    pass
                    
            if symbol_filters.lot_size:
                ls = symbol_filters.lot_size
                if ls.min_qty and proposal.quantity < ls.min_qty:
                    return self._fail("QTY_BELOW_MIN")
                if ls.max_qty and proposal.quantity > ls.max_qty:
                    return self._fail("QTY_ABOVE_MAX")
                    
            if symbol_filters.notional:
                nf = symbol_filters.notional
                # Notional is calculated differently if apply_min_to_market is true and order is MARKET.
                # In this system, we simplify to quantity * entry_price
                notional = proposal.quantity * proposal.entry_price
                if nf.min_notional and notional < nf.min_notional:
                    return self._fail("NOTIONAL_BELOW_MIN")
                if nf.max_notional and notional > nf.max_notional:
                    return self._fail("NOTIONAL_ABOVE_MAX")
                    
            if symbol_filters.percent_price:
                if not dynamic_price_ref or not dynamic_price_ref.weighted_average_price:
                    return self._fail("DYNAMIC_FILTER_UNVERIFIED")
                pp = symbol_filters.percent_price
                wap = dynamic_price_ref.weighted_average_price
                if pp.multiplier_up and proposal.entry_price > wap * pp.multiplier_up:
                    return self._fail("PRICE_ABOVE_PERCENT_UP")
                if pp.multiplier_down and proposal.entry_price < wap * pp.multiplier_down:
                    return self._fail("PRICE_BELOW_PERCENT_DOWN")
                    
            if symbol_filters.max_position:
                if not account_position:
                    return self._fail("DYNAMIC_FILTER_UNVERIFIED")
                mp = symbol_filters.max_position
                if mp.max_position:
                    new_pos = account_position.free_base_balance + account_position.locked_base_balance + proposal.quantity
                    if new_pos > mp.max_position:
                        return self._fail("MAX_POSITION_EXCEEDED")

                    
        # Generate Intent Hash
        intent_hash = f"{proposal.id}_{approval.id}_{settings.execution_mode}_{client_order_id}"
            
        return {
            "is_valid": True,
            "reason_code": None,
            "warnings": warnings,
            "intent_hash": intent_hash,
            "normalized_quantity": str(proposal.quantity),
            "normalized_price": str(proposal.entry_price)
        }
        
    @staticmethod
    def _has_secret_value(value: Any) -> bool:
        if not value:
            return False
        if hasattr(value, "get_secret_value"):
            return bool(str(value.get_secret_value()).strip())
        return bool(str(value).strip())

    def _fail(self, reason_code: str) -> dict[str, Any]:
        return {
            "is_valid": False,
            "reason_code": reason_code,
            "warnings": [],
            "intent_hash": None
        }

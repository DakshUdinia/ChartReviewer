from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict

from chart_rev.bus import EventBus
from chart_rev.config import config
from chart_rev.constants import ANALYSIS_RUNNING, ANALYSIS_STOPPED, BUY, SELL
from chart_rev.events import (
    AnalysisComplete,
    AnalysisStarted,
    SignalGenerated,
    StopLossUpdated,
)
from chart_rev.ingestion.kline_stream import KlineStream, KlineTick
from chart_rev.ingestion.microstructure import (
    MicroStructureFeed,
    MicroStructureSnapshot,
)
from chart_rev.ingestion.ohlcv import Candle, OHLCVFeed
from chart_rev.ingestion.sources.unified import UnifiedFeed
from chart_rev.ingestion.store import SymbolStore
from chart_rev.ingestion.ws_manager import WSManager
from chart_rev.outcomes import check_pending_predictions, CHECK_INTERVAL_S
from chart_rev.persistence import repo
from chart_rev.predictions import build_prediction_data
from chart_rev.signals.generator import SignalGenerator, SignalResult
from chart_rev.signals.learning.engine import LearningEngine

logger = logging.getLogger(__name__)


class ChartAnalysisEngine:
    def __init__(self) -> None:
        self.symbols = SymbolStore(config.symbols)
        self.ohlcv = OHLCVFeed()
        self.unified_feed = UnifiedFeed()
        self.generator = SignalGenerator()
        self.learning = LearningEngine()
        self.bus = EventBus()

        self._candle_cache: dict[str, dict[str, list[Candle]]] = defaultdict(lambda: defaultdict(list))
        self._micro_cache: dict[str, MicroStructureSnapshot | None] = {}
        self._analysis_task: asyncio.Task | None = None
        self._poll_task: asyncio.Task | None = None
        self._outcome_task: asyncio.Task | None = None
        self._running = False
        self._status = ANALYSIS_STOPPED
        # trailing stop state per symbol
        self._trail: dict[str, dict] = {}

        self.kline_stream = KlineStream(on_kline=self._on_kline)
        self.micro_feed = MicroStructureFeed(on_update=self._on_micro_update)
        self.ws = WSManager(on_tick=self._on_tick)

    def subscribe(self) -> asyncio.Queue:
        return self.bus.subscribe()

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.bus.unsubscribe(q)

    def _broadcast(self, event) -> None:
        self.bus.publish(event)

    def _on_tick(self, asset: str, price: float) -> None:
        symbol_map = {
            "btc": "BTCUSDT", "eth": "ETHUSDT", "sol": "SOLUSDT",
            "xrp": "XRPUSDT", "doge": "DOGEUSDT", "bnb": "BNBUSDT",
            "ada": "ADAUSDT", "avax": "AVAXUSDT", "link": "LINKUSDT",
            "matic": "MATICUSDT",
        }
        symbol = symbol_map.get(asset)
        if symbol:
            ctx = self.symbols.get(symbol)
            if ctx:
                ctx.last_spot = price

    def _on_kline(self, tick: KlineTick) -> None:
        candle = tick.as_candle()
        cache = self._candle_cache[tick.symbol][tick.interval]

        if tick.is_final:
            if cache and cache[-1].time == tick.time:
                cache[-1] = candle
            else:
                cache.append(candle)
            if len(cache) > 200:
                cache[:] = cache[-200:]
            asyncio.ensure_future(self._on_candle_close(tick.symbol, tick.interval))
        else:
            if cache and cache[-1].time == tick.time:
                cache[-1] = candle
            else:
                cache.append(candle)

    def _on_micro_update(self, snap: MicroStructureSnapshot) -> None:
        self._micro_cache[snap.symbol] = snap

    async def _on_candle_close(self, symbol: str, interval: str) -> None:
        if interval not in config.analysis.default_timeframes:
            return

        candles = self._candle_cache[symbol].get(interval, [])
        if len(candles) < 20:
            if interval == config.analysis.default_timeframes[0]:
                try:
                    result = await self.ohlcv.get_candles(symbol, interval, 200)
                    if result.candles:
                        self._candle_cache[symbol][interval] = result.candles
                        candles = result.candles
                except Exception:
                    pass
            if len(candles) < 20:
                return

        try:
            result = await self._evaluate(symbol)
            signal_id = None
            if result.direction != "NEUTRAL":
                self.symbols.set_signal(symbol, result)
                self._broadcast(SignalGenerated(
                    symbol=result.symbol,
                    direction=result.direction,
                    confidence=result.confidence,
                    entry=result.entry,
                    take_profit=result.take_profit_1,
                    stop_loss=result.stop_loss,
                ))

                try:
                    signal_id = await repo.save_signal({
                        "symbol": result.symbol,
                        "direction": result.direction,
                        "entry": result.entry,
                        "take_profit_1": result.take_profit_1,
                        "stop_loss": result.stop_loss,
                        "confidence": result.confidence,
                        "risk_reward_ratio": result.risk_reward_ratio,
                        "filters_passed": result.filters_passed,
                        "filters_failed": result.filters_failed,
                        "details": result.details,
                    })
                except Exception as e:
                    logger.warning("Failed to persist signal: %s", e)
            else:
                self._clear_trail(symbol)
            await self._save_prediction(result, signal_id)

            # trailing stop check regardless of new signal
            last = self.symbols.get(symbol)
            if last and last.current_signal and last.last_spot:
                sig = last.current_signal
                if hasattr(sig, 'direction') and sig.direction != "NEUTRAL":
                    new_sl = self._update_trail(
                        symbol, sig.direction, sig.entry,
                        last.last_spot, sig.stop_loss,
                    )
                    if new_sl is not None:
                        sig.stop_loss = new_sl
                        self._broadcast(StopLossUpdated(
                            symbol=symbol,
                            stop_loss=new_sl,
                            trail_pct=config.ta_sl.default.trailing_distance_pct,
                        ))
        except Exception as e:
            logger.error("Candle close eval failed for %s: %s", symbol, e)

    async def _evaluate(self, symbol: str) -> SignalResult:
        return await self.generator.evaluate(
            symbol,
            candle_cache=self._candle_cache.get(symbol, {}),
            micro_snap=self._micro_cache.get(symbol),
        )

    async def start_analysis(self) -> None:
        if self._running:
            return
        self._running = True
        self._status = ANALYSIS_RUNNING

        self.ws.start()
        if config.microstructure.enabled:
            self.micro_feed.start()
        self.kline_stream.start()

        self._poll_task = asyncio.create_task(self._poll_loop())
        self._outcome_task = asyncio.create_task(self._outcome_loop())
        logger.info("Analysis engine started (mode=%s)", config.bot.mode)

    async def stop_analysis(self) -> None:
        self._running = False
        self._status = ANALYSIS_STOPPED
        self.ws.stop()
        self.kline_stream.stop()
        self.micro_feed.stop()
        if self._poll_task:
            self._poll_task.cancel()
        if self._outcome_task:
            self._outcome_task.cancel()
        logger.info("Analysis engine stopped")

    async def _outcome_loop(self) -> None:
        while self._running:
            try:
                await check_pending_predictions(self.ohlcv)
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.warning("Outcome check error: %s", e)
            await asyncio.sleep(CHECK_INTERVAL_S)

    async def _poll_loop(self) -> None:
            try:
                await self._poll_one_cycle()
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.error("Poll cycle error: %s", e)
            await asyncio.sleep(config.analysis.poll_interval_s)

    async def _poll_one_cycle(self) -> None:
        start_ts = time.monotonic()
        symbols = self.symbols.active_symbols
        if not symbols:
            return

        self._broadcast(AnalysisStarted(symbols=len(symbols)))
        active = min(len(symbols), config.analysis.max_symbols)

        results = []
        for sym in symbols[:active]:
            try:
                r = await self._evaluate(sym)
                results.append(r)
            except Exception as e:
                logger.error("Eval failed for %s: %s", sym, e)

        non_neutral = [r for r in results if r and r.direction != "NEUTRAL"]
        active_symbols = {s for s, _ in [(r.symbol, r) for r in non_neutral]}
        for sym in symbols[:active]:
            if sym not in active_symbols:
                self._clear_trail(sym)

        signal_ids: dict[str, int] = {}
        for r in non_neutral:
            self.symbols.set_signal(r.symbol, r)
            self._broadcast(SignalGenerated(
                symbol=r.symbol,
                direction=r.direction,
                confidence=r.confidence,
                entry=r.entry,
                take_profit=r.take_profit_1,
                stop_loss=r.stop_loss,
            ))
            try:
                sid = await repo.save_signal({
                    "symbol": r.symbol,
                    "direction": r.direction,
                    "entry": r.entry,
                    "take_profit_1": r.take_profit_1,
                    "stop_loss": r.stop_loss,
                    "confidence": r.confidence,
                    "risk_reward_ratio": r.risk_reward_ratio,
                    "filters_passed": r.filters_passed,
                    "filters_failed": r.filters_failed,
                    "details": r.details,
                })
                signal_ids[r.symbol] = sid
            except Exception as e:
                logger.warning("Failed to persist poll signal: %s", e)

        for r in results:
            if r:
                await self._save_prediction(r, signal_ids.get(r.symbol))

        # trailing stop update for symbols with active signals
        for sym in symbols[:active]:
            ctx = self.symbols.get(sym)
            if ctx and ctx.current_signal and ctx.last_spot:
                sig = ctx.current_signal
                if hasattr(sig, 'direction') and sig.direction != "NEUTRAL":
                    new_sl = self._update_trail(
                        sym, sig.direction, sig.entry,
                        ctx.last_spot, sig.stop_loss,
                    )
                    if new_sl is not None:
                        sig.stop_loss = new_sl
                        self._broadcast(StopLossUpdated(
                            symbol=sym,
                            stop_loss=new_sl,
                            trail_pct=config.ta_sl.default.trailing_distance_pct,
                        ))

        duration = time.monotonic() - start_ts
        self._broadcast(AnalysisComplete(
            symbols_analyzed=len(symbols[:active]),
            signals_generated=len(non_neutral),
            duration_s=duration,
        ))

        try:
            await repo.record_analysis_run(
                len(symbols[:active]), len(non_neutral), duration,
            )
        except Exception as e:
            logger.warning("Failed to record analysis run: %s", e)

    def _update_trail(self, symbol: str, direction: str, entry: float,
                       current_price: float, current_sl: float) -> float | None:
        if not entry or not current_price:
            return None

        trail = self._trail.get(symbol)
        p = config.ta_sl.default

        if direction == BUY:
            best = trail["best"] if trail else entry
            if current_price > best:
                best = current_price
            gain_pct = (best - entry) / entry * 100
            if gain_pct >= p.trailing_activation_pct:
                new_sl = round(best * (1 - p.trailing_distance_pct / 100), 6)
                if new_sl > current_sl:
                    self._trail[symbol] = {"direction": BUY, "best": best,
                                            "sl": new_sl, "active": True}
                    return new_sl
        elif direction == SELL:
            best = trail["best"] if trail else entry
            if current_price < best:
                best = current_price
            gain_pct = (entry - best) / entry * 100
            if gain_pct >= p.trailing_activation_pct:
                new_sl = round(best * (1 + p.trailing_distance_pct / 100), 6)
                if current_sl and new_sl < current_sl:
                    self._trail[symbol] = {"direction": SELL, "best": best,
                                            "sl": new_sl, "active": True}
                    return new_sl

        if trail is None:
            self._trail[symbol] = {"direction": direction, "best": entry,
                                    "sl": current_sl, "active": False}
        else:
            trail["best"] = max(trail["best"], current_price) if direction == BUY else min(trail["best"], current_price)
        return None

    def _clear_trail(self, symbol: str) -> None:
        self._trail.pop(symbol, None)

    async def _save_prediction(self, result: SignalResult,
                                 signal_id: int | None = None) -> None:
        try:
            brain = self.generator.ai_brain
            data = build_prediction_data(
                signal=result,
                signal_id=signal_id,
                micro_snap=self._micro_cache.get(result.symbol),
                timeframe=config.filters.trend.primary_tf,
                ai_provider=brain.last_provider or None,
                ai_model=brain.last_model or None,
                ai_tokens_used=brain.last_tokens or None,
                price_at_prediction=result.entry,
            )
            await repo.save_prediction(data)
        except Exception as e:
            logger.warning("Failed to save prediction for %s: %s", result.symbol, e)

    async def run_backtest(self, symbol: str, start: str, end: str,
                           interval: str = "5m",
                           learning_passes: int | None = None) -> dict:
        from chart_rev.backtest.runner import BacktestRunner
        runner = BacktestRunner()
        result = await runner.run(symbol, start, end, interval, learning_passes)
        if result.metrics:
            try:
                await repo.save_backtest_run({
                    "symbol": result.symbol,
                    "start": result.start,
                    "end": result.end,
                    "interval": interval,
                    "total_candles": result.total_candles,
                    "signals_generated": result.signals_generated,
                    "trades_executed": result.trades_executed,
                    "win_rate": result.metrics.win_rate,
                    "profit_factor": result.metrics.profit_factor,
                    "sharpe_ratio": result.metrics.sharpe_ratio,
                    "max_drawdown_pct": result.metrics.max_drawdown_pct,
                    "avg_rr": result.metrics.avg_rr,
                    "total_pnl_pct": result.metrics.total_pnl_pct,
                    "learning_passes": result.learning_passes,
                    "param_history": result.param_history,
                })
            except Exception as e:
                logger.warning("Failed to save backtest run: %s", e)
        return {
            "symbol": result.symbol,
            "start": result.start,
            "end": result.end,
            "total_candles": result.total_candles,
            "signals": result.signals_generated,
            "trades": result.trades_executed,
            "metrics": {
                "win_rate": result.metrics.win_rate,
                "profit_factor": result.metrics.profit_factor,
                "sharpe_ratio": result.metrics.sharpe_ratio,
                "max_drawdown_pct": result.metrics.max_drawdown_pct,
                "avg_rr": result.metrics.avg_rr,
                "total_pnl_pct": result.metrics.total_pnl_pct,
            },
            "param_history": result.param_history,
            "errors": result.errors,
        }

    def get_status(self) -> dict:
        return {
            "status": self._status,
            "running": self._running,
            "symbols_total": len(config.symbols),
            "symbols_active": len(self.symbols.active_symbols),
            "learning": self.learning.get_status(),
            "mode": config.bot.mode,
        }

    async def shutdown(self) -> None:
        await self.stop_analysis()


_engine: ChartAnalysisEngine | None = None


def get_engine() -> ChartAnalysisEngine:
    global _engine
    if _engine is None:
        _engine = ChartAnalysisEngine()
    return _engine

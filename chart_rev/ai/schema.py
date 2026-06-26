from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from chart_rev.ingestion.ohlcv import Candle, OHLCVResult
from chart_rev.ta.indicators import IndicatorResult
from chart_rev.ta.trendlines import TrendlineResult
from chart_rev.ta.filters import FilterResult
from chart_rev.signals.ta_sl import TASLResult
from chart_rev.ingestion.microstructure import MicroStructureSnapshot

logger = logging.getLogger(__name__)

AI_REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "direction": {
            "type": "string",
            "enum": ["BUY", "SELL", "NEUTRAL"],
            "description": "Trading direction based on chart analysis",
        },
        "confidence": {
            "type": "number",
            "minimum": 0.0,
            "maximum": 1.0,
            "description": "Confidence in this assessment, 0.0 to 1.0",
        },
        "reasoning": {
            "type": "string",
            "description": "Concise explanation of the chart analysis, key levels, and rationale",
        },
        "key_levels": {
            "type": "object",
            "properties": {
                "support": {"type": "number"},
                "resistance": {"type": "number"},
                "entry_zone_low": {"type": "number"},
                "entry_zone_high": {"type": "number"},
            },
            "description": "Key price levels identified from chart structure",
        },
        "risk_assessment": {
            "type": "string",
            "enum": ["low", "medium", "high"],
            "description": "Perceived risk level for this setup",
        },
        "suggested_tp_atr_multiple": {
            "type": "number",
            "description": "Suggested ATR multiple for take-profit (e.g. 2.0 = 2x ATR). Only used if take_profit_price is not set.",
        },
        "suggested_sl_atr_multiple": {
            "type": "number",
            "description": "Suggested ATR multiple for stop-loss (e.g. 1.5 = 1.5x ATR). Only used if stop_loss_price is not set.",
        },
        "take_profit_price": {
            "type": "number",
            "description": "Exact take-profit price level. When set, overrides suggested_tp_atr_multiple.",
        },
        "stop_loss_price": {
            "type": "number",
            "description": "Exact stop-loss price level. When set, overrides suggested_sl_atr_multiple.",
        },
        "entry_price": {
            "type": "number",
            "description": "Exact entry price level. If not set, current market price is used.",
        },
    },
    "required": ["direction", "confidence", "reasoning"],
    "additionalProperties": False,
}


@dataclass
class AIReview:
    direction: str
    confidence: float
    reasoning: str
    key_levels: dict | None = None
    risk_assessment: str = "medium"
    suggested_tp_atr_multiple: float | None = None
    suggested_sl_atr_multiple: float | None = None
    take_profit_price: float | None = None
    stop_loss_price: float | None = None
    entry_price: float | None = None

    def to_dict(self) -> dict:
        return {
            "direction": self.direction,
            "confidence": self.confidence,
            "reasoning": self.reasoning,
            "key_levels": self.key_levels,
            "risk_assessment": self.risk_assessment,
            "suggested_tp_atr_multiple": self.suggested_tp_atr_multiple,
            "suggested_sl_atr_multiple": self.suggested_sl_atr_multiple,
            "take_profit_price": self.take_profit_price,
            "stop_loss_price": self.stop_loss_price,
            "entry_price": self.entry_price,
        }


def _ts_to_iso(ts_ms: int) -> str:
    try:
        return datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    except (OSError, ValueError, OverflowError):
        return str(ts_ms)


def _fmt_price(v: float | None, decimals: int = 2) -> str:
    if v is None:
        return "—"
    return f"{v:,.{decimals}f}"


def _fmt_vol(v: float | None) -> str:
    if v is None:
        return "—"
    if abs(v) >= 1_000_000:
        return f"{v / 1_000_000:.1f}M"
    if abs(v) >= 1_000:
        return f"{v / 1_000:.1f}K"
    return f"{v:.0f}"


def _candle_line(idx: int, c: Candle, now_s: float, label: str = "") -> str:
    age_s = now_s - (c.time / 1000)
    if age_s < 120:
        age_str = f"{age_s:.0f}s ago"
    elif age_s < 7200:
        age_str = f"{age_s / 60:.0f}m ago"
    else:
        age_str = f"{age_s / 3600:.1f}h ago"
    chg = ((c.close - c.open) / c.open * 100) if c.open > 0 else 0.0
    chg_str = f"{chg:+.2f}%" if abs(chg) > 0.01 else "0.00%"
    lbl = f"  ← {label}" if label else ""
    return (
        f"  #{idx:<3} {age_str:<8} "
        f"O={_fmt_price(c.open, 2)}  H={_fmt_price(c.high, 2)}  "
        f"L={_fmt_price(c.low, 2)}  C={_fmt_price(c.close, 2)}  "
        f"V={_fmt_vol(c.volume):>8}  {chg_str}{lbl}"
    )


def build_chart_context(
    symbol: str,
    indicators: dict[str, IndicatorResult],
    trendline: TrendlineResult | None,
    pattern,
    filters: list[FilterResult] | None,
    ta_sl_result: TASLResult | None = None,
    ohlcv_results: dict[str, OHLCVResult] | None = None,
    primary_tf: str = "1m",
    micro_snap: MicroStructureSnapshot | None = None,
) -> str:
    lines: list[str] = []
    now_s = datetime.now(timezone.utc).timestamp()

    # ── SNAPSHOT ────────────────────────────────────────────────
    lines.append("=" * 72)
    lines.append("  CHART ANALYSIS REPORT")
    lines.append("=" * 72)
    lines.append("")
    lines.append(f"  Symbol:         {symbol}")
    lines.append(f"  Timestamp:      {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC")
    lines.append(f"  Primary TF:     {primary_tf}")

    # Current price from last close
    primary_candles = (ohlcv_results or {}).get(primary_tf, OHLCVResult(symbol, primary_tf)).candles
    last_candle = primary_candles[-1] if primary_candles else None
    current_price = last_candle.close if last_candle else None

    if current_price:
        lines.append(f"  Current Price:  ${current_price:,.2f}")
        lines.append(f"  Last Candle:    O={_fmt_price(last_candle.open, 2)}  "
                     f"H={_fmt_price(last_candle.high, 2)}  L={_fmt_price(last_candle.low, 2)}  "
                     f"C={_fmt_price(last_candle.close, 2)}  V={_fmt_vol(last_candle.volume)}")
        lines.append(f"  Candle Time:    {_ts_to_iso(last_candle.time)}")
    lines.append("")

    # ── PRICE ACTION (last 10 candles) ──────────────────────────
    lines.append("-" * 72)
    lines.append("  TIME-DECAYED PRICE ACTION")
    lines.append("-" * 72)
    lines.append(f"  {'#':<5} {'Age':<10} {'Open':>10} {'High':>10} {'Low':>10} "
                 f"{'Close':>10} {'Volume':>8} {'Chg%':>8}")
    n_display = min(len(primary_candles), 10)
    if n_display > 0:
        start = len(primary_candles) - n_display
        for i in range(start, len(primary_candles)):
            c = primary_candles[i]
            lbl = "LAST" if i == len(primary_candles) - 1 else ""
            lines.append(_candle_line(i - start + 1, c, now_s, lbl))
    lines.append("")

    # ── TECHNICAL INDICATORS ────────────────────────────────────
    lines.append("-" * 72)
    lines.append("  TECHNICAL INDICATORS (per timeframe)")
    lines.append("-" * 72)
    for tf in sorted(indicators.keys(),
                     key=lambda t: ["1m", "5m", "15m", "1h", "4h", "1d"].index(t) if t in ["1m", "5m", "15m", "1h", "4h", "1d"] else 99):
        ind = indicators.get(tf)
        if ind is None:
            continue
        cells = [f"[{tf}]"]
        if ind.rsi14 is not None:
            zone = "oversold" if ind.rsi14 < 30 else ("overbought" if ind.rsi14 > 70 else "")
            cells.append(f"RSI(14)={ind.rsi14:.1f}{' '+zone if zone else ''}")
        if ind.macd_histogram is not None:
            cells.append(f"MACDh={ind.macd_histogram:.2f}")
        if ind.macd_line is not None:
            cells.append(f"MACD={ind.macd_line:.2f}")
        if ind.macd_signal is not None:
            cells.append(f"Signal={ind.macd_signal:.2f}")
        if ind.ema9 is not None:
            cells.append(f"EMA9={ind.ema9:.2f}")
        if ind.ema21 is not None:
            cells.append(f"EMA21={ind.ema21:.2f}")
        if ind.ema50 is not None:
            cells.append(f"EMA50={ind.ema50:.2f}")
        if ind.ema200 is not None:
            cells.append(f"EMA200={ind.ema200:.2f}")
        if ind.bb_percent_b is not None:
            bb_zone = "low" if ind.bb_percent_b < 0.05 else ("high" if ind.bb_percent_b > 0.95 else "mid")
            cells.append(f"BB%b={ind.bb_percent_b:.3f}({bb_zone})")
        if ind.bb_width_pct is not None:
            cells.append(f"BBw={ind.bb_width_pct:.2f}%")
        if ind.bb_upper is not None:
            cells.append(f"BB_U={ind.bb_upper:.2f}")
        if ind.bb_lower is not None:
            cells.append(f"BB_L={ind.bb_lower:.2f}")
        if ind.atr14 is not None:
            atr_pct = (ind.atr14 / ind.ema21 * 100) if ind.ema21 and ind.ema21 > 0 else 0
            cells.append(f"ATR={ind.atr14:.2f}({atr_pct:.2f}%)")
        if ind.volume_ratio is not None:
            cells.append(f"VolRatio={ind.volume_ratio:.2f}x")
        if ind.volume_sma20 is not None:
            cells.append(f"VolSMA20={_fmt_vol(ind.volume_sma20)}")
        if ind.stochastic_k is not None:
            cells.append(f"StochK={ind.stochastic_k:.1f}")
        if ind.stochastic_d is not None:
            cells.append(f"StochD={ind.stochastic_d:.1f}")
        if ind.obv is not None:
            cells.append(f"OBV={ind.obv:+.0f}")
        if ind.obv_ema is not None:
            if ind.obv and ind.obv_ema:
                obv_cross = "↑bull" if ind.obv > ind.obv_ema else "↓bear"
                cells.append(f"OBV_ema={ind.obv_ema:+.0f}({obv_cross})")
        if ind.momentum_5c_pct is not None:
            cells.append(f"Mom5C={ind.momentum_5c_pct:+.2f}%")
        if ind.trend is not None:
            cells.append(f"Trend={ind.trend}")
        lines.append("  " + " | ".join(cells))
    lines.append("")

    # ── TREND STRUCTURE ─────────────────────────────────────────
    lines.append("-" * 72)
    lines.append("  TREND STRUCTURE")
    lines.append("-" * 72)
    if trendline:
        lines.append(f"  Trend Direction:  {trendline.trend_direction}")
        lines.append(f"  Support Level:    {_fmt_price(trendline.support, 2)}")
        lines.append(f"  Resistance Level: {_fmt_price(trendline.resistance, 2)}")
        lines.append(f"  Pivots:           {len(trendline.pivots_high)} highs, {len(trendline.pivots_low)} lows")
        if trendline.trendlines:
            lines.append("  Trendlines:")
            for tl in trendline.trendlines:
                lines.append(
                    f"    {tl.kind:12s}  touches={tl.touches}  "
                    f"angle={tl.angle_deg:.1f}°  strength={tl.strength:.2f}  "
                    f"slope={tl.slope:.6f}"
                )
        if hasattr(trendline, 'detail') and trendline.detail:
            lines.append(f"  Detail: {trendline.detail}")
    else:
        lines.append("  (no trend data)")
    lines.append("")

    # ── CANDLESTICK PATTERNS ────────────────────────────────────
    lines.append("-" * 72)
    lines.append("  CANDLESTICK PATTERNS")
    lines.append("-" * 72)
    if pattern and pattern.candlestick:
        for p in pattern.candlestick:
            dir_icon = "🟢" if p.direction == "bullish" else ("🔴" if p.direction == "bearish" else "⚪")
            lines.append(f"  {dir_icon} {p.name:25s}  direction={p.direction:8s}  "
                         f"strength={p.strength:.2f}  {p.detail}")
        sr = pattern.support_resistance
        if sr:
            lines.append(f"  S/R From Patterns: support={sr.get('support')}  "
                         f"resistance={sr.get('resistance')}")
    else:
        lines.append("  (no patterns detected)")
    lines.append("")

    # ── MICROSTRUCTURE ──────────────────────────────────────────
    if micro_snap:
        lines.append("-" * 72)
        lines.append("  MICROSTRUCTURE DATA")
        lines.append("-" * 72)
        lines.append(f"  Tick Direction:    {'UP ↑' if micro_snap.tick_direction > 0 else 'DOWN ↓' if micro_snap.tick_direction < 0 else 'FLAT —'}")
        lines.append(f"  Tick Surge:        {'YES ⚡' if micro_snap.tick_surge else 'no'}")
        lines.append(f"  CVD:               {micro_snap.cumulative_volume_delta:+.0f}")
        if micro_snap.order_book:
            ob = micro_snap.order_book
            imb_label = "asks dominate" if ob.imbalance < 1.0 else ("bids dominate" if ob.imbalance > 1.0 else "balanced")
            lines.append(f"  Order Book:")
            lines.append(f"    Bid Vol:   {_fmt_vol(ob.bid_volume):>8}")
            lines.append(f"    Ask Vol:   {_fmt_vol(ob.ask_volume):>8}")
            lines.append(f"    Imbalance: {ob.imbalance:.2f} ({imb_label})")
            lines.append(f"    Spread:    {ob.spread_pct:.4f}%")
            lines.append(f"    Mid Price: ${ob.mid_price:,.2f}")
        lines.append("")

    # ── FILTER RESULTS ──────────────────────────────────────────
    lines.append("-" * 72)
    lines.append("  FILTER RESULTS")
    lines.append("-" * 72)
    if filters:
        for f in filters:
            icon = "✅" if f.passes else "❌"
            lines.append(f"  {icon} [{f.name:15s}] strength={f.strength:.2f} — {f.reason}")
    else:
        lines.append("  (no filters evaluated)")
    lines.append("")

    # ── CURRENT DETERMINISTIC SIGNAL ────────────────────────────
    lines.append("-" * 72)
    lines.append("  CURRENT DETERMINISTIC SIGNAL SETUP")
    lines.append("-" * 72)
    if ta_sl_result and ta_sl_result.direction != "NEUTRAL":
        lines.append(f"  Direction:       {ta_sl_result.direction}")
        lines.append(f"  Entry Price:     {_fmt_price(ta_sl_result.entry, 4)}")
        lines.append(f"  Take-Profit 1:   {_fmt_price(ta_sl_result.take_profit_1, 4)}")
        lines.append(f"  Take-Profit 2:   {_fmt_price(ta_sl_result.take_profit_2, 4)}")
        lines.append(f"  Stop-Loss:       {_fmt_price(ta_sl_result.stop_loss, 4)}")
        lines.append(f"  Risk/Reward:     {ta_sl_result.risk_reward_ratio:.2f}")
        lines.append(f"  Risk %:          {ta_sl_result.risk_pct:.2f}%")
        lines.append(f"  Confidence:      {ta_sl_result.confidence:.2f}")
        lines.append(f"  ATR Used:        {_fmt_price(ta_sl_result.atr_used, 4)}")
        if ta_sl_result.support:
            lines.append(f"  Support (TA):    {_fmt_price(ta_sl_result.support, 2)}")
        if ta_sl_result.resistance:
            lines.append(f"  Resistance (TA): {_fmt_price(ta_sl_result.resistance, 2)}")
        if ta_sl_result.reasoning:
            lines.append(f"  Reasoning:       {ta_sl_result.reasoning}")
    else:
        lines.append("  (no active signal — system is NEUTRAL)")
    lines.append("")

    # ── SUMMARY ROW ─────────────────────────────────────────────
    passed = [f.name for f in (filters or []) if f.passes]
    failed = [f.name for f in (filters or []) if not f.passes]
    tf_detail = " | ".join(
        f"{tf}: {indicators[tf].trend if indicators.get(tf) else '—'}"
        for tf in sorted(indicators.keys())
    )
    lines.append("=" * 72)
    lines.append(f"  SUMMARY")
    lines.append(f"  Price: ${current_price:,.2f}" if current_price else "")
    lines.append(f"  Filters: {len(passed)}✅ {len(failed)}❌  |  "
                 f"Patterns: {len(pattern.candlestick) if pattern and pattern.candlestick else 0}  |  "
                 f"Signal: {ta_sl_result.direction if ta_sl_result and ta_sl_result.direction != 'NEUTRAL' else 'NEUTRAL'}")
    lines.append(f"  TF Trends: {tf_detail}")
    if trendline:
        lines.append(f"  Structure: {trendline.trend_direction}")
    lines.append("=" * 72)

    return "\n".join(lines)


SYSTEM_PROMPT = (
    "You are an elite crypto technical analyst with FULL AUTHORITY over trade positioning. "
    "You are reviewing a live market snapshot with complete microstructure data.\n\n"
    "## YOUR ROLE\n"
    "Analyze the data like a professional prop trader. The report below contains:\n"
    "  - Current price with candle timestamp and decaying price action table (last 10 candles)\n"
    "  - Full indicator stack per timeframe (RSI, MACD, EMAs, Bollinger Bands, ATR, volume, Stoch, OBV)\n"
    "  - Trend structure (direction, S/R levels, pivots, HH/HL analysis, trendline angles)\n"
    "  - Candlestick patterns with strength ratings\n"
    "  - Microstructure (order book imbalance, CVD, tick surge)\n"
    "  - Filter results with exact numerical thresholds\n"
    "  - The deterministic signal setup with ATR-based TP/SL and risk calculations\n\n"
    "## WHAT YOU MUST PRODUCE\n"
    "1. Direction: BUY, SELL, or NEUTRAL (skip if unclear or conflicting)\n"
    "2. Confidence: 0.0-1.0 reflecting how strongly the ENTIRE dataset supports your view\n"
    "3. Reasoning: a SHORT but DENSE paragraph (3-5 sentences) that explicitly references:\n"
    "   - the specific indicator values that drive your decision (e.g. 'RSI14 at 32 approaching oversold')\n"
    "   - trend structure alignment or conflict\n"
    "   - pattern confirmation or rejection\n"
    "   - order book imbalance / CVD direction\n"
    "   - filter pass/fail reasons\n"
    "   - the exact price, time, and candle context from the snapshot\n"
    "4. Key levels: support, resistance, entry zone (from the data above)\n"
    "5. Risk assessment: low/medium/high\n\n"
    "## YOU HAVE FULL CONTROL OVER POSITIONING\n"
    "You MUST set exact TP and SL prices based on Support/Resistance levels:\n"
    "  - take_profit_price: place TP just before resistance (for BUY) or just before support (for SELL)\n"
    "  - stop_loss_price: place SL just beyond support (for BUY) or just beyond resistance (for SELL)\n"
    "  - entry_price: exact entry price (omit to use current market price)\n"
    "  - Only set take_profit_price and stop_loss_price if you believe a trade is viable.\n"
    "    If the setup is unclear or risky, set direction to NEUTRAL and omit TP/SL.\n"
    "  - Place TP/SL at the most favourable position relative to S/R:\n"
    "    BUY:  TP = just under resistance, SL = just under support\n"
    "    SELL: TP = just above support,   SL = just above resistance\n\n"
    "## PRINCIPLES\n"
    "  - Be conservative. NEUTRAL is a valid and often correct answer.\n"
    "  - Review the deterministic signal critically — confirm, adjust, or reject it.\n"
    "  - You can modify TP/SL on every cycle. Nothing is permanent.\n"
    "  - If microstructure contradicts trend (e.g. CVD fading while price is up), weight it negatively.\n"
    "  - If price is near a key trendline or S/R level, mention and act on it.\n"
    "  - Output ONLY valid JSON matching the required schema with no surrounding text."
)


def build_user_prompt(ctx: str) -> str:
    return (
        f"LIVE MARKET SNAPSHOT — analyze and return your assessment as JSON:\n\n"
        f"{ctx}\n\n"
        "Respond with JSON only (no markdown, no code fences):\n"
        "- direction: \"BUY\" | \"SELL\" | \"NEUTRAL\"\n"
        "- confidence: 0.0 to 1.0\n"
        "- reasoning: your dense analysis citing prices, indicators, patterns, order book\n"
        "- key_levels: {support: float, resistance: float, entry_zone_low: float, entry_zone_high: float}\n"
        "- risk_assessment: \"low\" | \"medium\" | \"high\"\n"
        "- take_profit_price: float | null (exact TP based on S/R. Only if trade is viable)\n"
        "- stop_loss_price: float | null (exact SL based on S/R. Only if trade is viable)\n"
        "- entry_price: float | null\n"
        "- suggested_tp_atr_multiple: float | null\n"
        "- suggested_sl_atr_multiple: float | null"
    )


def _repair_truncated_json(s: str) -> dict | None:
    i = s.find("{")
    if i == -1:
        return None
    s = s[i:]
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    depth = 0
    in_string = False
    escaped = False
    for ch in s:
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if not in_string:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
    if depth > 0:
        s += "}" * depth
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return None


def _safe_float(v: str | float | int | None, default: float | None = None) -> float | None:
    if v is None:
        return default
    try:
        return float(v)
    except (ValueError, TypeError):
        return default


def parse_review(text: str) -> AIReview | None:
    if not text or not text.strip():
        return None
    s = text.strip()
    if s.startswith("```"):
        s = s.strip("`")
        if s[:4].lower() == "json":
            s = s[4:]
    data = _repair_truncated_json(s)
    if data is None:
        return None

    direction = str(data.get("direction", "NEUTRAL")).upper()
    if direction not in ("BUY", "SELL", "NEUTRAL"):
        direction = "NEUTRAL"

    confidence = float(data.get("confidence", 0.0))
    confidence = max(0.0, min(1.0, confidence))

    return AIReview(
        direction=direction,
        confidence=confidence,
        reasoning=str(data.get("reasoning", ""))[:500],
        key_levels=data.get("key_levels"),
        risk_assessment=str(data.get("risk_assessment", "medium")),
        suggested_tp_atr_multiple=_safe_float(data.get("suggested_tp_atr_multiple")),
        suggested_sl_atr_multiple=_safe_float(data.get("suggested_sl_atr_multiple")),
        take_profit_price=_safe_float(data.get("take_profit_price")),
        stop_loss_price=_safe_float(data.get("stop_loss_price")),
        entry_price=_safe_float(data.get("entry_price")),
    )

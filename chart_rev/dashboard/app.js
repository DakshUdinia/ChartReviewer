const API = '';
let currentSymbol = 'BTCUSDT';
let currentTF = '1';
let tvWidget = null;
let ws = null;
let drawingIds = [];

const TV_TF_MAP = {
  '1m':  '1',
  '5m':  '5',
};

function init() {
  fetchStatus();
  fetchSymbols();
  fetchIndicators();
  fetchSymbolDetail();
  try { initTradingView(); } catch(e) { console.warn('initTradingView:', e); }
  initWS();
  setupEvents();
  setInterval(fetchSymbols, 15000);
  setInterval(fetchSymbolDetail, 5000);
}

function fetchStatus() {
  fetch(`${API}/api/status`)
    .then(r => r.json())
    .then(d => {
      const el = document.getElementById('status-text');
      el.textContent = d.running ? 'Running' : 'Stopped';
      document.getElementById('status-dot').className = d.running ? 'dot-green' : 'dot-red';
      document.getElementById('signal-count').textContent =
        (d.symbols_active || 0) + ' active';
      if (d.learning) {
        document.getElementById('lrn-version').textContent = 'v' + (d.learning.version || 0);
        document.getElementById('lrn-trades').textContent = d.learning.total_trades || 0;
        document.getElementById('lrn-wr').textContent =
          ((d.learning.win_rate || 0) * 100).toFixed(1) + '%';
        document.getElementById('learn-version').textContent =
          'v' + (d.learning.version || 0);
      }
    })
    .catch(e => { console.warn('fetchStatus:', e); });
}

function fetchSymbols() {
  fetch(`${API}/api/symbols`)
    .then(r => r.json())
    .then(d => {
      const list = document.getElementById('symbol-list');
      list.innerHTML = '';
      (d.symbols || []).forEach(s => {
        const li = document.createElement('li');
        li.dataset.symbol = s.symbol;
        if (s.symbol === currentSymbol) li.className = 'active';
        const sig = s.current_signal || {};
        const dir = sig.direction || '—';
        const dirCls = dir === 'BUY' ? 'up' : dir === 'SELL' ? 'down' : '';
        li.innerHTML = `<span>${s.symbol}</span><span class="sym-dir ${dirCls}">${dir}</span>`;
        li.onclick = () => selectSymbol(s.symbol);
        list.appendChild(li);
      });
    })
    .catch(e => { console.warn('fetchSymbols:', e); });
}

function selectSymbol(sym) {
  currentSymbol = sym;
  document.querySelectorAll('#symbol-list li').forEach(li => {
    li.className = li.dataset.symbol === sym ? 'active' : '';
  });
  document.getElementById('chart-symbol').textContent = sym;
  initTradingView();
  fetchIndicators();
  fetchSymbolDetail();
}

function clearDrawings() {
  if (!tvWidget) return;
  try {
    const chart = tvWidget.chart();
    if (!chart) return;
    drawingIds.forEach(id => {
      try { chart.removeEntity(id); } catch(e) {}
    });
  } catch(e) {}
  drawingIds = [];
}

function drawChartDrawings() {
  if (!tvWidget) return;
  const chart = tvWidget.chart();
  if (!chart) return;

  const tf = Object.keys(TV_TF_MAP).find(k => TV_TF_MAP[k] === currentTF) || '1m';
  const url = `${API}/api/chart-drawings/${currentSymbol}?interval=${tf}`;

  clearDrawings();

  fetch(url)
    .then(r => r.json())
    .then(data => {
      const chart = tvWidget.chart();
      if (!chart) return;

      // Trendlines
      (data.trendlines || []).forEach(tl => {
        try {
          const isUp = tl.kind === 'support' || tl.kind === 'uptrend';
          const color = isUp ? '#3fb950' : '#f85149';
          const id = chart.createShape(
            { time: tl.p1.time, price: tl.p1.price },
            {
              shape: 'trend_line',
              points: [{ time: tl.p2.time, price: tl.p2.price }],
              lock: true,
              disableSelection: true,
              overrides: {
                linecolor: color,
                linewidth: 2,
                linestyle: tl.kind === 'horizontal' ? 2 : 0,
              },
            }
          );
          if (id) drawingIds.push(id);
        } catch(e) {
          console.warn('trendline draw failed:', e);
        }
      });

      // Horizontal levels + labels
      (data.levels || []).forEach(level => {
        try {
          const time = data.ts || Math.floor(Date.now() / 1000);
          const price = level.price;
          let color = '#8b949e';

          if (level.kind === 'support') color = '#3fb950';
          else if (level.kind === 'resistance') color = '#f0883e';
          else if (level.kind === 'take_profit') color = '#58a6ff';
          else if (level.kind === 'stop_loss') color = '#f85149';
          else if (level.kind === 'entry_zone') color = '#d2a8ff';

          const id = chart.createShape(
            { time: time, price: price },
            {
              shape: 'horizontal_line',
              lock: true,
              disableSelection: true,
              overrides: {
                linecolor: color,
                linewidth: 1,
                linestyle: 2,
              },
            }
          );
          if (id) {
            drawingIds.push(id);
            if (level.label) {
              const lid = chart.createShape(
                { time: time, price: price },
                {
                  shape: 'price_label',
                  text: level.label,
                  lock: true,
                  disableSelection: true,
                  overrides: {
                    color: color,
                    textColor: '#ffffff',
                    fontsize: 10,
                  },
                }
              );
              if (lid) drawingIds.push(lid);
            }
          }
        } catch(e) {
          console.warn('level draw failed:', e);
        }
      });

      // Entry zone as rectangle if price_low/price_high present
      (data.levels || []).filter(l => l.kind === 'entry_zone' && l.price_low != null && l.price_high != null).forEach(zone => {
        try {
          const time = data.ts || Math.floor(Date.now() / 1000);
          const id = chart.createShape(
            { time: time, price: zone.price_high },
            {
              shape: 'rectangle',
              points: [{ time: time + 60, price: zone.price_low }],
              lock: true,
              disableSelection: true,
              overrides: {
                color: '#d2a8ff',
                backgroundColor: '#d2a8ff20',
                linewidth: 0,
              },
            }
          );
          if (id) drawingIds.push(id);
        } catch(e) {}
      });
    })
    .catch(e => { console.warn('drawChartDrawings fetch:', e); });
}

function initTradingView() {
  const container = document.getElementById('tv-chart');
  if (!container) return;

  if (tvWidget) {
    try { tvWidget.remove(); } catch(e) {}
    tvWidget = null;
  }

  container.innerHTML = '';

  const tvSymbol = 'BINANCE:' + currentSymbol;

  tvWidget = new TradingView.widget({
    container_id: 'tv-chart',
    symbol: tvSymbol,
    interval: TV_TF_MAP[currentTF] || '1',
    timezone: 'Etc/UTC',
    theme: 'dark',
    style: '1',
    locale: 'en',
    toolbar_bg: '#161b22',
    enable_publishing: false,
    allow_symbol_change: false,
    hide_top_toolbar: false,
    hide_side_toolbar: false,
    save_image: false,
    studies: [
      'RSI@tv-basicstudies',
      'MACD@tv-basicstudies',
      'BB@tv-basicstudies',
    ],
    studies_overrides: {},
    overrides: {
      'mainSeriesProperties.style': '1',
      'paneProperties.background': '#0d1117',
      'paneProperties.vertGridProperties.color': '#21262d',
      'paneProperties.horzGridProperties.color': '#21262d',
      'symbolWatermarkProperties.transparency': '90',
    },
    disabled_features: [
      'use_localstorage_for_settings',
      'header_saveload',
      'header_compare',
      'header_screenshot',
    ],
    enabled_features: [],
    autosize: true,
  });

  tvWidget.onChartReady(() => {
    drawChartDrawings();
  });
}

function fetchIndicators() {
  const tf = Object.keys(TV_TF_MAP).find(k => TV_TF_MAP[k] === currentTF) || '1m';
  fetch(`${API}/api/indicators/${currentSymbol}?interval=${tf}`)
    .then(r => r.json())
    .then(d => {
      const ind = d.indicators || {};
      document.getElementById('ind-rsi').textContent = ind.rsi14 != null ? ind.rsi14 : '—';
      document.getElementById('ind-macd').textContent =
        ind.macd_histogram != null ? ind.macd_histogram.toFixed(4) : '—';
      document.getElementById('ind-ema9').textContent = ind.ema9 || '—';
      document.getElementById('ind-ema21').textContent = ind.ema21 || '—';
      document.getElementById('ind-bb').textContent =
        ind.bb_percent_b != null ? ind.bb_percent_b.toFixed(2) : '—';
      document.getElementById('ind-atr').textContent = ind.atr14 || '—';
      document.getElementById('ind-vol').textContent = ind.volume_ratio || '—';
      const trend = ind.trend || '—';
      const trendEl = document.getElementById('ind-trend');
      trendEl.textContent = trend;
      trendEl.style.color = trend === 'bullish' ? '#3fb950' : trend === 'bearish' ? '#f85149' : '#8b949e';
    })
    .catch(e => { console.warn('fetchIndicators:', e); });
}

function fetchSymbolDetail() {
  fetch(`${API}/api/symbol/${currentSymbol}`)
    .then(r => r.json())
    .then(d => {
      const dir = d.direction || 'NEUTRAL';
      const dirEl = document.getElementById('sig-dir');
      dirEl.textContent = dir;
      dirEl.className = dir === 'BUY' ? 'up' : dir === 'SELL' ? 'down' : 'neutral';

      document.getElementById('sig-conf').textContent =
        d.confidence ? (d.confidence * 100).toFixed(0) + '%' : '—';
      document.getElementById('sig-entry').textContent =
        d.entry ? '$' + Number(d.entry).toFixed(4) : '—';
      document.getElementById('sig-tp').textContent =
        d.take_profit_1 ? 'TP ' + Number(d.take_profit_1).toFixed(4) : '—';
      document.getElementById('sig-sl').textContent =
        d.stop_loss ? 'SL ' + Number(d.stop_loss).toFixed(4) : '—';
      document.getElementById('sig-rr').textContent =
        d.risk_reward_ratio ? 'RR ' + d.risk_reward_ratio : '—';
      document.getElementById('sig-detail').textContent =
        (d.details || '') + (d.ai_review ? ' | Gemini' : '');

      if (d.trend_direction) {
        document.getElementById('sig-detail').textContent =
          'Trend: ' + d.trend_direction + ' | ' + (d.details || '')
          + (d.ai_review ? ' | Gemini' : '');
      }

      // AI report panel
      const panel = document.getElementById('ai-report-panel');
      const reasoningEl = document.getElementById('ai-reasoning');
      const levelsEl = document.getElementById('ai-key-levels');
      const confBadge = document.getElementById('ai-confidence-badge');
      const riskBadge = document.getElementById('ai-risk-badge');
      const modelBadge = document.getElementById('ai-model-badge');
      const tpBadge = document.getElementById('ai-tp-badge');
      const slBadge = document.getElementById('ai-sl-badge');

      if (d.ai_review && d.ai_review.reasoning) {
        reasoningEl.textContent = d.ai_review.reasoning;
        modelBadge.textContent = d.ai_model || (d.ai_review ? 'AI' : '');
        confBadge.textContent = (d.ai_review.confidence * 100).toFixed(0) + '%';
        confBadge.style.background = d.ai_review.confidence > 0.6 ? '#3fb95033' : d.ai_review.confidence > 0.3 ? '#d2992233' : '#f8514933';
        confBadge.style.color = d.ai_review.confidence > 0.6 ? '#3fb950' : d.ai_review.confidence > 0.3 ? '#d29922' : '#f85149';
        riskBadge.textContent = 'Risk: ' + (d.ai_review.risk_assessment || '—');
        riskBadge.style.background = d.ai_review.risk_assessment === 'low' ? '#3fb95022' : d.ai_review.risk_assessment === 'medium' ? '#d2992222' : '#f8514922';
        riskBadge.style.color = d.ai_review.risk_assessment === 'low' ? '#3fb950' : d.ai_review.risk_assessment === 'medium' ? '#d29922' : '#f85149';

        if (d.ai_review.take_profit_price && d.direction !== 'NEUTRAL') {
          tpBadge.textContent = 'TP $' + Number(d.ai_review.take_profit_price).toFixed(4);
          tpBadge.style.display = 'inline-block';
        } else {
          tpBadge.style.display = 'none';
        }
        if (d.ai_review.stop_loss_price && d.direction !== 'NEUTRAL') {
          slBadge.textContent = 'SL $' + Number(d.ai_review.stop_loss_price).toFixed(4);
          slBadge.style.display = 'inline-block';
        } else {
          slBadge.style.display = 'none';
        }

        let levels = [];
        if (d.ai_review.key_levels) {
          const kl = d.ai_review.key_levels;
          if (kl.support) levels.push('Support: $' + Number(kl.support).toFixed(2));
          if (kl.resistance) levels.push('Resistance: $' + Number(kl.resistance).toFixed(2));
          if (kl.entry_zone_low && kl.entry_zone_high) levels.push('Entry: $' + Number(kl.entry_zone_low).toFixed(2) + ' – $' + Number(kl.entry_zone_high).toFixed(2));
        }
        levelsEl.textContent = levels.join('  |  ');
        panel.style.display = 'block';
      } else {
        panel.style.display = 'none';
      }
    })
    .catch(e => { console.warn('fetchSymbolDetail:', e); });
}

function initWS() {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  ws = new WebSocket(`${proto}//${location.host}/ws`);
  ws.onmessage = (evt) => {
    try {
      const msg = JSON.parse(evt.data);
      if (msg.type === 'signal') {
        if (msg.symbol === currentSymbol) {
          const dir = msg.direction || 'NEUTRAL';
          const dirEl = document.getElementById('sig-dir');
          dirEl.textContent = dir;
          dirEl.className = dir === 'BUY' ? 'up' : dir === 'SELL' ? 'down' : 'neutral';
          document.getElementById('sig-conf').textContent =
            msg.confidence ? (msg.confidence * 100).toFixed(0) + '%' : '—';
          if (msg.take_profit) {
            document.getElementById('sig-tp').textContent = 'TP ' + Number(msg.take_profit).toFixed(4);
          }
          if (msg.stop_loss) {
            document.getElementById('sig-sl').textContent = 'SL ' + Number(msg.stop_loss).toFixed(4);
          }
        }
        fetchSymbols();
        fetchStatus();
        fetchSymbolDetail();
        drawChartDrawings();
      }
      if (msg.type === 'sl_updated') {
        if (msg.symbol === currentSymbol) {
          document.getElementById('sig-sl').textContent = 'SL ' + Number(msg.stop_loss).toFixed(4);
          drawChartDrawings();
        }
      }
      if (msg.type === 'learning') {
        document.getElementById('lrn-version').textContent = 'v' + (msg.version || 0);
        document.getElementById('learn-version').textContent = 'v' + (msg.version || 0);
      }
    } catch(e) {}
  };
  ws.onclose = () => setTimeout(initWS, 3000);
}

function setupEvents() {
  document.querySelectorAll('.tf-buttons button').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('.tf-buttons button').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      const tfKey = btn.dataset.tf;
      currentTF = TV_TF_MAP[tfKey] || '1';
      try { initTradingView(); } catch(e) { console.warn('TF switch: initTradingView:', e); }
      fetchIndicators();
      fetchSymbolDetail();
    };
  });
}

document.addEventListener('DOMContentLoaded', init);

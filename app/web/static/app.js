/* Binance Algorithmic Trading Bot — Web Control Dashboard Controller */
(function () {
  const THEME_STORAGE_KEY = "btb_theme";
  const i18n = window.BTB_I18N;

  const state = {
    symbol: "BTCUSDT",
    timeframe: "15m",
    activeTab: "blotter",
    autoTickTimer: null,
    sseSource: null,
    sseMode: "connecting",
    pollFallbackTimer: null,
    overview: null,
    candles: null,
    orders: null,
    reviews: null,
    risk: null,
    backtest: null,
    backtestLoadedOnce: false,
  };

  let chartInstance = null;
  let equityChartInstance = null;

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtUsd(value, signed = false) {
    const num = Number(value || 0);
    const abs = Math.abs(num).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    if (signed) {
      return `${num >= 0 ? "+" : "-"}$${abs}`;
    }
    return `${num < 0 ? "-" : ""}$${abs}`;
  }

  function fmtPrice(value, precision = 2) {
    if (value == null || Number.isNaN(Number(value))) return "--";
    return Number(value).toLocaleString("en-US", {
      minimumFractionDigits: precision,
      maximumFractionDigits: precision,
    });
  }

  function fmtQty(value) {
    if (value == null) return "--";
    return Number(value).toFixed(4).replace(/\.?0+$/, "");
  }

  function fmtTimeUtc(iso) {
    if (!iso) return "--";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "--";
    const hh = String(d.getUTCHours()).padStart(2, "0");
    const mm = String(d.getUTCMinutes()).padStart(2, "0");
    const ss = String(d.getUTCSeconds()).padStart(2, "0");
    return `${hh}:${mm}:${ss} UTC`;
  }

  function showToast(message, variant = "info") {
    const region = document.getElementById("toast-region");
    if (!region) return;
    const node = document.createElement("div");
    node.className = `toast toast--${variant}`;
    node.textContent = message;
    region.appendChild(node);
    setTimeout(() => {
      node.remove();
    }, 3600);
  }

  async function apiRequest(url, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    const response = await fetch(url, { ...options, headers });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.detail || `HTTP ${response.status}`);
    }
    return data;
  }

  function badgeClassForStatus(code) {
    switch (code) {
      case "RUNNING_PAPER":
      case "RUNNING_POSTGRES":
      case "ENTER_LONG":
      case "OPEN":
      case "CLOSED_TP":
      case "TAKE_PROFIT":
      case "APPROVED":
      case "TEST_ORDER_VALIDATED":
      case "CONFIRM":
      case "PASSED":
      case "MATCHED":
      case "CLEAN":
      case "NOMINAL":
      case "CLOSED":
        return "badge--green";
      case "HALTED_KILL_SWITCH":
      case "CLOSED_SL":
      case "STOP_LOSS":
      case "REJECTED":
      case "PRECHECK_FAILED":
      case "TEST_ORDER_REJECTED":
      case "VETO":
      case "BLOCKED":
      case "BANNED":
      case "DRIFT_DETECTED":
      case "CRITICAL":
        return "badge--red";
      case "PAUSED":
      case "PENDING_APPROVAL":
      case "FAILED_CLOSED":
      case "ABSTAIN":
      case "COOLDOWN":
      case "WARNING":
      case "EXIT":
      case "STRATEGY_EXIT":
      case "END_OF_DATA":
        return "badge--amber";
      default:
        return "badge--neutral";
    }
  }

  function updateReadout(candle) {
    if (!candle) return;
    const p = state.candles ? state.candles.price_precision : 2;
    document.getElementById("ro-open").textContent = fmtPrice(candle.open, p);
    document.getElementById("ro-high").textContent = fmtPrice(candle.high, p);
    document.getElementById("ro-low").textContent = fmtPrice(candle.low, p);
    document.getElementById("ro-close").textContent = fmtPrice(candle.close, p);
    document.getElementById("ro-ema20").textContent = candle.ema20 != null ? fmtPrice(candle.ema20, p) : "--";
    document.getElementById("ro-ema50").textContent = candle.ema50 != null ? fmtPrice(candle.ema50, p) : "--";
    document.getElementById("ro-rsi14").textContent = candle.rsi14 != null ? Number(candle.rsi14).toFixed(2) : "--";
    document.getElementById("ro-atr14").textContent = candle.atr14 != null ? fmtPrice(candle.atr14, p) : "--";
  }

  function renderOverview() {
    const ov = state.overview;
    if (!ov) return;

    // Safety banner
    document.getElementById("banner-mode-label").textContent = ov.demo_mode
      ? i18n.t("banner.demoTitle")
      : i18n.t("banner.testnetTitle");
    document.getElementById("banner-mode-desc").textContent = ov.demo_mode
      ? i18n.t("banner.demoDesc")
      : i18n.t("banner.testnetDesc");
    document.getElementById("banner-exec-guard").textContent = i18n.t("banner.liveGuard");
    document.getElementById("banner-version").textContent = `v${ov.app_version}`;

    // Header operational state badge
    const opState = ov.bot_status.operational_state;
    const badge = document.getElementById("header-state-badge");
    badge.className = `badge ${badgeClassForStatus(opState)}`;
    const dotClass =
      opState === "HALTED_KILL_SWITCH"
        ? "status-dot--red"
        : opState === "PAUSED"
        ? "status-dot--amber"
        : "status-dot--green";
    badge.innerHTML = `<span class="status-dot ${dotClass}" aria-hidden="true"></span><span>${escapeHtml(
      i18n.t(`states.${opState}`)
    )}</span>`;

    // Tickers strip
    const tickerList = document.getElementById("ticker-list");
    tickerList.innerHTML = ov.tickers
      .map((tk) => {
        const isSel = tk.symbol === state.symbol;
        const chgClass = tk.change_24h_pct >= 0 ? "pos-val" : "neg-val";
        const chgStr = `${tk.change_24h_pct >= 0 ? "+" : ""}${tk.change_24h_pct.toFixed(2)}%`;
        return `
          <button type="button" class="ticker-chip ${isSel ? "is-selected" : ""}" data-ticker-sym="${escapeHtml(tk.symbol)}">
            <span class="ticker-chip__sym">${escapeHtml(tk.symbol)}</span>
            <span class="ticker-chip__price mono">$${fmtPrice(tk.price, 2)}</span>
            <span class="ticker-chip__chg mono ${chgClass}">${chgStr}</span>
          </button>
        `;
      })
      .join("");

    tickerList.querySelectorAll("[data-ticker-sym]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectSymbol(btn.getAttribute("data-ticker-sym"));
      });
    });

    document.getElementById("meta-tick-count").textContent = String(ov.tick_count);
    document.getElementById("meta-server-time").textContent = fmtTimeUtc(ov.server_time);

    // KPI Cards
    const k = ov.kpis;
    document.getElementById("kpi-equity").textContent = fmtUsd(k.equity);
    document.getElementById("kpi-equity-sub").textContent = i18n.t("kpi.equitySub", {
      start: fmtUsd(k.starting_equity),
      peak: fmtUsd(k.peak_equity),
    });

    const pnlEl = document.getElementById("kpi-daily-pnl");
    pnlEl.textContent = `${fmtUsd(k.daily_pnl, true)} (${k.daily_pnl_pct >= 0 ? "+" : ""}${k.daily_pnl_pct.toFixed(2)}%)`;
    pnlEl.className = `kpi-card__value mono ${k.daily_pnl >= 0 ? "pos-val" : "neg-val"}`;
    document.getElementById("kpi-daily-pnl-sub").textContent = i18n.t("kpi.dailyPnlSub", {
      realized: fmtUsd(k.realized_pnl, true),
      unrealized: fmtUsd(k.unrealized_pnl, true),
    });

    const ddEl = document.getElementById("kpi-drawdown");
    ddEl.textContent = `${k.total_drawdown_pct.toFixed(2)}%`;
    ddEl.className = `kpi-card__value mono ${k.total_drawdown_pct >= k.max_total_drawdown_pct * 0.7 ? "neg-val" : ""}`;
    document.getElementById("kpi-drawdown-sub").textContent = i18n.t("kpi.drawdownSub", {
      limit: k.max_total_drawdown_pct.toFixed(2),
    });

    document.getElementById("kpi-exposure").textContent = `${fmtUsd(k.open_exposure_usd)} (${k.open_exposure_pct.toFixed(1)}%)`;
    document.getElementById("kpi-exposure-sub").textContent = i18n.t("kpi.exposureSub", {
      open: k.open_positions_count,
      pending: k.pending_proposals_count,
    });

    const syncBtn = document.getElementById("btn-sync-public");
    if (syncBtn) {
      syncBtn.disabled = !ov.demo_mode;
    }
  }

  function renderCandles() {
    const cd = state.candles;
    if (!cd) return;

    // Sync active tabs
    document.querySelectorAll("#symbol-selector [data-symbol]").forEach((btn) => {
      const active = btn.getAttribute("data-symbol") === state.symbol;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    });
    document.querySelectorAll("#timeframe-selector [data-tf]").forEach((btn) => {
      const active = btn.getAttribute("data-tf") === state.timeframe;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    });

    const sig = cd.latest_signal || {};
    const action = sig.action || "HOLD";
    const sigBadge = document.getElementById("chart-signal-badge");
    sigBadge.className = `badge mono ${badgeClassForStatus(action)}`;
    sigBadge.textContent = i18n.enumLabel(action);

    document.getElementById("chart-warmup-badge").textContent = sig.warmup_complete
      ? i18n.t("chart.warmupReady", { n: cd.candles.length })
      : i18n.t("chart.warmupPending");

    const reasonsList = document.getElementById("chart-signal-reasons");
    const reasons =
      sig.reasons && sig.reasons.length
        ? sig.reasons.map((r) => i18n.translateReason(r))
        : [i18n.t("chart.noActiveSignal")];
    reasonsList.innerHTML = reasons.map((r) => `<li>${escapeHtml(r)}</li>`).join("");

    if (chartInstance) {
      chartInstance.setData(cd);
    }
  }

  function setMeter(fillId, textId, current, max, suffix = "%") {
    const pct = max > 0 ? Math.min(100, (current / max) * 100) : 0;
    const fill = document.getElementById(fillId);
    fill.style.width = `${pct.toFixed(1)}%`;
    fill.classList.remove("meter-fill--warn", "meter-fill--danger");
    if (pct >= 80) fill.classList.add("meter-fill--danger");
    else if (pct >= 50) fill.classList.add("meter-fill--warn");
    document.getElementById(textId).textContent = `${Number(current).toFixed(2)}${suffix} / ${Number(max).toFixed(2)}${suffix}`;
  }

  function renderRiskPanel() {
    const rk = state.risk;
    if (!rk) return;

    const p = rk.policy;
    const m = rk.live_metrics;
    const ctrl = rk.controls;

    // Circuit breaker badge
    const cbBadge = document.getElementById("circuit-breaker-badge");
    cbBadge.className = `badge mono ${badgeClassForStatus(rk.circuit_breaker.state)}`;
    cbBadge.textContent = `CB: ${i18n.enumLabel(rk.circuit_breaker.state)}`;

    setMeter("meter-daily-fill", "meter-daily-text", m.daily_loss_pct, p.max_daily_loss_pct);
    setMeter("meter-dd-fill", "meter-dd-text", m.total_drawdown_pct, p.max_total_drawdown_pct);
    setMeter("meter-exp-fill", "meter-exp-text", m.open_exposure_pct, p.max_position_value_pct);

    document.getElementById("tel-rate-limiter").textContent = i18n.enumLabel(rk.rate_limiter.status);
    document.getElementById("tel-reconcile").textContent = i18n.enumLabel(rk.reconciliation.status);

    // Pause / Resume button
    const pauseBtn = document.getElementById("btn-pause-resume");
    const pauseLbl = document.getElementById("pause-resume-label");
    if (ctrl.bot_paused) {
      pauseBtn.className = "btn btn--success btn--full";
      pauseLbl.textContent = i18n.t("controls.resumeBot");
    } else {
      pauseBtn.className = "btn btn--secondary btn--full";
      pauseLbl.textContent = i18n.t("controls.pauseBot");
    }

    // Kill Switch button
    const ksBtn = document.getElementById("btn-kill-switch");
    const ksLbl = document.getElementById("kill-switch-label");
    if (ctrl.kill_switch_active) {
      ksBtn.className = "btn btn--secondary btn--full";
      ksLbl.textContent = i18n.t("controls.resetKillSwitch");
    } else {
      ksBtn.className = "btn btn--danger btn--full";
      ksLbl.textContent = i18n.t("controls.engageKillSwitch");
    }

    // Risk Policy KV Grid
    const policyEntries = [
      ["risk_per_trade_pct", `${p.risk_per_trade_pct}%`],
      ["max_daily_loss_pct", `${p.max_daily_loss_pct}%`],
      ["max_total_drawdown_pct", `${p.max_total_drawdown_pct}%`],
      ["max_position_value_pct", `${p.max_position_value_pct}%`],
      ["max_open_positions", String(p.max_open_positions)],
      ["stop_atr_multiplier", `${p.stop_atr_multiplier}x ATR`],
      ["minimum_reward_risk", `${p.minimum_reward_risk}:1`],
      ["target_reward_risk_ratio", `${p.target_reward_risk_ratio}:1`],
      ["max_signal_age_seconds", `${p.max_signal_age_seconds}s`],
      ["max_price_deviation_pct", `${p.max_price_deviation_pct}%`],
      ["max_spread_pct", `${p.max_spread_pct}%`],
      ["ai_minimum_confidence", String(p.ai_minimum_confidence)],
      ["allow_leverage", p.allow_leverage ? i18n.t("policy.yes") : i18n.t("policy.no")],
      ["allow_short", p.allow_short ? i18n.t("policy.yes") : i18n.t("policy.no")],
      ["human_approval_required", p.human_approval_required ? i18n.t("policy.yes") : i18n.t("policy.no")],
      ["live_trading_enabled", p.live_trading_enabled ? i18n.t("policy.yes") : i18n.t("policy.no")],
    ];

    document.getElementById("policy-kv-grid").innerHTML = policyEntries
      .map(
        ([k, val]) => `
        <div class="policy-kv">
          <span class="policy-kv__k">${escapeHtml(i18n.t(`policy.keys.${k}`))}</span>
          <span class="policy-kv__v mono">${escapeHtml(val)}</span>
        </div>
      `
      )
      .join("");

    // Reconciliation summary & balances
    const rec = rk.reconciliation;
    document.getElementById("reconcile-summary-box").innerHTML = `
      <span>${escapeHtml(
        i18n.t("policy.summaryLine", {
          status: i18n.enumLabel(rec.status),
          assets: rec.checked_assets,
          orphans: rec.orphan_orders,
          runs: rec.total_runs,
        })
      )}</span>
      <span class="mono muted-text">${fmtTimeUtc(rec.last_run_at)}</span>
    `;

    document.getElementById("reconcile-balances-tbody").innerHTML = (rec.exchange_balances || [])
      .map(
        (b) => `
        <tr>
          <td class="mono"><strong>${escapeHtml(b.asset)}</strong></td>
          <td class="num mono">${escapeHtml(b.free)}</td>
          <td class="num mono">${escapeHtml(b.locked)}</td>
          <td><span class="badge badge--green mono">${escapeHtml(i18n.t("policy.matched"))}</span></td>
        </tr>
      `
      )
      .join("");

    // Audit Events
    document.getElementById("audit-feed-list").innerHTML = (rk.audit_events || [])
      .map(
        (ev) => `
        <li class="audit-row">
          <div class="audit-row__top">
            <span class="badge mono ${badgeClassForStatus(ev.severity)}">${escapeHtml(ev.action)}</span>
            <span class="mono muted-text">${escapeHtml(ev.actor)} · ${fmtTimeUtc(ev.created_at)}</span>
          </div>
          <div class="audit-row__summary">${escapeHtml(ev.summary)}</div>
        </li>
      `
      )
      .join("");

    // System Alerts
    document.getElementById("alerts-list").innerHTML = (rk.alerts || [])
      .map(
        (al) => `
        <li class="alert-row">
          <div class="alert-row__top">
            <span class="badge mono ${badgeClassForStatus(al.severity)}">${escapeHtml(al.code)}</span>
            <span class="mono muted-text">${
              al.is_resolved ? escapeHtml(i18n.t("audit.resolved")) : escapeHtml(i18n.t("audit.active"))
            } · ${fmtTimeUtc(al.created_at)}</span>
          </div>
          <div class="alert-row__msg">${escapeHtml(al.message)}</div>
        </li>
      `
      )
      .join("");
  }

  function renderOrdersAndProposals() {
    const ord = state.orders;
    if (!ord) return;

    // Pending proposals approval queue
    const pending = (ord.proposals || []).filter((p) => p.status === "PENDING_APPROVAL");
    document.getElementById("pending-count-pill").textContent = String(pending.length);
    const queueEl = document.getElementById("pending-proposals-list");

    if (pending.length === 0) {
      queueEl.innerHTML = `<div class="empty-note">${escapeHtml(i18n.t("proposals.empty"))}</div>`;
    } else {
      const blocked = state.overview && (state.overview.bot_status.paused || state.overview.bot_status.kill_switch_active);
      queueEl.innerHTML = pending
        .map(
          (pr) => `
          <div class="proposal-card">
            <div class="proposal-card__head">
              <div>
                <span class="proposal-card__sym mono">${escapeHtml(pr.symbol)}</span>
                <span class="badge badge--accent mono">${escapeHtml(pr.side)} ${fmtQty(pr.quantity)}</span>
              </div>
              <span class="badge mono ${badgeClassForStatus(pr.ai_verdict)}">${escapeHtml(i18n.enumLabel(pr.ai_verdict))} ${(pr.ai_confidence * 100).toFixed(0)}%</span>
            </div>
            <div class="proposal-card__grid mono">
              <div class="proposal-kv">
                <span>${escapeHtml(i18n.t("proposals.entry"))}</span>
                <strong>$${fmtPrice(pr.entry_price)}</strong>
              </div>
              <div class="proposal-kv">
                <span>${escapeHtml(i18n.t("proposals.riskBudget"))}</span>
                <strong>$${fmtPrice(pr.risk_amount)} / ${Number(pr.reward_risk_ratio).toFixed(1)}R</strong>
              </div>
              <div class="proposal-kv">
                <span>${escapeHtml(i18n.t("proposals.stopLoss"))}</span>
                <strong class="neg-val">$${fmtPrice(pr.stop_loss_price)}</strong>
              </div>
              <div class="proposal-kv">
                <span>${escapeHtml(i18n.t("proposals.takeProfit"))}</span>
                <strong class="pos-val">$${fmtPrice(pr.take_profit_price)}</strong>
              </div>
            </div>
            <div class="proposal-card__actions">
              <button type="button" class="btn btn--success btn--sm" data-approve-id="${escapeHtml(pr.id)}" ${blocked ? "disabled" : ""}>
                ${escapeHtml(i18n.t("proposals.approve"))}
              </button>
              <button type="button" class="btn btn--danger btn--sm" data-reject-id="${escapeHtml(pr.id)}">
                ${escapeHtml(i18n.t("proposals.reject"))}
              </button>
            </div>
          </div>
        `
        )
        .join("");

      queueEl.querySelectorAll("[data-approve-id]").forEach((btn) => {
        btn.addEventListener("click", () => handleApproveProposal(btn.getAttribute("data-approve-id")));
      });
      queueEl.querySelectorAll("[data-reject-id]").forEach((btn) => {
        btn.addEventListener("click", () => handleRejectProposal(btn.getAttribute("data-reject-id")));
      });
    }

    // Positions table
    const posBody = document.getElementById("positions-tbody");
    if (!ord.positions || ord.positions.length === 0) {
      posBody.innerHTML = `<tr><td colspan="7" class="empty-note">${escapeHtml(i18n.t("blotter.noPositions"))}</td></tr>`;
    } else {
      posBody.innerHTML = ord.positions
        .map((p) => {
          const pnl = p.status === "OPEN" ? p.unrealized_pnl : p.realized_pnl;
          const pnlCls = pnl >= 0 ? "pos-val" : "neg-val";
          return `
            <tr>
              <td class="mono"><strong>${escapeHtml(p.symbol)}</strong></td>
              <td><span class="badge mono ${badgeClassForStatus(p.status)}">${escapeHtml(i18n.enumLabel(p.status))}</span></td>
              <td class="num mono">${fmtQty(p.quantity)}</td>
              <td class="num mono">$${fmtPrice(p.entry_price)}</td>
              <td class="num mono">$${fmtPrice(p.mark_price)}</td>
              <td class="num mono"><span class="neg-val">$${fmtPrice(p.stop_loss)}</span> / <span class="pos-val">$${fmtPrice(p.take_profit)}</span></td>
              <td class="num mono ${pnlCls}"><strong>${fmtUsd(pnl, true)}</strong> (${p.pnl_pct >= 0 ? "+" : ""}${p.pnl_pct.toFixed(2)}%)</td>
            </tr>
          `;
        })
        .join("");
    }

    // Execution Intents table
    const intBody = document.getElementById("intents-tbody");
    if (!ord.execution_intents || ord.execution_intents.length === 0) {
      intBody.innerHTML = `<tr><td colspan="8" class="empty-note">${escapeHtml(i18n.t("blotter.noIntents"))}</td></tr>`;
    } else {
      intBody.innerHTML = ord.execution_intents
        .map(
          (it) => `
          <tr>
            <td class="mono">${escapeHtml(it.client_order_id)}</td>
            <td class="mono"><strong>${escapeHtml(it.symbol)}</strong></td>
            <td class="mono">${escapeHtml(it.side)} ${escapeHtml(it.order_type)}</td>
            <td class="num mono">${fmtQty(it.quantity)}</td>
            <td class="num mono">$${fmtPrice(it.price)}</td>
            <td><span class="badge mono ${badgeClassForStatus(it.status)}">${escapeHtml(i18n.enumLabel(it.status))}</span></td>
            <td><span class="badge mono ${badgeClassForStatus(it.reconciliation_status)}">${escapeHtml(i18n.enumLabel(it.reconciliation_status))}</span></td>
            <td class="mono muted-text">${fmtTimeUtc(it.updated_at)}</td>
          </tr>
        `
        )
        .join("");
    }
  }

  function renderReviews() {
    const rv = state.reviews;
    if (!rv) return;

    document.getElementById("review-threshold-fact").textContent = i18n.t("reviews.factMinConf", {
      min: rv.policy.ai_minimum_confidence,
    });

    const grid = document.getElementById("reviews-grid");
    if (!rv.reviews || rv.reviews.length === 0) {
      grid.innerHTML = `<div class="empty-note">${escapeHtml(i18n.t("reviews.empty"))}</div>`;
      return;
    }

    grid.innerHTML = rv.reviews
      .map(
        (item) => `
        <article class="review-card">
          <div class="review-card__top">
            <div>
              <strong class="mono">${escapeHtml(item.symbol)}</strong>
              <span class="mono muted-text">(${escapeHtml(item.timeframe)})</span>
            </div>
            <div class="control-group">
              <span class="badge mono ${badgeClassForStatus(item.verdict)}">${escapeHtml(i18n.enumLabel(item.verdict))}</span>
              <span class="badge mono ${badgeClassForStatus(item.outcome)}">${escapeHtml(i18n.enumLabel(item.outcome))}</span>
            </div>
          </div>
          <div class="review-card__meta mono">
            <span>${escapeHtml(i18n.t("reviews.confidence"))}: <strong>${(item.confidence * 100).toFixed(0)}%</strong></span>
            <span>${escapeHtml(i18n.t("reviews.regime"))}: ${escapeHtml(item.market_regime)}</span>
            <span>${escapeHtml(i18n.t("reviews.latency"))}: ${item.latency_ms}ms</span>
            <span>${fmtTimeUtc(item.created_at)}</span>
          </div>
          <ul class="review-card__reasons">
            ${(item.reasoning || []).map((line) => `<li>${escapeHtml(line)}</li>`).join("")}
          </ul>
          ${
            item.warnings && item.warnings.length
              ? `<div class="review-card__warnings">${escapeHtml(item.warnings.join(" · "))}</div>`
              : ""
          }
        </article>
      `
      )
      .join("");
  }

  function updateSseStatus(mode) {
    state.sseMode = mode;
    const pill = document.getElementById("sse-status-badge");
    const dot = document.getElementById("sse-status-dot");
    const txt = document.getElementById("sse-status-text");
    if (!pill || !dot || !txt) return;

    pill.className = `sse-pill ${
      mode === "live" ? "sse-pill--live" : mode === "polling" ? "sse-pill--polling" : "sse-pill--connecting"
    }`;
    dot.className = `status-dot ${
      mode === "live" ? "status-dot--green" : "status-dot--amber"
    }`;
    txt.textContent = i18n.t(`stream.${mode}`);
  }

  function startPollingFallback() {
    if (state.pollFallbackTimer) return;
    updateSseStatus("polling");
    state.pollFallbackTimer = setInterval(() => {
      apiRequest("/api/v1/dashboard/overview")
        .then((ov) => {
          state.overview = ov;
          renderOverview();
        })
        .catch(() => {});
    }, 5000);
  }

  function connectSseStream() {
    if (typeof window.EventSource === "undefined") {
      startPollingFallback();
      return;
    }
    try {
      updateSseStatus("connecting");
      const source = new window.EventSource("/api/v1/dashboard/stream?interval_seconds=3");
      state.sseSource = source;
      source.addEventListener("overview", (ev) => {
        try {
          const ov = JSON.parse(ev.data);
          state.overview = ov;
          renderOverview();
          updateSseStatus("live");
        } catch (_) {}
      });
      source.onopen = () => {
        if (state.pollFallbackTimer) {
          clearInterval(state.pollFallbackTimer);
          state.pollFallbackTimer = null;
        }
        updateSseStatus("live");
      };
      source.onerror = () => {
        if (source.readyState === window.EventSource.CLOSED) {
          startPollingFallback();
        } else {
          updateSseStatus("polling");
        }
      };
    } catch (_) {
      startPollingFallback();
    }
  }

  function fmtDateTimeShort(iso) {
    if (!iso) return "--";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "--";
    const mo = String(d.getUTCMonth() + 1).padStart(2, "0");
    const dd = String(d.getUTCDate()).padStart(2, "0");
    const hh = String(d.getUTCHours()).padStart(2, "0");
    const mm = String(d.getUTCMinutes()).padStart(2, "0");
    return `${mo}/${dd} ${hh}:${mm}`;
  }

  function updateBacktestCurveReadout(point) {
    const el = document.getElementById("bt-curve-readout");
    if (!el || !point) return;
    el.textContent = i18n.t("backtest.curveHover", {
      time: fmtDateTimeShort(point.timestamp),
      eq: fmtUsd(point.equity),
      dd: Number(point.drawdown_pct || 0).toFixed(2),
      price: fmtPrice(point.price, 2),
    });
  }

  function renderBacktest() {
    const bt = state.backtest;
    if (!bt) return;

    const m = bt.metrics;
    const notice = document.getElementById("bt-notice-bar");
    if (bt.warning) {
      notice.textContent = bt.warning;
      notice.classList.remove("is-hidden");
    } else {
      notice.classList.add("is-hidden");
    }

    const retVal = Number(m.total_return_pct || 0);
    const retEl = document.getElementById("bt-kpi-return");
    retEl.textContent = `${retVal >= 0 ? "+" : ""}${retVal.toFixed(2)}%`;
    retEl.className = `bt-kpi-card__val mono ${retVal >= 0 ? "pos-val" : "neg-val"}`;
    document.getElementById("bt-kpi-pnl").textContent = i18n.t("backtest.subPnl", {
      pnl: fmtUsd(m.net_pnl, true),
    });

    document.getElementById("bt-kpi-winrate").textContent = `${Number(m.win_rate_pct || 0).toFixed(1)}%`;
    document.getElementById("bt-kpi-wl").textContent = i18n.t("backtest.subWl", {
      w: m.winning_trades,
      l: m.losing_trades,
    });

    document.getElementById("bt-kpi-pf").textContent = Number(m.profit_factor || 0).toFixed(2);
    document.getElementById("bt-kpi-expectancy").textContent = i18n.t("backtest.subExpectancy", {
      exp: fmtUsd(m.expectancy, true),
    });

    const ddEl = document.getElementById("bt-kpi-dd");
    ddEl.textContent = `${Number(m.max_drawdown_pct || 0).toFixed(2)}%`;
    ddEl.className = `bt-kpi-card__val mono ${Number(m.max_drawdown_pct || 0) >= 3 ? "neg-val" : ""}`;
    document.getElementById("bt-kpi-final-eq").textContent = i18n.t("backtest.subFinalEq", {
      eq: fmtUsd(m.final_equity),
    });

    const sharpeEl = document.getElementById("bt-kpi-sharpe");
    const sharpeVal = Number(m.sharpe_ratio || 0);
    sharpeEl.textContent = sharpeVal.toFixed(2);
    sharpeEl.className = `bt-kpi-card__val mono ${sharpeVal >= 0 ? "pos-val" : "neg-val"}`;
    const avgR = Number(m.avg_r_multiple || 0);
    document.getElementById("bt-kpi-avgr").textContent = i18n.t("backtest.subAvgR", {
      r: `${avgR >= 0 ? "+" : ""}${avgR.toFixed(2)}`,
    });

    document.getElementById("bt-kpi-trades").textContent = String(m.total_trades);
    document.getElementById("bt-kpi-fees").textContent = i18n.t("backtest.subFees", {
      fees: fmtUsd(m.total_fees),
    });

    if (equityChartInstance) {
      equityChartInstance.setData(bt.equity_curve || [], m.initial_equity);
    }

    const tbody = document.getElementById("bt-trades-tbody");
    if (!bt.trades || bt.trades.length === 0) {
      tbody.innerHTML = `<tr><td colspan="10" class="empty-note">${escapeHtml(i18n.t("backtest.noTrades"))}</td></tr>`;
    } else {
      tbody.innerHTML = bt.trades
        .map((tr) => {
          const pnl = Number(tr.net_pnl || 0);
          const pnlCls = pnl >= 0 ? "pos-val" : "neg-val";
          const rVal = Number(tr.r_multiple || 0);
          return `
            <tr>
              <td class="mono">${tr.trade_id}</td>
              <td class="mono muted-text">${fmtDateTimeShort(tr.entry_time)}</td>
              <td class="mono muted-text">${fmtDateTimeShort(tr.exit_time)}</td>
              <td class="num mono">$${fmtPrice(tr.entry_price)}</td>
              <td class="num mono">$${fmtPrice(tr.exit_price)}</td>
              <td class="num mono"><span class="neg-val">$${fmtPrice(tr.stop_loss)}</span> / <span class="pos-val">$${fmtPrice(tr.take_profit)}</span></td>
              <td class="num mono">${fmtQty(tr.quantity)}</td>
              <td><span class="badge mono ${badgeClassForStatus(tr.exit_reason)}">${escapeHtml(i18n.enumLabel(tr.exit_reason))}</span></td>
              <td class="num mono ${pnlCls}">${rVal >= 0 ? "+" : ""}${rVal.toFixed(2)}R</td>
              <td class="num mono ${pnlCls}"><strong>${fmtUsd(pnl, true)}</strong></td>
            </tr>
          `;
        })
        .join("");
    }
  }

  async function handleRunBacktest(event) {
    if (event) event.preventDefault();
    const btn = document.getElementById("btn-run-backtest");
    const lbl = document.getElementById("bt-run-label");
    if (btn) btn.disabled = true;
    if (lbl) lbl.textContent = i18n.t("backtest.runningBtn");

    const payload = {
      symbol: document.getElementById("bt-symbol").value,
      timeframe: document.getElementById("bt-timeframe").value,
      bars: Number(document.getElementById("bt-bars").value || 300),
      source: document.getElementById("bt-source").value,
      ema_fast: Number(document.getElementById("bt-ema-fast").value || 20),
      ema_slow: Number(document.getElementById("bt-ema-slow").value || 50),
      rsi_min: Number(document.getElementById("bt-rsi-min").value || 50),
      rsi_max: Number(document.getElementById("bt-rsi-max").value || 68),
      stop_atr_mult: Number(document.getElementById("bt-stop-atr").value || 1.5),
      target_rr: Number(document.getElementById("bt-target-rr").value || 2.0),
    };

    try {
      const res = await apiRequest("/api/v1/dashboard/backtest", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      state.backtest = res;
      state.backtestLoadedOnce = true;
      renderBacktest();
      if (event) {
        showToast(
          i18n.t("toasts.backtestDone", {
            trades: res.metrics.total_trades,
            ret: Number(res.metrics.total_return_pct).toFixed(2),
          }),
          "success"
        );
      }
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      if (btn) btn.disabled = false;
      if (lbl) lbl.textContent = i18n.t("backtest.runBtn");
    }
  }

  async function handleSyncPublicPrices() {
    const btn = document.getElementById("btn-sync-public");
    if (btn) btn.disabled = true;
    try {
      const res = await apiRequest("/api/v1/dashboard/market/sync-public", { method: "POST" });
      await refreshAll();
      if (res.synced) {
        showToast(
          i18n.t("toasts.syncPublicDone", { count: Object.keys(res.prices || {}).length }),
          "success"
        );
      } else {
        showToast(i18n.t("toasts.syncPublicOffline"), "info");
      }
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      if (btn && state.overview && state.overview.demo_mode) {
        btn.disabled = false;
      }
    }
  }

  function renderAll() {
    i18n.applyStaticTranslations();
    updateSseStatus(state.sseMode);
    renderOverview();
    renderCandles();
    renderRiskPanel();
    renderOrdersAndProposals();
    renderReviews();
    renderBacktest();
  }

  async function refreshAll() {
    try {
      const [overview, candles, orders, reviews, risk] = await Promise.all([
        apiRequest("/api/v1/dashboard/overview"),
        apiRequest(`/api/v1/dashboard/candles?symbol=${encodeURIComponent(state.symbol)}&timeframe=${encodeURIComponent(state.timeframe)}&limit=80`),
        apiRequest("/api/v1/dashboard/orders"),
        apiRequest("/api/v1/dashboard/reviews"),
        apiRequest("/api/v1/dashboard/risk"),
      ]);
      state.overview = overview;
      state.candles = candles;
      state.orders = orders;
      state.reviews = reviews;
      state.risk = risk;
      renderAll();
    } catch (err) {
      showToast(`${i18n.t("toasts.loadError")}: ${err.message}`, "error");
    }
  }

  async function selectSymbol(symbol) {
    if (!symbol || symbol === state.symbol) return;
    state.symbol = symbol;
    try {
      state.candles = await apiRequest(
        `/api/v1/dashboard/candles?symbol=${encodeURIComponent(state.symbol)}&timeframe=${encodeURIComponent(state.timeframe)}&limit=80`
      );
      renderOverview();
      renderCandles();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function selectTimeframe(tf) {
    if (!tf || tf === state.timeframe) return;
    state.timeframe = tf;
    try {
      state.candles = await apiRequest(
        `/api/v1/dashboard/candles?symbol=${encodeURIComponent(state.symbol)}&timeframe=${encodeURIComponent(state.timeframe)}&limit=80`
      );
      renderCandles();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function handleStepTick() {
    try {
      const res = await apiRequest("/api/v1/dashboard/simulate/tick", {
        method: "POST",
        body: JSON.stringify({ steps: 1, symbol: state.symbol }),
      });
      await refreshAll();
      showToast(i18n.t("toasts.stepDone", { tick: res.tick_count }), "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function toggleAutoTick() {
    const btn = document.getElementById("btn-auto-tick");
    const lbl = document.getElementById("auto-tick-label");
    if (state.autoTickTimer) {
      clearInterval(state.autoTickTimer);
      state.autoTickTimer = null;
      btn.classList.remove("is-active");
      btn.setAttribute("aria-pressed", "false");
      lbl.textContent = i18n.t("actions.autoTickOff");
    } else {
      btn.classList.add("is-active");
      btn.setAttribute("aria-pressed", "true");
      lbl.textContent = i18n.t("actions.autoTickOn");
      state.autoTickTimer = setInterval(() => {
        apiRequest("/api/v1/dashboard/simulate/tick", {
          method: "POST",
          body: JSON.stringify({ steps: 1, symbol: state.symbol }),
        })
          .then(() => refreshAll())
          .catch(() => {});
      }, 3000);
    }
  }

  async function handleResetDemo() {
    try {
      await apiRequest("/api/v1/dashboard/simulate/reset", { method: "POST" });
      await refreshAll();
      showToast(i18n.t("toasts.resetDone"), "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function handlePauseResume() {
    const isPaused = state.overview && state.overview.bot_status.paused;
    const url = isPaused ? "/api/v1/dashboard/controls/resume" : "/api/v1/dashboard/controls/pause";
    const reason = isPaused ? "Resumed by operator from web terminal" : "Paused by operator from web terminal";
    try {
      await apiRequest(url, { method: "POST", body: JSON.stringify({ reason }) });
      await refreshAll();
      showToast(i18n.t(isPaused ? "toasts.botResumed" : "toasts.botPaused"), "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function handleKillSwitchButton() {
    const isActive = state.overview && state.overview.bot_status.kill_switch_active;
    if (isActive) {
      openKillResetModal();
      return;
    }
    try {
      await apiRequest("/api/v1/dashboard/controls/kill-switch/activate", {
        method: "POST",
        body: JSON.stringify({ reason: "Manual emergency halt from control terminal" }),
      });
      await refreshAll();
      showToast(i18n.t("toasts.killActivated"), "error");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function openKillResetModal() {
    const modal = document.getElementById("kill-reset-modal");
    document.getElementById("kill-reset-reason").value = i18n.t("modal.defaultReason");
    document.getElementById("kill-reset-phrase").value = "";
    document.getElementById("modal-error").classList.add("is-hidden");
    modal.classList.remove("is-hidden");
    document.getElementById("kill-reset-phrase").focus();
  }

  function closeKillResetModal() {
    document.getElementById("kill-reset-modal").classList.add("is-hidden");
  }

  async function confirmKillReset() {
    const phrase = document.getElementById("kill-reset-phrase").value.trim();
    const reason = document.getElementById("kill-reset-reason").value.trim() || i18n.t("modal.defaultReason");
    const errEl = document.getElementById("modal-error");
    if (phrase !== "I CONFIRM RESET") {
      errEl.textContent = i18n.t("modal.phraseMismatch");
      errEl.classList.remove("is-hidden");
      return;
    }
    try {
      await apiRequest("/api/v1/dashboard/controls/kill-switch/reset", {
        method: "POST",
        body: JSON.stringify({ reason, confirmation: phrase }),
      });
      closeKillResetModal();
      await refreshAll();
      showToast(i18n.t("toasts.killReset"), "success");
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove("is-hidden");
    }
  }

  async function handleApproveProposal(proposalId) {
    try {
      const res = await apiRequest(`/api/v1/dashboard/proposals/${encodeURIComponent(proposalId)}/approve`, {
        method: "POST",
      });
      await refreshAll();
      showToast(i18n.t("toasts.proposalApproved", { cid: res.client_order_id }), "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function handleRejectProposal(proposalId) {
    try {
      await apiRequest(`/api/v1/dashboard/proposals/${encodeURIComponent(proposalId)}/reject`, {
        method: "POST",
        body: JSON.stringify({ reason: "Rejected by operator in review queue" }),
      });
      await refreshAll();
      showToast(i18n.t("toasts.proposalRejected"), "info");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function handleReconcile() {
    try {
      const res = await apiRequest("/api/v1/dashboard/reconcile", { method: "POST" });
      await refreshAll();
      showToast(
        i18n.t("toasts.reconcileDone", {
          status: i18n.enumLabel(res.status),
          assets: res.checked_assets,
        }),
        "success"
      );
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function applyTheme(theme) {
    const next = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try {
      localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch (_) {}
    document.getElementById("theme-icon-sun").classList.toggle("is-hidden", next === "light");
    document.getElementById("theme-icon-moon").classList.toggle("is-hidden", next === "dark");
    if (chartInstance) chartInstance.render();
    if (equityChartInstance) equityChartInstance.render();
  }

  function initTheme() {
    let saved = "dark";
    try {
      const stored = localStorage.getItem(THEME_STORAGE_KEY);
      if (stored === "light" || stored === "dark") saved = stored;
    } catch (_) {}
    applyTheme(saved);
  }

  function bindUi() {
    // Language switcher
    document.querySelectorAll("[data-lang]").forEach((btn) => {
      btn.addEventListener("click", () => {
        i18n.setLocale(btn.getAttribute("data-lang"));
        renderAll();
        const autoLbl = document.getElementById("auto-tick-label");
        autoLbl.textContent = state.autoTickTimer ? i18n.t("actions.autoTickOn") : i18n.t("actions.autoTickOff");
      });
    });

    // Theme toggle
    document.getElementById("btn-theme-toggle").addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      applyTheme(cur === "dark" ? "light" : "dark");
    });

    // Symbol & Timeframe tabs
    document.querySelectorAll("#symbol-selector [data-symbol]").forEach((btn) => {
      btn.addEventListener("click", () => selectSymbol(btn.getAttribute("data-symbol")));
    });
    document.querySelectorAll("#timeframe-selector [data-tf]").forEach((btn) => {
      btn.addEventListener("click", () => selectTimeframe(btn.getAttribute("data-tf")));
    });

    // Operational tabs
    document.querySelectorAll(".ops-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        const target = tab.getAttribute("data-tab");
        state.activeTab = target;
        document.querySelectorAll(".ops-tab").forEach((t) => {
          const active = t.getAttribute("data-tab") === target;
          t.classList.toggle("is-active", active);
          t.setAttribute("aria-selected", String(active));
        });
        document.querySelectorAll(".ops-pane").forEach((pane) => {
          pane.classList.toggle("is-active", pane.id === `tab-${target}`);
        });
        if (target === "backtest") {
          if (!state.backtestLoadedOnce) {
            handleRunBacktest();
          } else if (equityChartInstance) {
            setTimeout(() => equityChartInstance.render(), 20);
          }
        }
      });
    });

    // Topbar & Control buttons
    document.getElementById("btn-step-tick").addEventListener("click", handleStepTick);
    document.getElementById("btn-auto-tick").addEventListener("click", toggleAutoTick);
    const syncBtn = document.getElementById("btn-sync-public");
    if (syncBtn) syncBtn.addEventListener("click", handleSyncPublicPrices);
    document.getElementById("btn-reset-demo").addEventListener("click", handleResetDemo);
    document.getElementById("btn-pause-resume").addEventListener("click", handlePauseResume);
    document.getElementById("btn-reconcile").addEventListener("click", handleReconcile);
    document.getElementById("btn-kill-switch").addEventListener("click", handleKillSwitchButton);

    const btForm = document.getElementById("backtest-form");
    if (btForm) btForm.addEventListener("submit", handleRunBacktest);

    window.addEventListener("beforeunload", () => {
      if (state.sseSource) {
        state.sseSource.close();
        state.sseSource = null;
      }
      if (state.pollFallbackTimer) {
        clearInterval(state.pollFallbackTimer);
        state.pollFallbackTimer = null;
      }
    });

    // Modal
    document.getElementById("modal-backdrop").addEventListener("click", closeKillResetModal);
    document.getElementById("modal-close-btn").addEventListener("click", closeKillResetModal);
    document.getElementById("modal-cancel-btn").addEventListener("click", closeKillResetModal);
    document.getElementById("modal-confirm-btn").addEventListener("click", confirmKillReset);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeKillResetModal();
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initTheme();
    i18n.setLocale(i18n.getLocale());
    chartInstance = new window.TerminalChart(
      document.getElementById("price-chart-canvas"),
      document.getElementById("indicator-chart-canvas"),
      updateReadout
    );
    const eqCanvas = document.getElementById("equity-curve-canvas");
    if (eqCanvas && window.EquityCurveChart) {
      equityChartInstance = new window.EquityCurveChart(eqCanvas, updateBacktestCurveReadout);
    }
    bindUi();
    refreshAll();
    connectSseStream();
  });
})();

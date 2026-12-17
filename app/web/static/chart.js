/* HiDPI Canvas Candlestick + EMA20/EMA50 + Position Overlay + Synchronized RSI(14)/ATR(14) Renderer */
(function (global) {
  function cssVar(name, fallback) {
    const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return val || fallback;
  }

  class TerminalChart {
    constructor(priceCanvas, indicatorCanvas, onHoverCallback) {
      this.priceCanvas = priceCanvas;
      this.indicatorCanvas = indicatorCanvas;
      this.onHover = onHoverCallback;
      this.data = null;
      this.hoverIndex = null;

      this._bindEvents();
      this._observeResize();
    }

    setData(payload) {
      this.data = payload;
      this.hoverIndex = null;
      this.render();
      if (payload && payload.candles && payload.candles.length > 0 && this.onHover) {
        this.onHover(payload.candles[payload.candles.length - 1]);
      }
    }

    _observeResize() {
      if (typeof ResizeObserver !== "undefined") {
        const ro = new ResizeObserver(() => this.render());
        if (this.priceCanvas.parentElement) ro.observe(this.priceCanvas.parentElement);
        if (this.indicatorCanvas.parentElement) ro.observe(this.indicatorCanvas.parentElement);
      } else {
        window.addEventListener("resize", () => this.render());
      }
    }

    _bindEvents() {
      const handlePointer = (canvas, clientX) => {
        if (!this.data || !this.data.candles || this.data.candles.length === 0) return;
        const rect = canvas.getBoundingClientRect();
        const padLeft = 12;
        const padRight = 68;
        const plotW = Math.max(1, rect.width - padLeft - padRight);
        const relX = clientX - rect.left - padLeft;
        const n = this.data.candles.length;
        const idx = Math.max(0, Math.min(n - 1, Math.floor((relX / plotW) * n)));
        if (idx !== this.hoverIndex) {
          this.hoverIndex = idx;
          this.render();
          if (this.onHover) this.onHover(this.data.candles[idx]);
        }
      };

      const clearHover = () => {
        if (this.hoverIndex !== null) {
          this.hoverIndex = null;
          this.render();
          if (this.data && this.data.candles && this.data.candles.length > 0 && this.onHover) {
            this.onHover(this.data.candles[this.data.candles.length - 1]);
          }
        }
      };

      [this.priceCanvas, this.indicatorCanvas].forEach((cv) => {
        cv.addEventListener("mousemove", (e) => handlePointer(cv, e.clientX));
        cv.addEventListener("mouseleave", clearHover);
        cv.addEventListener(
          "touchmove",
          (e) => {
            if (e.touches && e.touches.length > 0) {
              handlePointer(cv, e.touches[0].clientX);
            }
          },
          { passive: true }
        );
      });
    }

    _prepareCanvas(canvas) {
      const parent = canvas.parentElement;
      const width = Math.max(240, parent ? parent.clientWidth : 640);
      const height = Math.max(80, parent ? parent.clientHeight : 240);
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      const ctx = canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      return { ctx, width, height };
    }

    render() {
      if (!this.data || !this.data.candles || this.data.candles.length === 0) return;
      this._renderPricePanel();
      this._renderIndicatorPanel();
    }

    _renderPricePanel() {
      const { ctx, width, height } = this._prepareCanvas(this.priceCanvas);
      const candles = this.data.candles;
      const overlay = this.data.position_overlay;
      const precision = this.data.price_precision ?? 2;

      const padTop = 16;
      const padBottom = 26;
      const padLeft = 12;
      const padRight = 68;
      const plotW = Math.max(10, width - padLeft - padRight);
      const plotH = Math.max(10, height - padTop - padBottom);

      const gridColor = cssVar("--chart-grid", "rgba(226,232,240,0.06)");
      const axisColor = cssVar("--chart-axis", "#7e8da1");
      const bullColor = cssVar("--chart-bull", "#10b981");
      const bearColor = cssVar("--chart-bear", "#ef4444");
      const ema20Color = cssVar("--chart-ema20", "#38bdf8");
      const ema50Color = cssVar("--chart-ema50", "#f59e0b");
      const crossColor = cssVar("--chart-crosshair", "rgba(226,232,240,0.3)");

      ctx.clearRect(0, 0, width, height);

      // Compute price bounds including overlays
      let minP = Infinity;
      let maxP = -Infinity;
      let maxVol = 0;

      candles.forEach((c) => {
        if (c.low < minP) minP = c.low;
        if (c.high > maxP) maxP = c.high;
        if (c.ema20 != null) {
          minP = Math.min(minP, c.ema20);
          maxP = Math.max(maxP, c.ema20);
        }
        if (c.ema50 != null) {
          minP = Math.min(minP, c.ema50);
          maxP = Math.max(maxP, c.ema50);
        }
        if (c.volume > maxVol) maxVol = c.volume;
      });

      if (overlay) {
        minP = Math.min(minP, overlay.stop_loss, overlay.entry_price);
        maxP = Math.max(maxP, overlay.take_profit, overlay.entry_price);
      }

      const range = Math.max(maxP - minP, minP * 0.004 || 1);
      minP -= range * 0.08;
      maxP += range * 0.08;

      const yForPrice = (p) => padTop + ((maxP - p) / (maxP - minP)) * (plotH * 0.84);
      const stepX = plotW / candles.length;
      const xForIndex = (i) => padLeft + (i + 0.5) * stepX;

      // Horizontal price grid + Y-axis labels
      ctx.font = "11px 'JetBrains Mono', 'Consolas', monospace";
      ctx.textBaseline = "middle";
      const gridRows = 5;
      for (let r = 0; r <= gridRows; r++) {
        const ratio = r / gridRows;
        const y = Math.round(padTop + ratio * (plotH * 0.84)) + 0.5;
        const priceVal = maxP - ratio * (maxP - minP);

        ctx.strokeStyle = gridColor;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(padLeft, y);
        ctx.lineTo(padLeft + plotW, y);
        ctx.stroke();

        ctx.fillStyle = axisColor;
        ctx.textAlign = "left";
        ctx.fillText(priceVal.toFixed(precision), padLeft + plotW + 8, y);
      }

      // Volume histogram in bottom 16% of plot
      const volBaseY = padTop + plotH;
      const volMaxH = plotH * 0.16;
      const candleW = Math.max(2, Math.min(11, stepX * 0.66));

      candles.forEach((c, i) => {
        const x = xForIndex(i);
        const h = maxVol > 0 ? (c.volume / maxVol) * volMaxH : 0;
        const isBull = c.close >= c.open;
        ctx.fillStyle = isBull ? "rgba(16, 185, 129, 0.20)" : "rgba(239, 68, 68, 0.20)";
        ctx.fillRect(x - candleW / 2, volBaseY - h, candleW, h);
      });

      // Position Entry / SL / TP horizontal reference lines
      if (overlay) {
        const i18n = global.BTB_I18N;
        const lines = [
          { price: overlay.take_profit, color: bullColor, label: i18n ? i18n.t("chart.targetLine") : "TP" },
          { price: overlay.entry_price, color: ema20Color, label: i18n ? i18n.t("chart.entryLine") : "ENTRY" },
          { price: overlay.stop_loss, color: bearColor, label: i18n ? i18n.t("chart.stopLine") : "SL" },
        ];
        lines.forEach((ln) => {
          const y = Math.round(yForPrice(ln.price)) + 0.5;
          if (y < padTop || y > padTop + plotH * 0.88) return;
          ctx.save();
          ctx.strokeStyle = ln.color;
          ctx.lineWidth = 1;
          ctx.setLineDash([4, 4]);
          ctx.beginPath();
          ctx.moveTo(padLeft, y);
          ctx.lineTo(padLeft + plotW, y);
          ctx.stroke();
          ctx.restore();

          ctx.fillStyle = ln.color;
          ctx.font = "600 10px 'JetBrains Mono', 'Consolas', monospace";
          ctx.textAlign = "left";
          ctx.fillText(`${ln.label} ${ln.price.toFixed(precision)}`, padLeft + 6, y - 8);
        });
      }

      // Draw Candlesticks
      candles.forEach((c, i) => {
        const x = xForIndex(i);
        const isBull = c.close >= c.open;
        const color = isBull ? bullColor : bearColor;

        const yHigh = yForPrice(c.high);
        const yLow = yForPrice(c.low);
        const yOpen = yForPrice(c.open);
        const yClose = yForPrice(c.close);

        // Wick
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.moveTo(x, yHigh);
        ctx.lineTo(x, yLow);
        ctx.stroke();

        // Body
        const bodyTop = Math.min(yOpen, yClose);
        const bodyH = Math.max(1.5, Math.abs(yClose - yOpen));
        ctx.fillStyle = color;
        ctx.fillRect(x - candleW / 2, bodyTop, candleW, bodyH);
      });

      // EMA 50 and EMA 20 overlays
      this._drawLineSeries(ctx, candles, "ema50", xForIndex, yForPrice, ema50Color, 1.5);
      this._drawLineSeries(ctx, candles, "ema20", xForIndex, yForPrice, ema20Color, 1.6);

      // X-axis timestamps (5 evenly spaced)
      ctx.fillStyle = axisColor;
      ctx.font = "10px 'JetBrains Mono', 'Consolas', monospace";
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      const tickCount = width < 480 ? 4 : 6;
      for (let t = 0; t < tickCount; t++) {
        const idx = Math.min(candles.length - 1, Math.round((t / (tickCount - 1)) * (candles.length - 1)));
        const dt = new Date(candles[idx].close_time);
        const hh = String(dt.getUTCHours()).padStart(2, "0");
        const mm = String(dt.getUTCMinutes()).padStart(2, "0");
        const dd = String(dt.getUTCDate()).padStart(2, "0");
        const mo = String(dt.getUTCMonth() + 1).padStart(2, "0");
        const label = this.data.timeframe === "4h" ? `${mo}/${dd} ${hh}:00` : `${hh}:${mm}`;
        ctx.fillText(label, xForIndex(idx), height - 16);
      }

      // Crosshair on hover
      if (this.hoverIndex !== null && candles[this.hoverIndex]) {
        const c = candles[this.hoverIndex];
        const hx = Math.round(xForIndex(this.hoverIndex)) + 0.5;
        const hy = Math.round(yForPrice(c.close)) + 0.5;
        ctx.save();
        ctx.strokeStyle = crossColor;
        ctx.lineWidth = 1;
        ctx.setLineDash([3, 3]);
        ctx.beginPath();
        ctx.moveTo(hx, padTop);
        ctx.lineTo(hx, padTop + plotH);
        ctx.moveTo(padLeft, hy);
        ctx.lineTo(padLeft + plotW, hy);
        ctx.stroke();
        ctx.restore();
      }
    }

    _renderIndicatorPanel() {
      const { ctx, width, height } = this._prepareCanvas(this.indicatorCanvas);
      const candles = this.data.candles;

      const padTop = 10;
      const padBottom = 14;
      const padLeft = 12;
      const padRight = 68;
      const plotW = Math.max(10, width - padLeft - padRight);
      const plotH = Math.max(10, height - padTop - padBottom);

      const gridColor = cssVar("--chart-grid", "rgba(226,232,240,0.06)");
      const axisColor = cssVar("--chart-axis", "#7e8da1");
      const rsiColor = cssVar("--chart-rsi", "#818cf8");
      const atrColor = cssVar("--chart-atr", "#94a3b8");
      const crossColor = cssVar("--chart-crosshair", "rgba(226,232,240,0.3)");

      ctx.clearRect(0, 0, width, height);

      const stepX = plotW / candles.length;
      const xForIndex = (i) => padLeft + (i + 0.5) * stepX;
      const yForRsi = (val) => padTop + ((100 - val) / 100) * plotH;

      // Highlight strategy RSI entry zone [50, 68]
      const y68 = yForRsi(68);
      const y50 = yForRsi(50);
      ctx.fillStyle = "rgba(129, 140, 248, 0.08)";
      ctx.fillRect(padLeft, y68, plotW, y50 - y68);

      // RSI guide levels 70 / 50 / 30
      ctx.font = "10px 'JetBrains Mono', 'Consolas', monospace";
      ctx.textBaseline = "middle";
      [70, 50, 30].forEach((lvl) => {
        const y = Math.round(yForRsi(lvl)) + 0.5;
        ctx.strokeStyle = gridColor;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(padLeft, y);
        ctx.lineTo(padLeft + plotW, y);
        ctx.stroke();

        ctx.fillStyle = axisColor;
        ctx.textAlign = "left";
        ctx.fillText(String(lvl), padLeft + plotW + 8, y);
      });

      // ATR normalized overlay in background
      const atrVals = candles.map((c) => c.atr14).filter((v) => v != null);
      if (atrVals.length > 0) {
        const minA = Math.min(...atrVals);
        const maxA = Math.max(...atrVals);
        const spanA = Math.max(maxA - minA, 1e-6);
        const yForAtr = (v) => padTop + plotH - ((v - minA) / spanA) * (plotH * 0.75) - plotH * 0.1;
        this._drawLineSeries(ctx, candles, "atr14", xForIndex, yForAtr, atrColor, 1.2);
      }

      // RSI(14) line
      this._drawLineSeries(ctx, candles, "rsi14", xForIndex, yForRsi, rsiColor, 1.7);

      // Crosshair synced with price chart
      if (this.hoverIndex !== null) {
        const hx = Math.round(xForIndex(this.hoverIndex)) + 0.5;
        ctx.save();
        ctx.strokeStyle = crossColor;
        ctx.lineWidth = 1;
        ctx.setLineDash([3, 3]);
        ctx.beginPath();
        ctx.moveTo(hx, padTop);
        ctx.lineTo(hx, padTop + plotH);
        ctx.stroke();
        ctx.restore();
      }
    }

    _drawLineSeries(ctx, candles, field, xFn, yFn, color, lineWidth) {
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = lineWidth;
      ctx.beginPath();
      let started = false;
      candles.forEach((c, i) => {
        const val = c[field];
        if (val == null) return;
        const x = xFn(i);
        const y = yFn(val);
        if (!started) {
          ctx.moveTo(x, y);
          started = true;
        } else {
          ctx.lineTo(x, y);
        }
      });
      ctx.stroke();
      ctx.restore();
    }
  }

  class EquityCurveChart {
    constructor(canvas, onHoverCallback) {
      this.canvas = canvas;
      this.onHover = onHoverCallback;
      this.points = [];
      this.initialEquity = 0;
      this.hoverIndex = null;

      if (this.canvas) {
        this._bindEvents();
        this._observeResize();
      }
    }

    setData(points, initialEquity) {
      this.points = Array.isArray(points) ? points : [];
      this.initialEquity = Number(initialEquity || 0);
      this.hoverIndex = null;
      this.render();
      if (this.points.length > 0 && this.onHover) {
        this.onHover(this.points[this.points.length - 1]);
      }
    }

    _observeResize() {
      if (typeof ResizeObserver !== "undefined") {
        const ro = new ResizeObserver(() => this.render());
        if (this.canvas.parentElement) ro.observe(this.canvas.parentElement);
      } else {
        window.addEventListener("resize", () => this.render());
      }
    }

    _bindEvents() {
      const handlePointer = (clientX) => {
        if (!this.points.length) return;
        const rect = this.canvas.getBoundingClientRect();
        const padLeft = 14;
        const padRight = 78;
        const plotW = Math.max(1, rect.width - padLeft - padRight);
        const relX = clientX - rect.left - padLeft;
        const idx = Math.max(0, Math.min(this.points.length - 1, Math.round((relX / plotW) * (this.points.length - 1))));
        if (idx !== this.hoverIndex) {
          this.hoverIndex = idx;
          this.render();
          if (this.onHover) this.onHover(this.points[idx]);
        }
      };

      this.canvas.addEventListener("mousemove", (e) => handlePointer(e.clientX));
      this.canvas.addEventListener("mouseleave", () => {
        if (this.hoverIndex !== null) {
          this.hoverIndex = null;
          this.render();
          if (this.points.length > 0 && this.onHover) {
            this.onHover(this.points[this.points.length - 1]);
          }
        }
      });
    }

    render() {
      if (!this.canvas || !this.points.length) return;
      const parent = this.canvas.parentElement;
      const width = Math.max(240, parent ? parent.clientWidth : 640);
      const height = Math.max(120, parent ? parent.clientHeight : 220);
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.canvas.width = Math.round(width * dpr);
      this.canvas.height = Math.round(height * dpr);
      const ctx = this.canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      const padTop = 16;
      const padBottom = 26;
      const padLeft = 14;
      const padRight = 78;
      const plotW = Math.max(10, width - padLeft - padRight);
      const plotH = Math.max(10, height - padTop - padBottom);

      const gridColor = cssVar("--chart-grid", "rgba(226,232,240,0.06)");
      const axisColor = cssVar("--chart-axis", "#7e8da1");
      const bullColor = cssVar("--chart-bull", "#10b981");
      const bearColor = cssVar("--chart-bear", "#ef4444");
      const accentColor = cssVar("--accent", "#3b82f6");
      const crossColor = cssVar("--chart-crosshair", "rgba(226,232,240,0.32)");

      ctx.clearRect(0, 0, width, height);

      const equities = this.points.map((pt) => Number(pt.equity));
      const base = this.initialEquity || equities[0] || 0;
      let minE = Math.min(...equities, base);
      let maxE = Math.max(...equities, base);
      const span = Math.max(maxE - minE, Math.max(base * 0.005, 10));
      minE -= span * 0.1;
      maxE += span * 0.1;

      const xFor = (i) =>
        this.points.length > 1 ? padLeft + (i / (this.points.length - 1)) * plotW : padLeft + plotW / 2;
      const yFor = (val) => padTop + ((maxE - val) / (maxE - minE)) * plotH;

      // Grid lines & Y-axis equity labels
      ctx.font = "11px 'JetBrains Mono', 'Consolas', monospace";
      ctx.textBaseline = "middle";
      const rows = 4;
      for (let r = 0; r <= rows; r++) {
        const ratio = r / rows;
        const y = Math.round(padTop + ratio * plotH) + 0.5;
        const val = maxE - ratio * (maxE - minE);
        ctx.strokeStyle = gridColor;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(padLeft, y);
        ctx.lineTo(padLeft + plotW, y);
        ctx.stroke();

        ctx.fillStyle = axisColor;
        ctx.textAlign = "left";
        ctx.fillText(`$${val.toFixed(0)}`, padLeft + plotW + 8, y);
      }

      // Initial equity reference dashed line
      const yBase = Math.round(yFor(base)) + 0.5;
      ctx.save();
      ctx.strokeStyle = axisColor;
      ctx.globalAlpha = 0.45;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(padLeft, yBase);
      ctx.lineTo(padLeft + plotW, yBase);
      ctx.stroke();
      ctx.restore();

      const finalEq = equities[equities.length - 1];
      const lineColor = finalEq >= base ? bullColor : bearColor;

      // Subtle fill under equity curve
      ctx.save();
      ctx.beginPath();
      this.points.forEach((pt, i) => {
        const x = xFor(i);
        const y = yFor(Number(pt.equity));
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.lineTo(xFor(this.points.length - 1), padTop + plotH);
      ctx.lineTo(xFor(0), padTop + plotH);
      ctx.closePath();
      ctx.fillStyle = finalEq >= base ? "rgba(16, 185, 129, 0.12)" : "rgba(239, 68, 68, 0.12)";
      ctx.fill();
      ctx.restore();

      // Main equity curve stroke
      ctx.save();
      ctx.strokeStyle = lineColor || accentColor;
      ctx.lineWidth = 2;
      ctx.beginPath();
      this.points.forEach((pt, i) => {
        const x = xFor(i);
        const y = yFor(Number(pt.equity));
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
      ctx.restore();

      // X-axis dates
      ctx.fillStyle = axisColor;
      ctx.font = "10px 'JetBrains Mono', 'Consolas', monospace";
      ctx.textBaseline = "top";
      const ticks = width < 480 ? 4 : 6;
      for (let t = 0; t < ticks; t++) {
        const idx = Math.min(this.points.length - 1, Math.round((t / (ticks - 1)) * (this.points.length - 1)));
        const dt = new Date(this.points[idx].timestamp);
        const mo = String(dt.getUTCMonth() + 1).padStart(2, "0");
        const dd = String(dt.getUTCDate()).padStart(2, "0");
        const hh = String(dt.getUTCHours()).padStart(2, "0");
        ctx.textAlign = t === 0 ? "left" : t === ticks - 1 ? "right" : "center";
        ctx.fillText(`${mo}/${dd} ${hh}:00`, xFor(idx), height - 16);
      }

      // Hover crosshair & point dot
      if (this.hoverIndex !== null && this.points[this.hoverIndex]) {
        const pt = this.points[this.hoverIndex];
        const hx = Math.round(xFor(this.hoverIndex)) + 0.5;
        const hy = Math.round(yFor(Number(pt.equity))) + 0.5;
        ctx.save();
        ctx.strokeStyle = crossColor;
        ctx.lineWidth = 1;
        ctx.setLineDash([3, 3]);
        ctx.beginPath();
        ctx.moveTo(hx, padTop);
        ctx.lineTo(hx, padTop + plotH);
        ctx.stroke();
        ctx.restore();

        ctx.fillStyle = lineColor;
        ctx.beginPath();
        ctx.arc(hx, hy, 4, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }

  global.TerminalChart = TerminalChart;
  global.EquityCurveChart = EquityCurveChart;
})(window);

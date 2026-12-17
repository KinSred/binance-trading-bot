/* Bilingual EN / VI dictionary with instant switching and localStorage persistence. */
(function (global) {
  const STORAGE_KEY = "ezquant_locale";
  const LEGACY_STORAGE_KEY = "btb_locale";

  const MESSAGES = {
    en: {
      pageTitle: "EzQuant — Algorithmic Trading & Risk Control Terminal",
      banner: {
        demoTitle: "Paper Simulation Mode",
        demoDesc: "Simulated market data and paper ledger active. Live Binance order routing is locked off by default.",
        liveGuard: "LIVE_TRADING: OFF",
        testnetTitle: "Testnet Validation Mode",
        testnetDesc: "Connected in validation-only posture. Real matching-engine orders remain disabled.",
      },
      brand: {
        title: "EzQuant",
        subtitle: "Deterministic Risk & Execution Terminal · Binance Spot",
      },
      states: {
        RUNNING_PAPER: "Running (Paper)",
        RUNNING_POSTGRES: "Running (Postgres)",
        PAUSED: "Paused",
        HALTED_KILL_SWITCH: "Kill switch engaged",
      },
      stream: {
        live: "SSE: Live",
        polling: "Polling fallback",
        connecting: "SSE: Connecting",
      },
      actions: {
        stepTick: "Step +1 bar",
        autoTickOff: "Auto-tick",
        autoTickOn: "Auto-tick (3s)",
        syncPublic: "Sync Live Prices",
        syncPublicTitle: "Fetch read-only public Binance spot prices into Paper Mode (LIVE_TRADING stays OFF)",
        resetDemo: "Reset",
        apiDocs: "API Docs",
      },
      meta: {
        tick: "Tick",
        updated: "Updated",
      },
      kpi: {
        equity: "Account equity",
        equitySub: "Start {start} / Peak {peak}",
        dailyPnl: "Daily PnL",
        dailyPnlSub: "Realized {realized} / Unrealized {unrealized}",
        drawdown: "Total drawdown",
        drawdownSub: "Kill switch threshold {limit}%",
        exposure: "Open exposure & approvals",
        exposureSub: "{open} open / {pending} pending review",
      },
      chart: {
        strategySignal: "Strategy signal",
        oscillatorTitle: "Momentum & volatility strip — RSI(14) & ATR(14)",
        rsiLegend: "RSI(14) [50–68 entry zone]",
        atrLegend: "ATR(14)",
        ruleEvaluation: "Deterministic rule evaluation",
        noActiveSignal: "No active entry signal",
        warmupReady: "Warmup complete ({n} closed bars)",
        warmupPending: "Warmup incomplete",
        entryLine: "ENTRY",
        stopLine: "SL",
        targetLine: "TP",
      },
      risk: {
        title: "Risk guardrails & controls",
        dailyLoss: "Daily loss lock",
        totalDrawdown: "Total drawdown kill switch",
        positionCap: "Portfolio exposure cap",
        rateLimiter: "Rate limiter",
        reconciliation: "Reconciliation",
        spotOnly: "Spot constraint",
        noLeverage: "1x Long only",
        humanGate: "Approval gate",
        required: "Required",
      },
      controls: {
        pauseBot: "Pause bot",
        resumeBot: "Resume bot",
        runReconcile: "Run reconciliation",
        engageKillSwitch: "Engage kill switch",
        resetKillSwitch: "Reset kill switch",
      },
      proposals: {
        queueTitle: "Operator approval queue",
        empty: "No trade proposals currently waiting for operator review.",
        entry: "Entry",
        stopLoss: "Stop loss",
        takeProfit: "Take profit",
        riskBudget: "Risk / R:R",
        aiVerdict: "AI verdict",
        approve: "Approve",
        reject: "Reject",
      },
      tabs: {
        blotter: "Positions & order blotter",
        reviews: "AI trade reviewer",
        policy: "Risk policy & reconciliation",
        audit: "Audit feed & alerts",
        backtest: "Backtest lab",
      },
      backtest: {
        symbol: "Symbol",
        timeframe: "Timeframe",
        bars: "Bars",
        source: "Data source",
        sourceSynthetic: "Synthetic (Offline)",
        sourcePublic: "Binance Public API",
        emaFast: "EMA fast",
        emaSlow: "EMA slow",
        rsiMin: "RSI min",
        rsiMax: "RSI max",
        stopAtr: "Stop ATR (x)",
        targetRr: "Target R:R",
        runBtn: "Run backtest",
        runningBtn: "Running...",
        kpiReturn: "Total return",
        kpiWinRate: "Win rate",
        kpiProfitFactor: "Profit factor",
        kpiMaxDd: "Max drawdown",
        kpiSharpe: "Sharpe ratio",
        kpiTrades: "Total trades",
        equityCurveTitle: "Simulated equity curve",
        tradesTitle: "Backtest trade history",
        colEntryTime: "Entry time",
        colExitTime: "Exit time",
        colExitPrice: "Exit",
        colReason: "Exit reason",
        colRMult: "R-multiple",
        noTrades: "No trades triggered with the selected parameters.",
        subPnl: "Net PnL {pnl}",
        subWl: "{w}W / {l}L",
        subExpectancy: "Expectancy {exp}",
        subFinalEq: "Final {eq}",
        subAvgR: "Avg R {r}R",
        subFees: "Fees {fees}",
        curveSummary: "{bars} bars ({source}) | Equity {eq} | DD {dd}%",
        curveHover: "{time} | Equity {eq} | DD {dd}% | Price ${price}",
      },
      blotter: {
        positionsTitle: "Simulated spot positions",
        intentsTitle: "Execution intents & state machine",
        noPositions: "No simulated positions recorded yet.",
        noIntents: "No execution intents recorded yet.",
      },
      cols: {
        symbol: "Symbol",
        status: "Status",
        quantity: "Quantity",
        entryPrice: "Entry",
        markPrice: "Mark",
        stopTarget: "Stop / Target",
        pnl: "PnL (USD)",
        clientOrderId: "Client order ID",
        sideType: "Side / Type",
        price: "Price",
        state: "State",
        reconciliation: "Reconciliation",
        time: "Timestamp",
        asset: "Asset",
        freeBalance: "Free",
        lockedBalance: "Locked",
        ledgerStatus: "Ledger match",
      },
      reviews: {
        factFailClosed: "Fail-closed policy: errors or low confidence automatically default to HOLD",
        factMinConf: "Min confidence: {min}",
        factNoKeys: "Isolated: AI reviewer has zero exchange credentials and cannot override Risk Engine",
        empty: "No AI review decisions recorded.",
        confidence: "Confidence",
        regime: "Regime",
        latency: "Latency",
      },
      policy: {
        limitsTitle: "Hard-coded deterministic risk parameters",
        reconcileTitle: "Ledger reconciliation balances",
        matched: "MATCHED",
        summaryLine: "Status: {status} | Assets checked: {assets} | Orphans: {orphans} | Runs: {runs}",
        keys: {
          risk_per_trade_pct: "Risk per trade",
          max_daily_loss_pct: "Max daily loss lock",
          max_total_drawdown_pct: "Max total drawdown",
          max_position_value_pct: "Max position value",
          max_open_positions: "Max open positions",
          stop_atr_multiplier: "ATR stop multiplier",
          minimum_reward_risk: "Min reward-to-risk",
          target_reward_risk_ratio: "Target R:R ratio",
          max_signal_age_seconds: "Max signal age",
          max_price_deviation_pct: "Max price deviation",
          max_spread_pct: "Max spread",
          ai_minimum_confidence: "AI min confidence",
          allow_leverage: "Allow leverage",
          allow_short: "Allow short selling",
          human_approval_required: "Human approval required",
          live_trading_enabled: "Live trading enabled",
        },
        yes: "Enabled",
        no: "Disabled",
      },
      audit: {
        feedTitle: "Execution & operator audit log",
        alertsTitle: "System alerts",
        resolved: "Resolved",
        active: "Active",
      },
      disclaimer: {
        title: "Risk & Safety Notice",
        body: "This open-source software is provided for educational, research, and controlled testnet or paper simulation workflows. Cryptocurrency markets carry substantial risk of capital loss. Live trading is disabled by default and requires explicit environment configuration and risk verification. Nothing shown in Paper Simulation Mode represents live execution results or financial advice.",
      },
      modal: {
        killResetTitle: "Reset persistent kill switch",
        killResetDesc: "Resetting the kill switch re-enables trade proposal approvals. Verify portfolio balances and reconciliation status before proceeding.",
        reasonLabel: "Audit reason",
        defaultReason: "Operator verified balances and risk state",
        phraseLabel: "Type exact confirmation phrase: I CONFIRM RESET",
        cancel: "Cancel",
        confirmReset: "Confirm reset",
        phraseMismatch: "Confirmation phrase must match 'I CONFIRM RESET' exactly.",
      },
      enums: {
        ENTER_LONG: "ENTER LONG",
        HOLD: "HOLD",
        EXIT: "EXIT",
        OPEN: "OPEN",
        CLOSED_TP: "CLOSED (TP)",
        CLOSED_SL: "CLOSED (SL)",
        PENDING_APPROVAL: "PENDING",
        APPROVED: "APPROVED",
        REJECTED: "REJECTED",
        TEST_ORDER_VALIDATED: "TEST VALIDATED",
        PRECHECK_FAILED: "PRECHECK FAILED",
        TEST_ORDER_REJECTED: "TEST REJECTED",
        READY_FOR_TEST_ORDER: "READY",
        MATCHED: "MATCHED",
        NOT_SENT: "NOT SENT",
        CONFIRM: "CONFIRM",
        VETO: "VETO",
        ABSTAIN: "ABSTAIN",
        PASSED: "PASSED",
        BLOCKED: "BLOCKED",
        FAILED_CLOSED: "FAIL-CLOSED",
        CLEAN: "CLEAN",
        DRIFT_DETECTED: "DRIFT",
        NOMINAL: "NOMINAL",
        COOLDOWN: "COOLDOWN",
        BANNED: "BANNED",
        CLOSED: "CLOSED",
        TAKE_PROFIT: "TAKE PROFIT",
        STOP_LOSS: "STOP LOSS",
        STRATEGY_EXIT: "STRATEGY EXIT",
        END_OF_DATA: "END OF DATA",
      },
      toasts: {
        stepDone: "Simulated market advanced to tick #{tick}",
        resetDone: "Paper simulation reset to deterministic baseline",
        botPaused: "Trading pipeline paused",
        botResumed: "Trading pipeline resumed",
        killActivated: "Persistent kill switch engaged",
        killReset: "Kill switch reset and logged",
        proposalApproved: "Proposal approved and paper intent validated ({cid})",
        proposalRejected: "Proposal rejected and recorded in audit log",
        reconcileDone: "Reconciliation completed: {status} ({assets} assets)",
        syncPublicDone: "Synchronized live public Binance prices ({count} pairs, paper ledger only)",
        syncPublicOffline: "Public Binance feed unavailable; kept simulated paper prices",
        backtestDone: "Backtest finished: {trades} trades, return {ret}%",
        loadError: "Failed to sync dashboard data",
      },
    },

    vi: {
      pageTitle: "EzQuant — Bảng Điều Khiển Giao Dịch Thuật Toán & Rủi Ro",
      banner: {
        demoTitle: "Chế Độ Mô Phỏng Paper",
        demoDesc: "Dữ liệu thị trường mô phỏng và sổ cái paper đang hoạt động. Giao dịch tiền thật trên Binance mặc định luôn bị khóa.",
        liveGuard: "GIAO_DỊCH_THẬT: TẮT",
        testnetTitle: "Chế Độ Kiểm Thử Testnet",
        testnetDesc: "Hệ thống ở chế độ xác thực (validation-only). Mọi lệnh khớp thực tế trên sàn đều bị vô hiệu hóa.",
      },
      brand: {
        title: "EzQuant",
        subtitle: "Bảng Điều Khiển Rủi Ro & Thuật Toán · Tương thích Binance Spot",
      },
      states: {
        RUNNING_PAPER: "Đang chạy (Paper)",
        RUNNING_POSTGRES: "Đang chạy (Postgres)",
        PAUSED: "Đang tạm dừng",
        HALTED_KILL_SWITCH: "Đã kích hoạt Kill Switch",
      },
      stream: {
        live: "SSE: Trực tiếp",
        polling: "Dự phòng Polling",
        connecting: "SSE: Đang kết nối",
      },
      actions: {
        stepTick: "Tiến +1 nến",
        autoTickOff: "Tự động chạy",
        autoTickOn: "Tự động (3 giây)",
        syncPublic: "Đồng bộ giá thật",
        syncPublicTitle: "Lấy giá Spot công khai từ Binance (chỉ đọc) vào sổ cái Paper (Giao dịch thật luôn tắt)",
        resetDemo: "Đặt lại",
        apiDocs: "Tài liệu API",
      },
      meta: {
        tick: "Nhịp",
        updated: "Cập nhật",
      },
      kpi: {
        equity: "Tổng tài sản (Equity)",
        equitySub: "Ban đầu {start} / Đỉnh {peak}",
        dailyPnl: "Lãi/Lỗ trong ngày",
        dailyPnlSub: "Đã chốt {realized} / Đang mở {unrealized}",
        drawdown: "Mức sụt giảm (Drawdown)",
        drawdownSub: "Ngưỡng Kill Switch {limit}%",
        exposure: "Vị thế mở & phê duyệt",
        exposureSub: "{open} vị thế mở / {pending} chờ duyệt",
      },
      chart: {
        strategySignal: "Tín hiệu chiến lược",
        oscillatorTitle: "Chỉ báo động lượng & biến động — RSI(14) & ATR(14)",
        rsiLegend: "RSI(14) [vùng vào lệnh 50–68]",
        atrLegend: "ATR(14)",
        ruleEvaluation: "Đánh giá quy tắc tất định",
        noActiveSignal: "Chưa có tín hiệu vào lệnh mới",
        warmupReady: "Đủ dữ liệu khởi động ({n} nến đã đóng)",
        warmupPending: "Chưa đủ dữ liệu khởi động",
        entryLine: "VÀO LỆNH",
        stopLine: "CẮT LỖ",
        targetLine: "CHỐT LỜI",
      },
      risk: {
        title: "Hàng rào rủi ro & điều khiển",
        dailyLoss: "Khóa lỗ tối đa trong ngày",
        totalDrawdown: "Ngưỡng sụt giảm Kill Switch",
        positionCap: "Giới hạn tỷ trọng vị thế",
        rateLimiter: "Giới hạn tần suất API",
        reconciliation: "Đối soát sổ cái",
        spotOnly: "Ràng buộc Spot",
        noLeverage: "Chỉ Spot 1x Long",
        humanGate: "Cổng phê duyệt",
        required: "Bắt buộc duyệt tay",
      },
      controls: {
        pauseBot: "Tạm dừng bot",
        resumeBot: "Tiếp tục chạy",
        runReconcile: "Chạy đối soát ngay",
        engageKillSwitch: "Kích hoạt Kill Switch",
        resetKillSwitch: "Gỡ bỏ Kill Switch",
      },
      proposals: {
        queueTitle: "Hàng đợi phê duyệt lệnh",
        empty: "Hiện chưa có đề xuất giao dịch nào cần người vận hành phê duyệt.",
        entry: "Giá vào",
        stopLoss: "Cắt lỗ (SL)",
        takeProfit: "Chốt lời (TP)",
        riskBudget: "Rủi ro / R:R",
        aiVerdict: "Đánh giá AI",
        approve: "Phê duyệt",
        reject: "Từ chối",
      },
      tabs: {
        blotter: "Vị thế & sổ lệnh thực thi",
        reviews: "Bộ duyệt AI Reviewer",
        policy: "Chính sách rủi ro & đối soát",
        audit: "Nhật ký kiểm toán & cảnh báo",
        backtest: "Kiểm thử lịch sử (Backtest Lab)",
      },
      backtest: {
        symbol: "Cặp giao dịch",
        timeframe: "Khung thời gian",
        bars: "Số nến",
        source: "Nguồn dữ liệu",
        sourceSynthetic: "Giả lập tất định (Offline)",
        sourcePublic: "Binance Public API",
        emaFast: "EMA nhanh",
        emaSlow: "EMA chậm",
        rsiMin: "RSI tối thiểu",
        rsiMax: "RSI tối đa",
        stopAtr: "Hệ số SL (ATR)",
        targetRr: "Tỷ lệ R:R",
        runBtn: "Chạy kiểm thử",
        runningBtn: "Đang chạy...",
        kpiReturn: "Tổng lợi nhuận",
        kpiWinRate: "Tỷ lệ thắng",
        kpiProfitFactor: "Hệ số lợi nhuận (PF)",
        kpiMaxDd: "Sụt giảm tối đa",
        kpiSharpe: "Chỉ số Sharpe",
        kpiTrades: "Tổng số lệnh",
        equityCurveTitle: "Đường cong tài sản mô phỏng (Equity Curve)",
        tradesTitle: "Lịch sử lệnh kiểm thử",
        colEntryTime: "Giờ vào lệnh",
        colExitTime: "Giờ thoát lệnh",
        colExitPrice: "Giá thoát",
        colReason: "Lý do thoát",
        colRMult: "Bội số R",
        noTrades: "Không có lệnh nào khớp với bộ tham số hiện tại.",
        subPnl: "Lãi/Lỗ ròng {pnl}",
        subWl: "{w} thắng / {l} thua",
        subExpectancy: "Kỳ vọng {exp}",
        subFinalEq: "Cuối kỳ {eq}",
        subAvgR: "TB {r}R",
        subFees: "Phí {fees}",
        curveSummary: "{bars} nến ({source}) | Tài sản {eq} | Sụt giảm {dd}%",
        curveHover: "{time} | Tài sản {eq} | Sụt giảm {dd}% | Giá ${price}",
      },
      blotter: {
        positionsTitle: "Vị thế Spot mô phỏng",
        intentsTitle: "Trạng thái yêu cầu thực thi (Execution Intents)",
        noPositions: "Chưa có vị thế mô phỏng nào.",
        noIntents: "Chưa ghi nhận yêu cầu thực thi nào.",
      },
      cols: {
        symbol: "Cặp giao dịch",
        status: "Trạng thái",
        quantity: "Khối lượng",
        entryPrice: "Giá vào",
        markPrice: "Giá hiện tại",
        stopTarget: "Cắt lỗ / Chốt lời",
        pnl: "Lãi/Lỗ (USD)",
        clientOrderId: "Mã lệnh nội bộ",
        sideType: "Chiều / Loại",
        price: "Giá",
        state: "Trạng thái máy",
        reconciliation: "Đối soát",
        time: "Thời gian",
        asset: "Tài sản",
        freeBalance: "Khả dụng",
        lockedBalance: "Đang khóa",
        ledgerStatus: "Khớp sổ cái",
      },
      reviews: {
        factFailClosed: "Cơ chế Fail-closed: mọi lỗi hoặc độ tin cậy thấp tự động chuyển về HOLD",
        factMinConf: "Độ tin cậy tối thiểu: {min}",
        factNoKeys: "Cô lập quyền hạn: AI Reviewer không có API key sàn và không thể ghi đè Risk Engine",
        empty: "Chưa có bản ghi đánh giá từ AI.",
        confidence: "Độ tin cậy",
        regime: "Trạng thái thị trường",
        latency: "Độ trễ",
      },
      policy: {
        limitsTitle: "Tham số rủi ro cứng trong Risk Engine",
        reconcileTitle: "Số dư đối soát giữa sổ cái và sàn mô phỏng",
        matched: "KHỚP HOÀN TOÀN",
        summaryLine: "Trạng thái: {status} | Tài sản đã kiểm: {assets} | Lệnh mồ côi: {orphans} | Lượt chạy: {runs}",
        keys: {
          risk_per_trade_pct: "Rủi ro tối đa mỗi lệnh",
          max_daily_loss_pct: "Khóa lỗ tối đa theo ngày",
          max_total_drawdown_pct: "Ngưỡng sụt giảm tổng",
          max_position_value_pct: "Tỷ trọng vị thế tối đa",
          max_open_positions: "Số vị thế mở tối đa",
          stop_atr_multiplier: "Hệ số cắt lỗ theo ATR",
          minimum_reward_risk: "Tỷ lệ R:R tối thiểu",
          target_reward_risk_ratio: "Tỷ lệ R:R mục tiêu",
          max_signal_age_seconds: "Tuổi tín hiệu tối đa",
          max_price_deviation_pct: "Độ lệch giá tối đa",
          max_spread_pct: "Chênh lệch Spread tối đa",
          ai_minimum_confidence: "Ngưỡng tin cậy AI",
          allow_leverage: "Cho phép đòn bẩy",
          allow_short: "Cho phép bán khống (Short)",
          human_approval_required: "Bắt buộc người duyệt lệnh",
          live_trading_enabled: "Giao dịch tiền thật",
        },
        yes: "Bật",
        no: "Khóa",
      },
      audit: {
        feedTitle: "Nhật ký kiểm toán vận hành & thực thi",
        alertsTitle: "Cảnh báo hệ thống",
        resolved: "Đã xử lý",
        active: "Đang mở",
      },
      disclaimer: {
        title: "Cảnh Báo Rủi Ro & An Toàn Giao Dịch",
        body: "Phần mềm mã nguồn mở này phục vụ mục đích nghiên cứu, học thuật và vận hành kiểm thử trên Testnet hoặc chế độ mô phỏng Paper. Thị trường tiền điện tử tiềm ẩn rủi ro mất vốn cao. Giao dịch tiền thật bị khóa mặc định và yêu cầu cấu hình môi trường rõ ràng cùng quy trình xác minh rủi ro đầy đủ. Dữ liệu trong Chế Độ Mô Phỏng Paper không phản ánh kết quả giao dịch thật và không phải lời khuyên đầu tư.",
      },
      modal: {
        killResetTitle: "Xác nhận gỡ bỏ Kill Switch",
        killResetDesc: "Gỡ bỏ Kill Switch sẽ cho phép tiếp tục phê duyệt đề xuất lệnh mới. Hãy kiểm tra lại số dư và trạng thái đối soát trước khi xác nhận.",
        reasonLabel: "Lý do ghi nhật ký kiểm toán",
        defaultReason: "Người vận hành đã kiểm tra số dư và trạng thái rủi ro",
        phraseLabel: "Nhập chính xác cụm từ xác nhận: I CONFIRM RESET",
        cancel: "Hủy bỏ",
        confirmReset: "Xác nhận gỡ khóa",
        phraseMismatch: "Cụm từ xác nhận phải khớp chính xác 'I CONFIRM RESET'.",
      },
      enums: {
        ENTER_LONG: "VÀO LỆNH MUA",
        HOLD: "GIỮ / CHỜ",
        EXIT: "THOÁT LỆNH",
        OPEN: "ĐANG MỞ",
        CLOSED_TP: "CHỐT LỜI (TP)",
        CLOSED_SL: "CẮT LỖ (SL)",
        PENDING_APPROVAL: "CHỜ DUYỆT",
        APPROVED: "ĐÃ DUYỆT",
        REJECTED: "ĐÃ TỪ CHỐI",
        TEST_ORDER_VALIDATED: "ĐÃ XÁC THỰC",
        PRECHECK_FAILED: "LỖI PREFLIGHT",
        TEST_ORDER_REJECTED: "SÀN TỪ CHỐI",
        READY_FOR_TEST_ORDER: "SẴN SÀNG",
        MATCHED: "ĐÃ KHỚP",
        NOT_SENT: "CHƯA GỬI",
        CONFIRM: "XÁC NHẬN",
        VETO: "PHỦ QUYẾT",
        ABSTAIN: "TỪ CHỐI ĐÁNH GIÁ",
        PASSED: "ĐẠT NGƯỠNG",
        BLOCKED: "BỊ CHẶN",
        FAILED_CLOSED: "KHÓA AN TOÀN",
        CLEAN: "KHỚP SẠCH",
        DRIFT_DETECTED: "LỆCH DỮ LIỆU",
        NOMINAL: "ỔN ĐỊNH",
        COOLDOWN: "GIÃN CÁCH",
        BANNED: "BỊ KHÓA IP",
        CLOSED: "ĐÓNG (AN TOÀN)",
        TAKE_PROFIT: "CHỐT LỜI (TP)",
        STOP_LOSS: "CẮT LỖ (SL)",
        STRATEGY_EXIT: "THOÁT CHIẾN LƯỢC",
        END_OF_DATA: "KẾT THÚC DỮ LIỆU",
      },
      toasts: {
        stepDone: "Đã tiến thị trường mô phỏng tới nhịp #{tick}",
        resetDone: "Đã đặt lại trạng thái mô phỏng về mốc chuẩn ban đầu",
        botPaused: "Đã tạm dừng luồng giao dịch của bot",
        botResumed: "Đã khôi phục luồng giao dịch của bot",
        killActivated: "Đã kích hoạt Kill Switch khẩn cấp",
        killReset: "Đã gỡ bỏ Kill Switch và ghi nhật ký kiểm toán",
        proposalApproved: "Đã phê duyệt đề xuất và xác thực lệnh mô phỏng ({cid})",
        proposalRejected: "Đã từ chối đề xuất và lưu vào nhật ký kiểm toán",
        reconcileDone: "Đối soát hoàn tất: {status} ({assets} tài sản)",
        syncPublicDone: "Đã đồng bộ giá Binance công khai ({count} cặp, chỉ sổ cái Paper)",
        syncPublicOffline: "Không thể kết nối Binance Public API; giữ nguyên giá mô phỏng",
        backtestDone: "Kiểm thử hoàn tất: {trades} lệnh, lợi nhuận {ret}%",
        loadError: "Không thể đồng bộ dữ liệu bảng điều khiển",
      },
    },
  };

  function getSavedLocale() {
    try {
      const saved =
        global.localStorage.getItem(STORAGE_KEY) ||
        global.localStorage.getItem(LEGACY_STORAGE_KEY);
      if (saved === "vi" || saved === "en") return saved;
    } catch (_) {
      // Ignore storage failures in restricted contexts
    }
    return "en";
  }

  let currentLocale = getSavedLocale();

  function resolvePath(obj, path) {
    return path.split(".").reduce((acc, part) => (acc && acc[part] !== undefined ? acc[part] : undefined), obj);
  }

  function t(key, vars) {
    const table = MESSAGES[currentLocale] || MESSAGES.en;
    let text = resolvePath(table, key);
    if (text === undefined) {
      text = resolvePath(MESSAGES.en, key);
    }
    if (typeof text !== "string") {
      return key;
    }
    if (vars) {
      return text.replace(/\{(\w+)\}/g, (_, name) => (vars[name] !== undefined ? String(vars[name]) : `{${name}}`));
    }
    return text;
  }

  function enumLabel(code) {
    if (!code) return "--";
    const key = `enums.${code}`;
    const resolved = resolvePath(MESSAGES[currentLocale] || MESSAGES.en, key);
    return typeof resolved === "string" ? resolved : code;
  }

  function setLocale(lang) {
    if (lang !== "en" && lang !== "vi") return;
    currentLocale = lang;
    try {
      global.localStorage.setItem(STORAGE_KEY, lang);
    } catch (_) {
      // Ignore storage failures
    }
    document.documentElement.lang = lang;
    document.title = t("pageTitle");
    applyStaticTranslations();
  }

  function getLocale() {
    return currentLocale;
  }

  function formatDecimalText(text) {
    return String(text || "").replace(/(\d+\.\d{2})\d+/g, (match) => Number(match).toFixed(2));
  }

  function translateReason(rawReason) {
    const clean = formatDecimalText(rawReason);
    if (currentLocale !== "vi") return clean;

    const exactMap = {
      "All entry conditions met": "Đáp ứng đủ toàn bộ điều kiện vào lệnh",
      "EMA20 not above EMA50": "EMA20 chưa nằm trên EMA50",
      "Price not above EMA20": "Giá đóng cửa chưa nằm trên EMA20",
      "Volume below SMA20": "Khối lượng thấp hơn trung bình SMA20",
      "Position open, exit conditions not met": "Vị thế đang mở, chưa chạm điều kiện thoát lệnh",
      "Indicators warmup not complete": "Chưa hoàn tất giai đoạn khởi động chỉ báo",
      "Unresolved data gap": "Phát hiện khoảng trống dữ liệu chưa bù",
      "Missing indicator values despite warmup complete": "Thiếu giá trị chỉ báo sau khi khởi động",
    };
    if (exactMap[clean]) return exactMap[clean];

    let m = clean.match(/^Price ([\d.,]+) crossed below EMA20 ([\d.,]+)$/);
    if (m) return `Giá ${m[1]} cắt xuống dưới EMA20 ${m[2]}`;

    m = clean.match(/^RSI ([\d.,]+) outside \[50, 68\]$/);
    if (m) return `RSI(14) ở mức ${m[1]}, nằm ngoài vùng [50, 68]`;

    m = clean.match(/^Snapshot is stale\. Latency: ([\d.,]+)s$/);
    if (m) return `Dữ liệu bị trễ (${m[1]} giây)`;

    return clean;
  }

  function applyStaticTranslations() {
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (key) {
        el.textContent = t(key);
      }
    });
    document.querySelectorAll("[data-i18n-aria]").forEach((el) => {
      const key = el.getAttribute("data-i18n-aria");
      if (key) {
        el.setAttribute("aria-label", t(key));
      }
    });
    document.querySelectorAll("[data-i18n-title]").forEach((el) => {
      const key = el.getAttribute("data-i18n-title");
      if (key) {
        el.setAttribute("title", t(key));
      }
    });
    document.querySelectorAll("[data-lang]").forEach((btn) => {
      const isActive = btn.getAttribute("data-lang") === currentLocale;
      btn.classList.toggle("is-active", isActive);
      btn.setAttribute("aria-pressed", String(isActive));
    });
  }

  global.BTB_I18N = {
    t,
    enumLabel,
    translateReason,
    setLocale,
    getLocale,
    applyStaticTranslations,
  };
})(window);

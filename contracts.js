(() => {
  const form = document.getElementById("trade");
  const { symbol, entry, stop, balance, risk, scope, exit, leverage } = form.elements;
  const byId = id => document.getElementById(id);
  const priceFields = [entry, stop, exit];
  const drafts = {};
  let mode;
  let draft;
  const cash = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const assetAmount = new Intl.NumberFormat("en-US", { maximumFractionDigits: 8 });
  const scientific = new Intl.NumberFormat("en-US", { notation: "scientific", maximumSignificantDigits: 5 });

  function storageKey() {
    return "contract-calculator." + mode;
  }

  function loadDraft() {
    let saved;
    try {
      saved = JSON.parse(localStorage.getItem(storageKey()));
    } catch { /* Keep edits in this tab when storage is unavailable. */ }
    return {
      symbol: saved?.symbol, scope: saved?.scope, wallet: mode === "linear" ? saved?.wallet : undefined, risk: saved?.risk,
      leverage: saved?.leverage, instruments: { ...saved?.instruments }
    };
  }

  function restoreInstrument() {
    const saved = draft.instruments[symbol.value];
    for (const field of priceFields) {
      field.value = typeof saved?.[field.name] === "string" ? saved[field.name] : "";
    }
    const amount = mode === "inverse" ? saved?.held : draft.wallet;
    balance.value = typeof amount === "string" ? amount : "";
  }

  function saveDraft() {
    draft.symbol = symbol.value;
    draft.scope = scope.value;
    draft.risk = risk.value;
    draft.leverage = leverage.value;
    const instrument = Object.fromEntries(priceFields.map(field => [field.name, field.value]));
    if (mode === "inverse") instrument.held = balance.value;
    else draft.wallet = balance.value;
    draft.instruments[symbol.value] = instrument;
    try {
      localStorage.setItem(storageKey(), JSON.stringify(draft));
      byId("storage-error").hidden = true;
    } catch {
      byId("storage-error").hidden = false;
    }
  }

  function read(field) {
    const value = field.valueAsNumber;
    const valid = Number.isFinite(value) && (field === balance ? value >= 0 : value > 0) && field.validity.valid;
    const invalid = !valid && (field.value !== "" || field.validity.badInput);
    field.setAttribute("aria-invalid", String(invalid));
    const messages = { leverage: "Use leverage of 1× or higher.", risk: "Enter a percentage above 0 and up to 100." };
    const message = field === balance ? "Enter zero or a positive balance." : messages[field.name] || "Enter a positive number.";
    byId(field.id + "-error").textContent = invalid ? message : "";
    return valid ? value : NaN;
  }

  function show(id, value, currency, signed = false) {
    const output = document.getElementById(id);
    const valid = Number.isFinite(value);
    output.classList.toggle("positive", valid && signed && value > 0);
    output.classList.toggle("negative", valid && value < 0);
    if (!valid) {
      output.textContent = "—";
      return;
    }
    const magnitude = Math.abs(value);
    const isAsset = currency !== "USDT" && currency !== "%";
    const precision = isAsset ? 1e-8 : 0.01;
    const small = magnitude > 0 && magnitude < precision;
    const format = small || magnitude >= 1e15 ? scientific : isAsset ? assetAmount : cash;
    const sign = value < 0 ? "−" : signed && value > 0 ? "+" : "";
    const suffix = currency === "%" ? "%" : " " + currency;
    output.textContent = sign + format.format(magnitude) + suffix;
  }

  function showDetail(id, value, currency, signed = false) {
    show(id, value, currency, signed);
    byId(id).hidden = !Number.isFinite(value);
  }

  function describeInstrument() {
    const asset = symbol.value;
    const inverse = mode === "inverse";
    const metal = asset === "XAU" || asset === "XAG";
    byId("balance-label").textContent = inverse ? asset + " held" : "Wallet size";
    byId("balance-unit").textContent = inverse ? (metal ? "troy oz" : asset) : "USDT";
    byId("settlement-symbol").textContent = inverse ? asset + " collateral" : asset + " / USDT";
    byId("metal-note").hidden = !metal;
    byId("metal-note").textContent = "Metal prices are USDT per troy ounce." +
      (inverse ? " The inverse model illustrates metal settlement." : "");
  }

  function render() {
    const entryPrice = read(entry);
    const stopPrice = read(stop);
    const inverse = mode === "inverse";
    const riskPercent = read(risk);
    const multiple = read(leverage);
    const requestedExit = read(exit);
    const hasExit = exit.value !== "" || exit.validity.badInput;
    const exitPrice = hasExit ? requestedExit : stopPrice;
    if (entryPrice === stopPrice) {
      stop.setAttribute("aria-invalid", "true");
      byId("stop-error").textContent = "Stop-loss price must differ from entry.";
    }
    const trade = calculateContractRisk({
      entry: entryPrice, stop: stopPrice, balance: read(balance), inverse, riskPercent, scope: scope.value
    });
    const total = scope.value === "total";
    byId("scope-hint").textContent = total && inverse
      ? "Allow for the change in your holdings before sizing the contract."
      : "Apply the risk budget to the contract loss at the stop.";
    byId("budget-note").hidden = !(total && trade.budget > 0 && trade.contractBudget === 0 && trade.quantity === 0);
    const badge = byId("direction");
    badge.hidden = !trade.direction;
    badge.textContent = trade.direction > 0 ? "Long" : trade.direction < 0 ? "Short" : "";
    badge.dataset.side = badge.textContent;
    show("wallet-entry", trade.walletAtEntry, "USDT");
    show("damage", trade.budget, "USDT");
    show("holding-pnl", trade.holdingsPnl, "USDT", true);
    show("contract-budget", trade.contractBudget, "USDT");
    show("wallet-change", trade.walletChange, "USDT", true);
    const asset = symbol.value;
    const settlement = inverse ? asset : "USDT";
    show("wallet-stop", trade.walletBalanceAtStop, settlement);
    showDetail("wallet-return", trade.walletReturn, "%", true);
    if (inverse && Number.isFinite(trade.walletReturn)) byId("wallet-return").append(" in USDT terms");
    show("stop-percent", trade.stopPercent, "%");
    const stopPnlInAsset = trade.stopPnl / stopPrice;
    show("stop-pnl", inverse ? stopPnlInAsset : trade.stopPnl, settlement, true);
    showDetail("stop-pnl-equivalent", inverse ? trade.stopPnl : stopPnlInAsset, inverse ? "USDT" : asset);

    show("position-size", inverse ? trade.quantity : trade.notional, settlement);
    showDetail("position-equivalent", inverse ? trade.notional : trade.quantity, inverse ? "USDT" : asset);

    const profitUSDT = trade.direction * (exitPrice - entryPrice) * trade.quantity;
    const marginUSDT = trade.notional / multiple;
    const profit = inverse ? profitUSDT / exitPrice : profitUSDT;
    const margin = inverse ? trade.quantity / multiple : marginUSDT;
    byId("pnl-label").textContent = hasExit ? "P&L at exit" : "P&L at stop";
    show("exit-pnl", profit, settlement, true);
    showDetail("exit-equivalent", inverse ? profitUSDT : NaN, "USDT", true);
    show("margin", margin, settlement);
    showDetail("margin-equivalent", inverse ? marginUSDT : NaN, "USDT");
    show("margin-return", profit / margin * 100, "%", true);
    show("margin-equity", (margin + profit) * (inverse ? exitPrice : 1), "USDT");
  }

  function openView() {
    mode = location.hash === "#inverse" ? "inverse" : "linear";
    const inverse = mode === "inverse";
    draft = drafts[mode] ??= loadDraft();
    form.reset();
    if (Array.from(symbol.options).some(option => option.value === draft.symbol)) symbol.value = draft.symbol;
    const defaultScope = inverse ? "contract" : "total";
    scope.value = ["contract", "total"].includes(draft.scope) ? draft.scope : defaultScope;
    for (const field of [risk, leverage]) {
      if (typeof draft[field.name] === "string") field.value = draft[field.name];
    }
    restoreInstrument();
    for (const link of document.querySelectorAll(".contract-switch a")) {
      if (link.hash === "#" + mode) link.setAttribute("aria-current", "true");
      else link.removeAttribute("aria-current");
    }
    byId("holdings-row").hidden = !inverse;
    byId("wallet-formula").textContent = inverse
      ? "Wallet at entry = asset held × entry price. Holdings P&L = asset held × (stop − entry). Contract only uses the risk budget directly. Total wallet adds holdings P&L to that budget, with a minimum contract loss budget of zero. Wallet at stop includes both holdings and contract P&L."
      : "Wallet at entry equals the USDT balance. Both risk targets use the same contract loss budget. Wallet at stop equals the starting balance plus contract P&L at the stop.";
    byId("intro-copy").textContent = inverse
      ? "Set your entry, stop and risk budget to see how the trade affects your collateral."
      : "Set your entry, stop and risk budget to see how the trade affects your USDT wallet.";
    byId("settlement-title").textContent = inverse ? "Inverse settlement" : "Linear settlement";
    byId("return-label").textContent = inverse ? "Return on asset margin" : "Return on USDT margin";
    byId("settlement-formula").textContent = inverse
      ? "For a long, asset settlement = entry notional × (1 / entry − 1 / exit). A short reverses the sign. Multiply by the exit price for the USDT equivalent."
      : "For a long, USDT settlement = quantity × (exit − entry). A short reverses the sign.";
    const source = byId("formula-source");
    source.href = "https://www.bybit.com/en/help-center/article/Profit-Loss-calculations-" +
      (inverse ? "Inverse-Contracts" : "USDT-Contract");
    source.textContent = "Bybit " + mode + " P&L formulas";
    byId("storage-error").hidden = true;
    describeInstrument();
    render();
  }

  window.addEventListener("hashchange", openView);
  form.addEventListener("submit", event => event.preventDefault());
  form.addEventListener("input", event => {
    if (event.target === symbol) {
      restoreInstrument();
      describeInstrument();
    }
    render();
    saveDraft();
  });
  openView();
})();

// Linear balances are USDT. Inverse balances are quantities of the underlying asset.
function calculateContractRisk({ entry, stop, balance, inverse, riskPercent, scope }) {
  const walletAtEntry = inverse ? balance * entry : balance;
  const budget = walletAtEntry * (riskPercent / 100);
  const gap = entry - stop;
  const distance = gap === 0 ? NaN : Math.abs(gap);
  const holdingsPnl = inverse ? balance * (stop - entry) : 0;
  let contractBudget = budget;
  if (scope === "total") {
    contractBudget = Math.max(0, budget + holdingsPnl);
    // Decimal prices can leave a rounding residue when holdings exactly consume the budget.
    if (holdingsPnl < 0 && contractBudget <= Number.EPSILON * walletAtEntry) contractBudget = 0;
  }
  const quantity = contractBudget / distance;
  const notional = quantity * entry;
  const stopPnl = -quantity * distance;
  const walletChange = holdingsPnl + stopPnl;

  return {
    walletAtEntry, budget, holdingsPnl, contractBudget, quantity, notional, stopPnl, walletChange,
    direction: Math.sign(gap),
    stopPercent: distance / entry * 100,
    walletBalanceAtStop: inverse ? balance + stopPnl / stop : balance + stopPnl,
    walletReturn: walletChange / walletAtEntry * 100
  };
}

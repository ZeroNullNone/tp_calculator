const CompoundProjection = (() => {
  const schedules = {
    daily: { periods: 365, interval: "day", rateLabel: "Daily" },
    monthly: { periods: 12, interval: "month", rateLabel: "Monthly" },
    yearly: { periods: 1, interval: "year", rateLabel: "Annual" },
  };

  function calculate({ startingFund, returnRate, years, frequency }) {
    if (!Number.isFinite(startingFund) || startingFund <= 0) {
      return { field: "starting-fund", error: "Starting fund must be greater than zero." };
    }
    if (!Number.isFinite(returnRate) || returnRate < 0 || returnRate > 100) {
      return { field: "return-rate", error: "Return rate must be between 0% and 100%." };
    }
    if (!Number.isInteger(years) || years < 1 || years > 50) {
      return { field: "time-horizon", error: "Time horizon must be a whole number from 1 to 50 years." };
    }

    const periods = schedules[frequency].periods;
    const balanceAt = year => startingFund * (1 + returnRate / 100) ** (periods * year);
    const projectedBalance = balanceAt(years);
    if (!Number.isFinite(projectedBalance)) {
      return { error: "This combination produces a balance too large to display." };
    }

    const annualBalances = Array.from({ length: years + 1 }, (_, year) => balanceAt(year));
    const segments = 64;
    const curve = Array.from({ length: segments + 1 }, (_, i) => balanceAt(years * i / segments));
    return {
      projectedBalance,
      growth: projectedBalance - startingFund,
      multiplier: projectedBalance / startingFund,
      annualBalances,
      curve,
    };
  }

  return { schedules, calculate };
})();

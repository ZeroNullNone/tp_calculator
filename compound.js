(() => {
  const byId = id => document.getElementById(id);
  const fundInput = byId("starting-fund");
  const rateInput = byId("return-rate");
  const horizonInput = byId("time-horizon");
  const currencyInput = byId("currency");
  const frequencyOptions = document.querySelector(".frequency-options");
  const formatters = new Map();
  let frequency = "yearly";

  function money(value, signed = false) {
    const currency = currencyInput.value;
    const notation = value >= 1e15 ? "scientific" : "standard";
    const signDisplay = signed ? "exceptZero" : "auto";
    const key = [currency, notation, signDisplay].join("-");
    if (!formatters.has(key)) {
      formatters.set(key, new Intl.NumberFormat("en-US", {
        style: "currency", currency, currencyDisplay: "narrowSymbol", notation, signDisplay,
        minimumFractionDigits: 2, maximumFractionDigits: 2,
      }));
    }
    return formatters.get(key).format(value);
  }

  function showGrowth(element, value) {
    const formatted = money(value, true);
    element.textContent = formatted;
    element.classList.toggle("positive", formatted.startsWith("+"));
  }

  function drawChart(result, years, subtitle) {
    const left = 28;
    const right = 692;
    const bottom = 292;
    const height = 258;
    const scaleY = balance => bottom - balance / result.projectedBalance * height / 1.08;
    const startY = scaleY(result.curve[0]);
    const last = result.curve.length - 1;
    const line = result.curve.map((balance, i) => {
      const x = left + i / last * (right - left);
      return (i === 0 ? "M" : "L") + x.toFixed(2) + "," + scaleY(balance).toFixed(2);
    }).join(" ");

    byId("chart-subtitle").textContent = subtitle;
    byId("growth-chart").setAttribute("aria-label",
      "Projected balance from " + money(result.curve[0]) + " to " + money(result.projectedBalance) +
      " over " + years + ". " + subtitle + ".");
    byId("chart-line").setAttribute("d", line);
    byId("chart-growth-area").setAttribute("d", line + " L" + right + "," + startY + " H" + left + " Z");
    byId("chart-starting-area").setAttribute("y", startY);
    byId("chart-starting-area").setAttribute("height", bottom - startY);
    byId("chart-baseline").setAttribute("d", "M" + left + "," + startY + " H" + right);
    byId("chart-end").setAttribute("cy", scaleY(result.projectedBalance));
    byId("chart-fund-label").setAttribute("y", startY - 10);
    byId("chart-fund-label").textContent = money(result.curve[0]);
    byId("chart-end-year").textContent = "Year " + (result.annualBalances.length - 1);
  }

  function showTable(balances, schedule) {
    const rows = document.createDocumentFragment();
    for (let year = 1; year < balances.length; year++) {
      const row = document.createElement("tr");
      const yearHeading = document.createElement("th");
      yearHeading.scope = "row";
      yearHeading.textContent = "Year " + year;
      row.append(yearHeading);
      row.insertCell().textContent = money(balances[year - 1]);
      row.insertCell().textContent = schedule.periods;
      showGrowth(row.insertCell(), balances[year] - balances[year - 1]);
      row.insertCell().textContent = money(balances[year]);
      rows.append(row);
    }
    byId("yearly-rows").replaceChildren(rows);
    byId("row-count").textContent = (balances.length - 1) + (balances.length === 2 ? " yearly row" : " yearly rows");
    const unit = schedule.periods === 1 ? " application." : " applications.";
    byId("compound-detail-note").textContent = "Each row rolls up " + schedule.periods + " " +
      schedule.rateLabel.toLowerCase() + " rate" + unit;
  }

  function update() {
    const startingFund = fundInput.valueAsNumber;
    const years = horizonInput.valueAsNumber;
    const result = CompoundProjection.calculate({ startingFund, returnRate: rateInput.valueAsNumber, years, frequency });
    const schedule = CompoundProjection.schedules[frequency];
    const periodLabel = schedule.rateLabel.toLowerCase();
    const rate = rateInput.value || "0";
    const horizon = years + (years === 1 ? " year" : " years");
    byId("rate-label").textContent = schedule.rateLabel + " return rate";
    byId("rate-interval").textContent = "Applied every " + schedule.interval;
    byId("return-rate-note").textContent = rate + "% is applied at every selected " + periodLabel + " interval.";
    byId("selected-horizon").textContent = horizon;
    byId("preview-years").textContent = years + " yr";
    horizonInput.style.setProperty("--range-progress", ((years - 1) / 49 * 100) + "%");

    for (const input of [fundInput, rateInput, horizonInput]) {
      const invalid = result.field === input.id;
      input.setAttribute("aria-invalid", String(invalid));
      if (invalid) input.setAttribute("aria-describedby", "calculator-error");
      else if (input === rateInput) input.setAttribute("aria-describedby", "return-rate-note");
      else input.removeAttribute("aria-describedby");
    }
    byId("calculator-error").hidden = !result.error;
    byId("calculator-error").textContent = result.error || "";
    byId("projection-empty").hidden = !result.error;
    byId("projection-content").hidden = Boolean(result.error);
    if (result.error) {
      byId("preview-balance").textContent = "Check inputs";
      byId("empty-note").textContent = result.error;
      byId("projection-announcement").textContent = "";
      return;
    }

    const finalBalance = money(result.projectedBalance);
    const balanceElement = byId("projected-balance");
    const previous = balanceElement.textContent;
    byId("preview-balance").textContent = finalBalance;
    byId("projection-announcement").textContent = "After " + horizon + ", projected balance " + finalBalance + ".";
    byId("result-context").textContent = rate + "% " + periodLabel + " rate · " + schedule.periods + "× / yr";
    byId("result-horizon").textContent = horizon;
    balanceElement.textContent = finalBalance;
    showGrowth(byId("earned"), result.growth);
    byId("multiplier").textContent = result.multiplier.toFixed(2);
    byId("composition-start").style.transform = "scaleX(" + (startingFund / result.projectedBalance) + ")";
    byId("composition-fund").textContent = money(startingFund);
    showGrowth(byId("composition-growth"), result.growth);
    drawChart(result, horizon, rate + "% " + periodLabel + " rate · " + periodLabel + " compounding");
    showTable(result.annualBalances, schedule);
    if (previous && previous !== finalBalance && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      balanceElement.animate([{ opacity: 0.55 }, { opacity: 1 }], { duration: 180, easing: "ease-out" });
    }
  }

  for (const input of [fundInput, rateInput, horizonInput]) input.addEventListener("input", update);
  currencyInput.addEventListener("change", update);
  frequencyOptions.addEventListener("click", event => {
    const selected = event.target.closest("[data-frequency]");
    if (!selected) return;
    frequency = selected.dataset.frequency;
    for (const button of frequencyOptions.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button === selected));
    }
    update();
  });
  update();
})();

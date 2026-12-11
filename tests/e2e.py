"""Run with python tests/e2e.py (requires Playwright and Chrome on Windows)."""
import argparse
import json
import math
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts" / "e2e"


def rgb(element, property_name="color"):
    """Normalize any CSS color notation to sRGB before checking its visual meaning."""
    return element.evaluate("""(node, property) => {
        const ctx = document.createElement("canvas").getContext("2d");
        ctx.fillStyle = getComputedStyle(node)[property];
        ctx.fillRect(0, 0, 1, 1);
        return [...ctx.getImageData(0, 0, 1, 1).data];
    }""", property_name)


def verify_sign_color(element, positive):
    red, green, blue, alpha = rgb(element)
    assert alpha == 255
    if positive:
        assert green > max(red, blue), (element.inner_text(), red, green, blue)
    else:
        assert red > max(green, blue), (element.inner_text(), red, green, blue)


def verify_card(panel):
    assert panel.evaluate("""node => {
        const style = getComputedStyle(node);
        return parseFloat(style.borderTopWidth) > 0 && parseFloat(style.borderLeftWidth) > 0
            && parseFloat(style.borderTopLeftRadius) > 0;
    }"""), panel


def verify_theme(page, theme):
    toggle = page.get_by_role("button", name="Dark mode", exact=True)
    expect(toggle).to_have_attribute("aria-pressed", str(theme == "dark").lower())
    next_theme = "light" if theme == "dark" else "dark"
    expect(toggle).to_have_attribute("title", f"Switch to {next_theme} mode")
    assert not toggle.inner_text().strip()
    expect(toggle.locator(".icon-moon")).to_be_visible(visible=theme == "light")
    expect(toggle.locator(".icon-sun")).to_be_visible(visible=theme == "dark")
    bounds = toggle.bounding_box()
    assert bounds and bounds["width"] >= 44 and bounds["height"] >= 44, bounds
    canvas = rgb(page.locator("html"), "backgroundColor")
    assert canvas[3] == 255, canvas
    assert (max(canvas[:3]) < 100 if theme == "dark" else min(canvas[:3]) > 220), (theme, canvas)
    if theme == "dark":
        current_page = page.locator('.page-nav [aria-current="page"]')
        underline = rgb(current_page, "borderBottomColor")
        assert underline == [0x8A, 0xB4, 0xFF, 255], (current_page.inner_text(), underline)


def capture_themes(page, filename, *, positive=None, negative=None):
    for theme in ["dark", "light"]:
        page.emulate_media(color_scheme=theme)
        verify_theme(page, theme)
        if positive:
            verify_sign_color(positive, True)
        if negative:
            verify_sign_color(negative, False)
        suffix = "-dark" if theme == "dark" else ""
        page.screenshot(path=ARTIFACTS / f"{filename}{suffix}.png", full_page=True, animations="disabled")


def verify_theme_choices(browser, base_url):
    with browser.new_context(viewport={"width": 320, "height": 844}, color_scheme="dark") as context:
        page = context.new_page()
        page.goto(base_url)
        toggle = page.get_by_role("button", name="Dark mode", exact=True)
        verify_theme(page, "dark")
        page.emulate_media(color_scheme="light")
        verify_theme(page, "light")
        toggle.click()
        verify_theme(page, "dark")
        for name in ["TP Calculator", "Compound", "Contracts"]:
            page.get_by_role("navigation", name="Calculators", exact=True).get_by_role("link", name=name, exact=True).click()
            verify_navigation(page, name)
            verify_theme(page, "dark")
            toggle.click()
            verify_theme(page, "light")
            toggle.click()
            verify_theme(page, "dark")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            for item in page.get_by_role("banner").get_by_role("link").all() + [toggle]:
                item.click(trial=True)
                bounds = item.bounding_box()
                assert bounds and bounds["x"] >= 0 and bounds["x"] + bounds["width"] <= 321, (name, bounds)
        page.reload()
        verify_theme(page, "dark")
        page.emulate_media(color_scheme="dark")
        page.emulate_media(color_scheme="light")
        verify_theme(page, "dark")
        toggle.focus()
        toggle.press("Space")
        verify_theme(page, "light")
        page.emulate_media(color_scheme="dark")
        verify_theme(page, "light")
        page.reload()
        verify_theme(page, "light")
    return {"scenario": "Accessible moon and sun buttons switch all three pages, follow system preferences, and remember manual choices on navigation and reload at 320px"}


def verify_navigation(page, current):
    brand = page.get_by_role("banner").get_by_role("link", name="FN Calculator", exact=True)
    assert brand.locator("img").evaluate("img => img.complete && img.naturalWidth > 0")
    assert page.locator('link[rel="icon"]').get_attribute("href") == brand.locator("img").get_attribute("src")
    links = page.get_by_role("navigation", name="Calculators", exact=True).get_by_role("link")
    assert links.all_inner_texts() == ["Contracts", "TP Calculator", "Compound"]
    assert links.evaluate_all("links => links.map(a => a.getAttribute('href'))") == [
        "index.html", "tp.html", "compound.html"
    ]
    assert links.evaluate_all("links => links.filter(a => a.ariaCurrent === 'page').map(a => a.innerText)") == [current]


def verify_badge(page, direction):
    badge = page.locator("#direction")
    assert badge.inner_text() == direction
    verify_sign_color(badge, direction == "Long")


def verify_compound(page):
    page.get_by_role("link", name="Compound", exact=True).click()
    verify_navigation(page, "Compound")
    page.get_by_role("heading", level=1, name="Compound Calculator").wait_for()
    assert "noindex" in page.locator('meta[name="robots"]').get_attribute("content")
    summary = page.get_by_role("region", name="Projection summary")
    table = page.get_by_role("table", name="Yearly compound detail")
    starting = page.get_by_role("spinbutton", name="Starting fund")
    horizon = page.get_by_role("slider", name="Time horizon")
    currency = page.get_by_role("combobox", name="Currency")
    rate = page.get_by_role("spinbutton", name="Annual return rate")
    assert starting.input_value() == "10000" and rate.input_value() == "8" and horizon.input_value() == "10"
    assert page.get_by_role("button", name="Annually", exact=True).get_attribute("aria-pressed") == "true"
    assert currency.locator("option").evaluate_all("options => options.map(o => o.value)") == [
        "USD", "MYR", "SGD", "EUR", "GBP", "AUD"
    ]

    def balance(expected):
        expect(summary.get_by_role("heading", level=2)).to_contain_text(expected)
        assert expected in summary.get_by_role("img").get_attribute("aria-label")
        assert table.locator("tbody tr").last.get_by_role("cell").last.inner_text() == expected

    balance("$21,589.25")
    expect(table.locator("tbody tr")).to_have_count(10)
    assert table.locator("tbody tr").first.get_by_role("cell").all_inner_texts() == [
        "$10,000.00", "1", "+$800.00", "$10,800.00"
    ]
    verify_sign_color(table.get_by_text("+$800.00", exact=True), True)
    expect(summary.get_by_role("img")).to_be_visible()
    capture_themes(page, "compound-desktop", positive=table.get_by_text("+$800.00", exact=True))
    for width in [1024, 820, 540, 390, 320]:
        page.set_viewport_size({"width": width, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        verify_navigation(page, "Compound")
        if width == 390:
            expect(page.locator(".mobile-result-preview")).to_contain_text("$21,589.25")
            expect(page.locator(".mobile-result-preview")).to_be_in_viewport()
            capture_themes(page, "compound-mobile", positive=table.get_by_text("+$800.00", exact=True))
    page.set_viewport_size({"width": 1440, "height": 1000})

    starting.fill("25000")
    balance("$53,973.12")
    starting.fill("10000")
    horizon.fill("20")
    balance("$46,609.57")
    horizon.fill("10")
    page.get_by_role("button", name="Monthly", exact=True).click()
    balance("$102,529,929.43")
    expect(page.get_by_role("spinbutton", name="Monthly return rate")).to_have_value("8")
    assert table.locator("tbody tr").first.get_by_role("cell").nth(1).inner_text() == "12"
    currency.select_option("EUR")
    balance("€102,529,929.43")
    page.get_by_role("button", name="Daily", exact=True).click()
    assert "E" in table.locator("tbody tr").last.get_by_role("cell").last.inner_text()
    rate = page.get_by_role("spinbutton", name="Daily return rate")
    rate.fill("0.1")
    starting.fill("1000")
    horizon.fill("1")
    balance("€1,440.25")
    assert table.locator("tbody tr").first.get_by_role("cell").nth(1).inner_text() == "365"
    rate.fill("0")
    balance("€1,000.00")
    gain = table.locator("tbody tr").first.get_by_role("cell").nth(2)
    assert "0.00" in gain.inner_text()
    neutral = rgb(gain)
    rate.fill("0.1")
    assert rgb(gain) != neutral

    alert = page.get_by_role("alert")
    for field, invalid, message, reset in [
        (starting, "0", "Starting fund", "1000"),
        (starting, "", "Starting fund", "1000"),
        (rate, "-1", "Return rate", "0.1"),
        (rate, "101", "Return rate", "0.1"),
        (rate, "", "Return rate", "0.1"),
    ]:
        field.fill(invalid)
        expect(alert).to_contain_text(message)
        expect(field).to_have_attribute("aria-invalid", "true")
        expect(table).to_be_hidden()
        field.fill(reset)
        balance("€1,440.25")
    rate.fill("100")
    horizon.fill("50")
    expect(alert).to_contain_text("too large")
    expect(table).to_be_hidden()
    rate.fill("0")
    balance("€1,000.00")
    expect(table.locator("tbody tr")).to_have_count(50)
    assert all(word not in summary.inner_text() for word in ["Infinity", "NaN"])

    page.get_by_role("link", name="Contracts", exact=True).click()
    verify_navigation(page, "Contracts")
    page.go_back()
    verify_navigation(page, "Compound")
    return [
        {"scenario": "Static Compound page, desktop and mobile navigation, default annual projection",
         "projected_balance": "$21,589.25"},
        {"scenario": "Starting fund and duration changes, per-period monthly and daily rates, currencies and yearly rows",
         "monthly_default": "$102,529,929.43", "daily_one_year_at_0.1_percent": "€1,440.25"},
        {"scenario": "Zero growth, invalid or blank fields, overflow and recovery through 50 years"},
    ]


def verify_contracts(page):
    el = page.locator
    assert page.title() == "Contract Calculator"
    verify_navigation(page, "Contracts")
    modes = page.get_by_role("navigation", name="Contract type")
    assert modes.get_by_role("link").all_inner_texts() == ["Linear", "Inverse"]
    assert modes.get_by_role("link", name="Linear").get_attribute("aria-current") == "true"
    assert el("#leverage").input_value() == "100"
    assert el("#scope").input_value() == "total"

    def fill(**values):
        for name, value in values.items():
            el("#" + name).fill(str(value))

    def shows(**values):
        observed = {}
        for name, expected in values.items():
            observed[name] = el("#" + name.replace("_", "-")).inner_text()
            assert observed[name] == expected, (name, observed[name], expected)
        return observed

    def english_page():
        assert el("html").get_attribute("lang") == "en"
        assert page.evaluate(r"!/\p{Script=Han}/u.test(document.body.textContent)")
        assert page.evaluate(r"!/\bUSD\b/.test(document.body.textContent)")

    def open_mode(name):
        modes.get_by_role("link", name=name).click()
        expect(el("#settlement-title")).to_have_text(name + " settlement")

    def verify_layout():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        form_grid = el("#trade .contract-fields")
        assert form_grid.count() == 1
        assert form_grid.locator("input, select").count() == 8
        form = el("#trade")
        verify_card(form)
        metrics = form.locator(".trade-summary")
        summary_box = metrics.bounding_box()
        fields_box = form_grid.bounding_box()
        assert summary_box["y"] >= fields_box["y"] + fields_box["height"] - 1
        amounts = [metrics.locator("#" + field) for field in ("position-size", "stop-percent", "stop-pnl", "wallet-stop")]
        for result in amounts:
            assert result.evaluate("""node => {
                for (let ancestor = node; ancestor; ancestor = ancestor.parentElement) {
                    if (["fixed", "sticky"].includes(getComputedStyle(ancestor).position)) return false;
                }
                return true;
            }"""), result
        columns = form_grid.evaluate("grid => getComputedStyle(grid).gridTemplateColumns.split(' ').length")
        width = page.viewport_size["width"]
        assert columns == (4 if width > 760 else 2 if width > 360 else 1), (width, columns)
        if width > 760:
            tracks = metrics.evaluate("grid => getComputedStyle(grid).gridTemplateColumns.split(' ').map(parseFloat)")
            assert len(tracks) == 4 and max(tracks) - min(tracks) < 1, tracks
            positions = [metric.bounding_box() for metric in amounts]
            assert max(item["y"] for item in positions) - min(item["y"] for item in positions) <= 1
            assert all(left["x"] < right["x"] for left, right in zip(positions, positions[1:]))
        cards = el(".contract-results .contract-card")
        assert cards.count() == 2
        expect(cards.first.get_by_role("heading", name="Risk breakdown")).to_be_visible()
        for card in cards.all():
            verify_card(card)
        risk_box, settlement_box = [card.bounding_box() for card in cards.all()]
        form_box = form.bounding_box()
        assert risk_box["y"] >= form_box["y"] + form_box["height"] - 1
        if width > 760:
            assert abs(risk_box["y"] - settlement_box["y"]) < 1
            assert risk_box["x"] + risk_box["width"] < settlement_box["x"]
        if width <= 520:
            assert risk_box["y"] + risk_box["height"] <= settlement_box["y"]
        assert form_grid.evaluate("""grid => {
            const bounds = grid.getBoundingClientRect();
            return [...grid.querySelectorAll("input,select")].every(field => {
                const rect = field.getBoundingClientRect();
                return rect.width > 0 && rect.left >= bounds.left - 1 && rect.right <= bounds.right + 1;
            });
        }""")
        for selector, primary_id in [("#position-equivalent", "position-size"), ("#stop-pnl-equivalent", "stop-pnl")]:
            secondary = el(selector)
            assert secondary.is_visible()
            assert secondary.evaluate("""(amount, id) => {
                const primary = document.getElementById(id);
                return amount.getBoundingClientRect().top >= primary.getBoundingClientRect().bottom
                    && parseFloat(getComputedStyle(amount).fontSize) < parseFloat(getComputedStyle(primary).fontSize);
            }""", primary_id)

    english_page()
    assert page.get_by_label("Wallet size", exact=True).is_visible()
    assert el("#balance-unit").inner_text() == "USDT"
    # Old drafts may include an extra balance, which must not affect the single-balance model.
    page.evaluate("""() => {
        localStorage.setItem("contract-calculator.linear", JSON.stringify({instruments: {BTC: {held: "8"}}}));
        localStorage.setItem("contract-calculator.inverse", JSON.stringify({wallet: "80000"}));
    }""")
    page.reload()
    shows(position_size="—", stop_percent="—", exit_pnl="—")
    assert el("#stop-pnl-equivalent").is_hidden()
    fill(entry=47000, stop=48000, exit=41000, balance=30000, risk=5, leverage=100)
    verify_badge(page, "Short")
    reference = shows(position_size="70,500.00 USDT", position_equivalent="1.5 BTC", stop_percent="2.13%",
                      stop_pnl="−1,500.00 USDT", stop_pnl_equivalent="−0.03125 BTC", wallet_stop="28,500.00 USDT",
                      wallet_return="−5.00%", damage="1,500.00 USDT", contract_budget="1,500.00 USDT",
                      wallet_change="−1,500.00 USDT", exit_pnl="+9,000.00 USDT", margin="705.00 USDT",
                      margin_return="+1,276.60%", margin_equity="9,705.00 USDT")
    page.set_viewport_size({"width": 1133, "height": 1000})
    page.emulate_media(color_scheme="dark")
    el("#leverage").blur()
    verify_layout()
    verify_sign_color(el("#stop-pnl"), False)
    verify_sign_color(el("#exit-pnl"), True)
    trade_box = el("#trade").bounding_box()
    reports_box = el(".contract-results").bounding_box()
    top = trade_box["y"] - 10
    page.screenshot(path=ARTIFACTS / "contracts-reference-dark.png", full_page=True, animations="disabled",
                    clip={"x": 0, "y": top, "width": 1133,
                          "height": reports_box["y"] + reports_box["height"] - top + 10})
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.emulate_media(color_scheme="light")
    fill(entry="", stop="", exit="")
    fill(balance=30000, risk=10)
    shows(wallet_entry="30,000.00 USDT", damage="3,000.00 USDT", position_size="—")
    fill(entry=50000, stop=45000)
    verify_badge(page, "Long")
    shows(position_size="30,000.00 USDT", position_equivalent="0.6 BTC", stop_percent="10.00%",
          stop_pnl="−3,000.00 USDT", stop_pnl_equivalent="−0.06666667 BTC", wallet_stop="27,000.00 USDT",
          margin="300.00 USDT", exit_pnl="−3,000.00 USDT")
    fill(leverage=2, exit=62500)
    shows(exit_pnl="+7,500.00 USDT", margin_return="+50.00%", margin_equity="22,500.00 USDT",
          stop_pnl_equivalent="−0.06666667 BTC")
    verify_sign_color(el("#exit-pnl"), True)
    verify_sign_color(el("#stop-pnl"), False)
    fill(stop=55000)
    verify_badge(page, "Short")
    shows(exit_pnl="−7,500.00 USDT", stop_pnl_equivalent="−0.05454545 BTC")
    fill(stop=50000)
    assert el("#stop").get_attribute("aria-invalid") == "true"
    shows(position_size="—", wallet_stop="—")
    assert el("#direction").is_hidden() and el("#stop-pnl-equivalent").is_hidden()
    fill(stop=49000, exit="", balance=25000, leverage=10)
    el("#scope").select_option("total")
    cash_example = shows(position_size="125,000.00 USDT", position_equivalent="2.5 BTC", wallet_stop="22,500.00 USDT", wallet_return="−10.00%")
    fill(balance="")
    shows(wallet_entry="—", position_size="—")
    fill(balance=25000)
    el("#scope").select_option("contract")
    page.reload()
    assert el("#scope").input_value() == "contract"
    shows(position_size="125,000.00 USDT", wallet_stop="22,500.00 USDT", wallet_return="−10.00%")
    el("#scope").select_option("total")
    verify_layout()
    el("#scope").blur()
    capture_themes(page, "contracts-desktop", positive=el("#direction"), negative=el("#stop-pnl"))

    open_mode("Inverse")
    assert page.get_by_label("BTC held", exact=True).is_visible()
    assert el("#balance-unit").inner_text() == "BTC"
    assert el("#entry").input_value() == "" and el("#balance").input_value() == ""
    assert el("#leverage").input_value() == "100"
    assert el("#scope").input_value() == "contract"
    shows(position_size="—")
    fill(balance=0.5, entry=50000, stop=49000, risk=10)
    contract_example = shows(position_size="2.5 BTC", position_equivalent="125,000.00 USDT",
                             exit_pnl="−0.05102041 BTC", stop_pnl="−0.05102041 BTC", stop_pnl_equivalent="−2,500.00 USDT",
                             wallet_stop="0.44897959 BTC", wallet_return="−12.00% in USDT terms")
    el("#scope").select_option("total")
    page.reload()
    assert el("#scope").input_value() == "total"
    total_example = shows(position_size="2 BTC", position_equivalent="100,000.00 USDT", holding_pnl="−500.00 USDT",
                          exit_pnl="−0.04081633 BTC", exit_equivalent="−2,000.00 USDT",
                          margin="0.02 BTC", margin_equivalent="1,000.00 USDT",
                          wallet_stop="0.45918367 BTC", wallet_return="−10.00% in USDT terms")
    fill(exit=62500, leverage=10)
    shows(exit_pnl="+0.4 BTC", margin="0.2 BTC", margin_equity="37,500.00 USDT")
    el("#leverage").blur()
    capture_themes(page, "inverse-desktop", positive=el("#exit-pnl"), negative=el("#stop-pnl"))
    fill(leverage=2)
    shows(exit_pnl="+0.4 BTC", exit_equivalent="+25,000.00 USDT", margin_return="+40.00%",
          margin_equity="87,500.00 USDT", stop_pnl="−0.04081633 BTC", stop_pnl_equivalent="−2,000.00 USDT",
          wallet_stop="0.45918367 BTC")
    fill(stop=51000, exit="")
    verify_badge(page, "Short")
    shows(holding_pnl="+500.00 USDT", contract_budget="3,000.00 USDT", position_size="3 BTC",
          stop_pnl="−0.05882353 BTC", wallet_stop="0.44117647 BTC")
    fill(stop=45000)
    shows(contract_budget="0.00 USDT", position_size="0 BTC", wallet_stop="0.5 BTC")
    assert el("#budget-note").is_visible()
    fill(stop=40000)
    shows(contract_budget="0.00 USDT", wallet_stop="0.5 BTC", wallet_return="−20.00% in USDT terms")
    assert el("#budget-note").is_visible()
    fill(entry=33.3, stop=29.97, balance=5)
    shows(contract_budget="0.00 USDT", position_size="0 BTC", wallet_stop="5 BTC")
    fill(entry=50000, balance=0.5)
    fill(stop=49000)
    assert el("#budget-note").is_hidden()
    for name in ["balance", "entry", "stop", "risk"]:
        field = el("#" + name)
        previous = field.input_value()
        field.fill("-1")
        assert field.get_attribute("aria-invalid") == "true"
        shows(position_size="—")
        field.fill(previous)
    fill(risk=100.01)
    shows(damage="—", position_size="—")
    fill(risk=0.5)
    shows(damage="125.00 USDT", contract_budget="0.00 USDT")
    fill(risk=100)
    shows(damage="25,000.00 USDT")
    fill(risk=10, leverage=0, exit=-1)
    shows(position_size="2 BTC", margin="—", exit_pnl="—")
    fill(leverage=3, exit="")
    for symbol, entry, stop, balance, notional in [
        ("ETH", "3000", "3150", "10", "60,000.00 USDT"),
        ("XAU", "2000", "1950", "15", "120,000.00 USDT"),
        ("XAG", "25", "26.5", "1200", "50,000.00 USDT"),
    ]:
        el("#symbol").select_option(symbol)
        assert el("#entry").input_value() == "" and el("#balance").input_value() == ""
        assert page.get_by_label(symbol + " held", exact=True).is_visible()
        el("#scope").select_option("contract")
        fill(entry=entry, stop=stop, balance=balance)
        shows(position_equivalent=notional, stop_pnl_equivalent="−3,000.00 USDT",
              stop_pnl=f"−{3000 / float(stop):.8f} {symbol}")
        assert el("#position-size").inner_text().endswith(" " + symbol)
        assert el("#wallet-stop").inner_text().endswith(" " + symbol)
        assert el("#metal-note").is_visible() == (symbol in ["XAU", "XAG"])
    page.reload()
    assert el("#settlement-title").inner_text() == "Inverse settlement"
    assert el("#symbol").input_value() == "XAG"
    assert el("#balance").input_value() == "1200"
    assert el("#leverage").input_value() == "3"
    el("#symbol").select_option("BTC")
    assert el("#balance").input_value() == "0.5"
    el("#scope").select_option("total")
    shows(position_size="2 BTC")
    open_mode("Linear")
    assert el("#leverage").input_value() == "10" and el("#scope").input_value() == "total"
    shows(position_size="125,000.00 USDT", position_equivalent="2.5 BTC", wallet_stop="22,500.00 USDT")
    el("#symbol").select_option("ETH")
    assert el("#balance").input_value() == "25000" and el("#balance-unit").inner_text() == "USDT"
    el("#symbol").select_option("BTC")
    page.go_back()
    expect(el("#settlement-title")).to_have_text("Inverse settlement")
    page.go_forward()
    expect(el("#settlement-title")).to_have_text("Linear settlement")
    for name in ["Inverse", "Linear"]:
        open_mode(name)
        for width in [820, 520, 390, 320]:
            page.set_viewport_size({"width": width, "height": 844})
            verify_layout()
        assert el("#settlement-title").inner_text() == name + " settlement"
        capture_themes(page, name.lower() + "-mobile", negative=el("#stop-pnl"))
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.get_by_role("link", name="TP Calculator", exact=True).click()
    english_page()
    fill(entry=1234)
    page.get_by_role("link", name="Contracts", exact=True).click()
    assert el("#settlement-title").inner_text() == "Linear settlement"
    shows(position_size="125,000.00 USDT", position_equivalent="2.5 BTC")
    page.get_by_role("link", name="TP Calculator", exact=True).click()
    assert el("#entry").input_value() == "1,234.00"
    fill(entry="")
    return [{"scenario": "Linear USDT wallet", "observed": cash_example},
            {"scenario": "Inverse sizing from 0.5 BTC", "contract_only": contract_example, "total_wallet": total_example},
            {"scenario": "Short offset, exhausted budgets, optional exit and validation"},
            {"scenario": "Independent contract and symbol drafts, navigation and English UI"},
            {"scenario": "Four live metrics inside Trade setup, followed by risk and settlement cards on desktop and mobile"},
            {"scenario": "Reference BTC short with a 5% risk budget and 100x leverage", "observed": reference}]


def verify_profit_comparison_typography(page):
    summary = page.locator(".comparison .summary")
    amounts = summary.locator("strong")
    expect(amounts).to_have_text(["+2,399.76", "+15.82%", "+2.48"])
    page.evaluate("() => document.fonts.ready.then(() => true)")
    widths = [320, 390, 621, 1024, 1249, 1250, 1440, 1920]
    for width in widths:
        page.set_viewport_size({"width": width, "height": 1000})
        assert summary.evaluate("grid => grid.scrollWidth <= grid.clientWidth"), width
        lines = amounts.evaluate_all("""nodes => nodes.map(node => {
            const range = document.createRange();
            range.selectNodeContents(node);
            const text = range.getBoundingClientRect();
            const cell = node.parentElement.getBoundingClientRect();
            return {
                value: node.textContent, top: text.top,
                count: range.getClientRects().length,
                fits: text.left >= cell.left - 1 && text.right <= cell.right + 1
            };
        })""")
        assert all(line["count"] == 1 and line["fits"] for line in lines), (width, lines)
        if width > 620:
            tops = [line["top"] for line in lines]
            assert max(tops) - min(tops) <= 1, (width, lines)
        if width == 1250:
            page.emulate_media(color_scheme="dark")
            verify_theme(page, "dark")
            page.locator(".comparison").screenshot(path=ARTIFACTS / "tp-profit-comparison-desktop-dark.png")
            page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 1440, "height": 1000})
    return {"scenario": "Profit comparison amounts fit their columns and share a desktop baseline", "widths": widths}


def verify(browser, base_url):
    context = browser.new_context(viewport={"width": 1440, "height": 1000}, color_scheme="light")
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda response: errors.append(f"{response.status} {response.url}") if response.status >= 400 else None)
    page.set_default_timeout(5000)
    page.goto(base_url)
    el = page.locator
    prices = el('[data-key="price"]')
    weights = el('[data-key="allocation"]')
    results = verify_contracts(page)

    def metric(selector, expected):
        raw = el(selector).get_attribute("data-value")
        assert raw is not None and math.isclose(float(raw), expected, rel_tol=1e-12, abs_tol=1e-9), (selector, raw, expected)
        return float(raw)

    def scenario(name, direction, single, average, profit, difference):
        verify_badge(page, direction)
        metrics = {key: metric("#" + key, expected) for key, expected in [
            ("single-profit", single), ("avg-b", average), ("profit-b", profit), ("difference", difference)
        ]}
        metric("#improvement", difference / single * 100)
        notional = float(el("#notional").get_attribute("data-value"))
        metric("#points", difference / notional * 100)
        results.append({"scenario": name, "observed": metrics})

    def allocations():
        return [float(field.input_value()) for field in weights.all()]

    def blocked():
        for selector in ["#avg-b", "#profit-b", "#difference", "#improvement", "#points"]:
            assert el(selector).inner_text() == "—", selector
        assert el("#compare-note").is_visible()
        assert el("#chart-b").evaluate("bar => bar.offsetWidth") == 0

    def quick(preset):
        el(f'.tools [data-preset="{preset}"]').click()

    def verify_tp_layout():
        plan = el(".tp-plan")
        comparisons = el(".tp-comparisons")
        verify_card(plan)
        verify_card(comparisons)
        setup = el(".trade-form").bounding_box()
        editor = plan.locator(".editor").bounding_box()
        presets = plan.locator(".presets").bounding_box()
        summary = comparisons.locator(".comparison").bounding_box()
        plan_box, compare_box = plan.bounding_box(), comparisons.bounding_box()
        assert plan_box["y"] + plan_box["height"] < compare_box["y"]
        assert abs(setup["x"] - plan_box["x"]) < 1 and abs(plan_box["x"] - compare_box["x"]) < 1
        assert abs(setup["width"] - plan_box["width"]) < 1 and abs(plan_box["width"] - compare_box["width"]) < 1
        assert setup["y"] + setup["height"] <= editor["y"] + 1
        assert editor["y"] + editor["height"] <= summary["y"] + 1
        viewport_width = page.viewport_size["width"]
        if viewport_width == 1440:
            inputs = [el("#" + key).bounding_box() for key in ["entry", "size", "single"]]
            assert max(box["y"] for box in inputs) - min(box["y"] for box in inputs) <= 1
            assert editor["x"] + editor["width"] <= presets["x"] + 1
            preset_table = comparisons.locator(".preset-comparison").bounding_box()
            assert summary["x"] + summary["width"] <= preset_table["x"] + 1
        elif viewport_width <= 540:
            assert editor["y"] + editor["height"] <= presets["y"] + 1
            assert presets["y"] + presets["height"] <= summary["y"] + 1

    assert page.title() == "TP Calculator" and el("html").get_attribute("lang") == "en"
    assert el("h1").inner_text() == "TP Calculator"
    verify_navigation(page, "TP Calculator")
    results.append({"scenario": "FN Calculator branding and three-page navigation"})
    assert el("input:not([type=range])").evaluate_all("fields => fields.every(f => f.value === '')")
    assert el(".tools [aria-pressed=true]").count() == 0
    assert not el(".error:visible").count() and not el("#results").is_visible()
    assert not el("[data-asset]").count() and not el("select").count()
    assert page.get_by_role("heading", name="Compare allocation presets").is_visible()
    assert el("#preset-rows tr:visible").count() == 7
    assert el("#preset-rows tr:first-child th").inner_text() == "Current split"
    assert el("#preset-rows .current td").first.inner_text() == "— / — / —"
    verify_tp_layout()
    page.screenshot(path=ARTIFACTS / "initial.png", full_page=True)
    results.append({"scenario": "Blank first visit and English interface"})

    splits = {"equal": [33.34, 33.33, 33.33], "front": [50, 30, 20], "back": [20, 30, 50],
              "conservative": [70, 20, 10], "aggressive": [10, 20, 70], "balanced": [25, 50, 25]}
    for key, expected in splits.items():
        quick(key)
        assert allocations() == expected
        selected = el('.tools [aria-pressed=true]')
        assert selected.get_attribute("data-preset") == key
        red, green, blue, alpha = rgb(selected, "borderTopColor")
        assert blue > max(red, green) and alpha == 255
        assert selected.evaluate("el => getComputedStyle(el).backgroundColor") != el('.tools [aria-pressed=false]').first.evaluate("el => getComputedStyle(el).backgroundColor")
        caption = el(f'.tools [data-preset="{key}"] .preset-ratio').inner_text()
        assert [float(n) for n in caption.split(" / ")] == expected
    results.append({"scenario": "All six three-level presets match the reference before entering prices"})
    quick("conservative")
    el("#entry").fill("100")
    el("#size").fill("2")
    el("#single").fill("130")
    for i, price in enumerate(["130", "110", "120"]):
        prices.nth(i).fill(price)
    assert allocations() == [10, 70, 20]
    metric("#avg-b", 114)
    for selector in ["#single-profit", ".level:first-child .profit", "#profit-a", "#profit-b", "#rate-a", "#rate-b", ".current td:nth-child(4)"]:
        verify_sign_color(el(selector), True)
    for selector in ["#difference", "#improvement", "#points", ".current td:nth-child(5)", ".current td:nth-child(6)"]:
        verify_sign_color(el(selector), False)
    results.append({"scenario": "Profit and return stay green while negative differences turn red"})
    assert el("#chart-a").evaluate("bar => bar.offsetWidth") > el("#chart-b").evaluate("bar => bar.offsetWidth") > 0
    page.reload()
    metric("#avg-b", 114)
    assert el("#preset-rows tr:first-child th").inner_text() == "Current split"
    assert el('.tools [data-preset="conservative"]').get_attribute("aria-pressed") == "true"
    results.append({"scenario": "Preset chosen first follows execution order and survives reload"})

    el("#entry").fill("70095.53")
    el("#size").fill("1.05")
    el("#single").fill("52000")
    el("#add").click()
    for i, price in enumerate(["54000", "52000", "50000", "48000"]):
        prices.nth(i).fill(price)
    quick("equal")
    scenario("Four-target short, equal weight", "Short", 19000.3065, 51000, 20050.3065, 1050)
    assert el("#difference").inner_text() == "+1,050.00"
    assert el("#difference").evaluate("el => el.classList.contains('positive')")
    metric("#notional", 73600.3065)
    metric(".level:first-child .qty", .2625)
    metric(".level:first-child .profit", 4225.076625)
    capture_themes(page, "desktop", positive=el("#profit-b"), negative=el('#preset-rows [data-preset="conservative"] td:nth-child(5)'))

    quick("front")
    assert allocations() == [40, 30, 20, 10]
    scenario("Four-target short, front-loaded", "Short", 19000.3065, 52000, 19000.3065, 0)
    assert rgb(el("#difference")) not in [rgb(el("#profit-b")), rgb(el("#direction"))]
    prices.nth(0).fill("48000")
    prices.nth(3).fill("54000")
    quick("front")
    assert allocations() == [10, 30, 20, 40], (allocations(), prices.evaluate_all("items => items.map(el => el.value)"))
    metric("#difference", 0)
    results.append({"scenario": "Unsorted short targets follow execution order"})

    el(".remove").last.click()
    el("#entry").fill("4043.22")
    el("#size").fill("24")
    el("#single").fill("3400")
    for i, price in enumerate(["3400", "3300", "3200"]):
        prices.nth(i).fill(price)
    quick("front")
    scenario("Three-target short, front-loaded", "Short", 15437.28, 3330, 17117.28, 1680)
    el('#preset-rows [data-preset="equal"] button').click()
    assert allocations() == [33.34, 33.33, 33.33]
    el("#entry").fill("4032.22")
    results.append(verify_profit_comparison_typography(page))
    el("#size").fill("12.3456789")
    page.reload()
    assert el("#size").input_value() == "12.3456789"
    assert allocations() == [33.34, 33.33, 33.33]
    results.append({"scenario": "User inputs persist in a single instrument-independent calculation"})
    el("#entry").fill("60000")
    el("#size").fill("1")
    el("#single").fill("70000")
    for i, (price, weight) in enumerate(zip([65000, 70000, 75000], [20, 30, 50])):
        prices.nth(i).fill(str(price))
        weights.nth(i).fill(str(weight))
    scenario("Long trade", "Long", 10000, 71500, 11500, 1500)
    el("#add").click()
    assert prices.last.input_value() == "" and weights.last.input_value() == ""
    assert [float(w.input_value()) for w in weights.all()[:-1]] == [20, 30, 50]
    metric("#difference", 1500)
    weights.last.fill("0")
    prices.last.fill("59000")
    metric("#difference", 1500)
    weights.last.fill("10")
    assert "10.00%" in el("#allocation-note").inner_text()
    assert prices.last.get_attribute("aria-invalid") == "true"
    blocked()
    weights.nth(0).fill("10")
    metric("#allocation", 100)
    blocked()
    prices.last.fill("")
    blocked()
    el("#single").fill("60000")
    assert el("#single-error").is_visible()
    assert el("#single-profit").inner_text() == "—"
    el("#single").fill("70000")
    results.append({"scenario": "Add, remove, zero-weight rows, excess and wrong-side or empty targets"})

    el(".remove").last.click()
    el("#normalize").click()
    assert allocations() == [11.11, 33.33, 55.56]
    metric("#allocation", 100)
    prices.nth(0).fill("75000")
    prices.nth(2).fill("65000")
    quick("front")
    assert allocations() == [20, 30, 50]
    assert el("#difference").evaluate("el => el.classList.contains('negative')")
    el('#preset-rows [data-preset="back"] td').first.click()
    assert allocations() == [50, 30, 20]
    el('input[type="range"]').first.focus()
    el('input[type="range"]').first.press("ArrowRight")
    assert allocations() == [50.01, 30, 20]
    assert not el(".tools [aria-pressed=true]").count()
    weights.nth(0).fill("13.333")
    assert weights.nth(0).get_attribute("aria-invalid") == "true"
    assert el("#normalize").is_disabled()
    blocked()
    for invalid in ["-1", "101", ""]:
        weights.nth(0).fill(invalid)
        blocked()
    for i in range(3):
        weights.nth(i).fill("0")
    el("#normalize").click()
    assert allocations() == [33.34, 33.33, 33.33]
    results.append({"scenario": "Normalization, zero-total weights, preset table, long execution order and slider precision"})

    for count in [4, 5, 6, 7, 8, 9, 10, 11]:
        el("#add").click()
        prices.last.fill(str(75000 + count * 1000))
        for preset in splits:
            quick(preset)
            assert sum(round(v * 100) for v in allocations()) == 10000
            metric("#allocation", 100)
    while prices.count() > 1:
        el(".remove").last.click()
    assert el(".remove").is_disabled()
    quick("equal")
    assert allocations() == [100]
    for selector in ["#entry", "#size", "#single", '[data-key="price"]']:
        field = el(selector)
        field.focus()
        original = field.input_value()
        for invalid in ["", "0", "-2", "abc"]:
            field.fill(invalid)
            blocked()
            if invalid or selector == '[data-key="price"]':
                assert field.get_attribute("aria-invalid") == "true"
            assert all(s not in el("body").inner_text() for s in ["Infinity", "NaN"])
        field.fill(original)
    prices.first.fill("76000.123456789")
    prices.first.blur()
    assert prices.first.input_value() == "76,000.12"
    metric("#avg-b", 76000.123456789)
    prices.first.focus()
    assert prices.first.input_value() == "76000.123456789"
    results.append({"scenario": "1 to 11 levels, exact percentage totals, invalid fields and full internal precision"})

    # Exercise the empty and completed states in the same mobile viewport.
    page.evaluate("localStorage.clear()")
    page.reload()
    for width in [1440, 1024, 820, 768, 540, 390, 320]:
        page.set_viewport_size({"width": width, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        assert el(".tools .shape:visible").count() == 6, width
        verify_tp_layout()
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(color_scheme="dark")
    assert page.evaluate("matchMedia('(prefers-color-scheme: dark)').matches")
    el("#entry").fill("100")
    el("#size").fill("2")
    el("#single").fill("120")
    for i, value in enumerate(["110", "120", "130"]):
        prices.nth(i).fill(value)
    quick("aggressive")
    metric("#difference", 12)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    capture_themes(page, "tp-mobile", positive=el("#profit-b"))
    results.append({"scenario": "Responsive widths 320–1440 px and mobile under system dark preference"})
    page.set_viewport_size({"width": 1440, "height": 1000})
    results.extend(verify_compound(page))
    results.append(verify_theme_choices(browser, base_url))
    page.goto((ROOT / "compound.html").as_uri())
    expect(page.get_by_role("region", name="Projection summary").get_by_role("heading", level=2)).to_contain_text("$21,589.25")
    results.append({"scenario": "Compound calculator opens directly from the filesystem without a server or build"})
    assert not errors, errors
    context.close()
    return results


def verify_browser_restart(chromium, channel, base_url):
    url = base_url + "tp.html"
    with TemporaryDirectory(prefix="tp-calculator-e2e-") as profile:
        with chromium.launch_persistent_context(profile, channel=channel) as session:
            page = session.pages[0]
            page.goto(url)
            page.locator("#entry").fill("101.123456789")
            page.locator("#size").fill("3.125")
            page.locator("#single").fill("115")
            page.locator("#add").click()
            for field, price in zip(page.locator('[data-key="price"]').all(), ["110", "112", "120"]):
                field.fill(price)
            page.locator('.tools [data-preset="balanced"]').click()
            page.locator('[data-key="allocation"]').first.fill("17.25")
            page.locator('input[type="range"]').first.press("ArrowRight")
            saved_weights = [field.input_value() for field in page.locator('[data-key="allocation"]').all()]

        with chromium.launch_persistent_context(profile, channel=channel) as session:
            page = session.pages[0]
            page.goto(url)
            page.locator("#entry").focus()
            assert page.locator("#entry").input_value() == "101.123456789"
            assert page.locator("#size").input_value() == "3.125"
            assert page.locator("#single").input_value() == "115.00"
            assert [f.input_value() for f in page.locator('[data-key="price"]').all()] == ["110.00", "112.00", "120.00", ""]
            assert [f.input_value() for f in page.locator('[data-key="allocation"]').all()] == saved_weights
            assert saved_weights[0] == "17.26"
            assert not page.locator(".tools [aria-pressed=true]").count()
            assert page.locator("#results").is_hidden()
    return {"scenario": "Full browser restart restores exact inputs, custom slider weights and an unfinished fourth target"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="chrome" if sys.platform == "win32" else "chromium")
    args = parser.parse_args()
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    report = ARTIFACTS / "results.json"
    try:
        handler = partial(SimpleHTTPRequestHandler, directory=ROOT)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as playwright:
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                base_url = f"http://127.0.0.1:{server.server_port}/"
                browser = playwright.chromium.launch(channel=args.channel)
                results = verify(browser, base_url)
                data = {"status": "passed", "browser": browser.version, "checks": results}
                browser.close()
                results.append(verify_browser_restart(playwright.chromium, args.channel, base_url))
            finally:
                server.shutdown()
    except Exception as exc:
        report.write_text(json.dumps({"status": "failed", "error": repr(exc)}, indent=2), encoding="utf-8")
        raise
    report.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"PASS: {len(results)} scenario groups; report at {report}")

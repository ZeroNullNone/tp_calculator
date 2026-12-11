(() => {
  const key = "fn-calculator.theme";
  const system = window.matchMedia("(prefers-color-scheme: dark)");
  const root = document.documentElement;
  const themeColor = document.querySelector('meta[name="theme-color"]');
  let choice = null;

  function readChoice() {
    try {
      const saved = localStorage.getItem(key);
      choice = saved === "light" || saved === "dark" ? saved : null;
    } catch { /* Keep the current choice if storage is unavailable. */ }
  }

  function applyTheme() {
    const theme = choice ?? (system.matches ? "dark" : "light");
    root.dataset.theme = theme;
    themeColor.content = theme === "dark" ? "#13151d" : "#ffffff";
    const toggle = document.getElementById("theme-toggle");
    if (toggle) {
      toggle.setAttribute("aria-pressed", String(theme === "dark"));
      toggle.title = theme === "dark" ? "Switch to light mode" : "Switch to dark mode";
    }
  }

  // Resolve the saved preference before the first stylesheet paints.
  readChoice();
  applyTheme();
  system.addEventListener("change", applyTheme);
  document.addEventListener("DOMContentLoaded", () => {
    applyTheme();
    document.getElementById("theme-toggle").addEventListener("click", () => {
      choice = root.dataset.theme === "dark" ? "light" : "dark";
      try {
        localStorage.setItem(key, choice);
      } catch { /* The toggle still works for this page. */ }
      applyTheme();
    });
  });
  window.addEventListener("storage", event => {
    if (event.key === key || event.key === null) {
      readChoice();
      applyTheme();
    }
  });
  window.addEventListener("pageshow", event => {
    if (event.persisted) {
      readChoice();
      applyTheme();
    }
  });
})();

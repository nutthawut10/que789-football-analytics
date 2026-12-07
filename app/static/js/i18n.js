(() => {
  const messages = window.I18N_MESSAGES || {};
  let lang = window.I18N_LANG || "en";

  function format(text, vars) {
    if (!vars || !text) return text;
    return String(text).replace(/\{(\w+)\}/g, (_, k) =>
      vars[k] != null ? String(vars[k]) : `{${k}}`
    );
  }

  function t(key, vars) {
    const raw = messages[key];
    if (raw == null) return format(key, vars);
    return format(raw, vars);
  }

  function setLang(next) {
    const langNext = next === "th" ? "th" : "en";
    try {
      localStorage.setItem("q789_lang", langNext);
    } catch (e) {}
    // Cookie for server-rendered templates (1 year)
    const maxAge = 60 * 60 * 24 * 365;
    document.cookie = `q789_lang=${langNext};path=/;max-age=${maxAge};samesite=lax`;
    window.location.reload();
  }

  function bindSwitcher() {
    document.querySelectorAll("[data-set-lang]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.preventDefault();
        setLang(btn.getAttribute("data-set-lang"));
      });
      const active = (btn.getAttribute("data-set-lang") || "") === lang;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
  }

  // Prefer cookie/localStorage sync on first paint if server defaulted to en
  try {
    const stored = localStorage.getItem("q789_lang");
    if (stored && (stored === "en" || stored === "th")) {
      const hasCookie = document.cookie.split(";").some((c) => c.trim().startsWith("q789_lang="));
      if (!hasCookie) {
        const maxAge = 60 * 60 * 24 * 365;
        document.cookie = `q789_lang=${stored};path=/;max-age=${maxAge};samesite=lax`;
      }
      if (stored !== lang && !hasCookie) {
        let alreadySynced = false;
        try {
          alreadySynced = sessionStorage.getItem("q789-lang-sync") === "1";
          if (!alreadySynced) sessionStorage.setItem("q789-lang-sync", "1");
        } catch (err) {
          alreadySynced = true;
        }
        if (!alreadySynced) {
          setLang(stored);
          return;
        }
      }
    }
  } catch (e) {}

  document.addEventListener("DOMContentLoaded", bindSwitcher);
  if (document.readyState !== "loading") bindSwitcher();

  window.Que789I18n = { t, setLang, lang, messages };
  window.t = t;
})();

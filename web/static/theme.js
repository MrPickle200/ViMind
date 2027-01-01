const ViMindTheme = (() => {
  const key = "vimind_chat_state_v1";
  const root = document.documentElement;

  function read() {
    try {
      return JSON.parse(localStorage.getItem(key)) || {};
    } catch {
      return {};
    }
  }

  function sync() {
    const theme = read().settings?.theme === "dark" ? "dark" : "light";
    root.dataset.theme = theme;
    return theme;
  }

  function watch(onChange = () => {}) {
    const refresh = () => onChange(sync());
    window.addEventListener("storage", event => {
      if (event.key === key || event.key === null) refresh();
    });
    window.addEventListener("pageshow", event => {
      if (event.persisted) refresh();
    });
  }

  function toggle() {
    const theme = root.dataset.theme === "dark" ? "light" : "dark";
    root.dataset.theme = theme;
    const saved = read();
    try {
      localStorage.setItem(key, JSON.stringify({
        ...saved, settings: { ...saved.settings, theme },
      }));
    } catch {
      // Keep the page usable when browser storage is unavailable.
    }
    return theme;
  }

  sync();
  return { key, watch, toggle };
})();

// Applied before first paint so a saved dark theme does not flash light. External file: the CSP forbids inline scripts.
try {
  if (localStorage.getItem("fs-theme") === "dark") document.documentElement.dataset.theme = "dark";
} catch (e) {}

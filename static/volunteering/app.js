(() => {
  const menuButton = document.getElementById("menu-toggle");
  const sidebar = document.getElementById("sidebar");
  if (menuButton && sidebar) {
    menuButton.addEventListener("click", () => sidebar.classList.toggle("open"));
    document.addEventListener("click", (event) => {
      if (window.innerWidth <= 760 && sidebar.classList.contains("open")
          && !sidebar.contains(event.target) && !menuButton.contains(event.target)) {
        sidebar.classList.remove("open");
      }
    });
  }

  document.querySelectorAll("[data-confirm]").forEach((button) => {
    button.addEventListener("click", (event) => {
      if (!window.confirm(button.dataset.confirm)) event.preventDefault();
    });
  });

  const stats = document.getElementById("dashboard-stats");
  if (!stats) return;
  const status = document.getElementById("connection-status");
  const dot = document.getElementById("connection-dot");
  const updated = document.getElementById("last-updated");
  let lastSuccess = 0;
  const setStatus = (online) => {
    dot.classList.toggle("offline", !online);
    status.textContent = online ? "Live updates connected" : "Connection stale — retrying…";
  };
  const refresh = async () => {
    try {
      const response = await fetch(stats.dataset.endpoint, {
        headers: { "X-Requested-With": "XMLHttpRequest" },
        credentials: "same-origin",
        cache: "no-store",
      });
      if (!response.ok) throw new Error(`Dashboard refresh failed (${response.status}).`);
      const data = await response.json();
      document.getElementById("stat-upcoming").textContent = data.upcoming_shifts;
      document.getElementById("stat-open").textContent = data.open_positions;
      document.getElementById("stat-active").textContent = data.active_assignments;
      const pending = document.getElementById("stat-pending");
      if (pending && data.pending_approvals !== null) pending.textContent = data.pending_approvals;
      updated.textContent = new Date(data.updated_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" });
      lastSuccess = Date.now();
      setStatus(true);
    } catch (error) {
      if (!lastSuccess || Date.now() - lastSuccess > 24000) setStatus(false);
    }
  };
  refresh();
  window.setInterval(() => {
    if (Date.now() - lastSuccess > 24000) setStatus(false);
    refresh();
  }, 8000);
})();

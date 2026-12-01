(() => {
  const sessionKey = "cuidaAdminSession";
  const apiBaseUrl =
    window.location.hostname === "gustax1708-bot.github.io"
      ? "https://cura-plus-api.onrender.com"
      : window.location.origin;
  const loginPanel = document.querySelector("#loginPanel");
  const logsPanel = document.querySelector("#logsPanel");
  const loginForm = document.querySelector("#loginForm");
  const loginMessage = document.querySelector("#loginMessage");
  const logsMessage = document.querySelector("#logsMessage");
  const logRows = document.querySelector("#logRows");
  const loginButton = loginForm.querySelector('button[type="submit"]');

  const setLoggedOut = (message = "") => {
    sessionStorage.removeItem(sessionKey);
    loginPanel.hidden = false;
    logsPanel.hidden = true;
    loginMessage.textContent = message;
  };

  const appendCell = (row, value) => {
    const cell = document.createElement("td");
    cell.textContent = value == null ? "" : String(value);
    row.append(cell);
  };

  const formatDate = (value) => {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString("pt-BR");
  };

  const renderLogs = (logs) => {
    logRows.replaceChildren();
    logs.forEach((entry) => {
      const row = document.createElement("tr");
      appendCell(row, formatDate(entry.created_at));
      appendCell(row, entry.event_type);
      appendCell(row, entry.username);
      appendCell(row, entry.path);
      appendCell(row, entry.remote_address);
      appendCell(row, entry.status_code);
      appendCell(row, entry.details);
      logRows.append(row);
    });
  };

  const loadLogs = async () => {
    const token = sessionStorage.getItem(sessionKey);
    if (!token) {
      setLoggedOut();
      return;
    }

    logsMessage.textContent = "Carregando logs...";
    try {
      const response = await fetch(`${apiBaseUrl}/api/v1/admin/logs`, {
        cache: "no-store",
        headers: { "X-Admin-Session": token },
      });
      if (response.status === 401) {
        setLoggedOut("Sessão expirada. Entre novamente.");
        return;
      }
      if (!response.ok) throw new Error("Não foi possível carregar os logs.");
      const result = await response.json();
      const logs = Array.isArray(result.logs) ? result.logs : [];
      renderLogs(logs);
      loginPanel.hidden = true;
      logsPanel.hidden = false;
      logsMessage.textContent = `${logs.length} registros recentes`;
    } catch (error) {
      console.error("Não foi possível carregar os registros administrativos.", error);
      logsMessage.textContent =
        "Não foi possível carregar os registros. Tente novamente.";
    }
  };

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    loginButton.disabled = true;
    loginMessage.textContent = "Validando credenciais...";
    const formData = new FormData(loginForm);
    try {
      const response = await fetch(`${apiBaseUrl}/api/v1/admin/login`, {
        method: "POST",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: String(formData.get("username")),
          password: String(formData.get("password")),
        }),
      });
      const result = await response.json();
      if (!response.ok) {
        loginMessage.textContent =
          response.status === 401
            ? "Usuário ou senha inválidos."
            : response.status === 429
              ? "Muitas tentativas. Tente novamente mais tarde."
              : "Não foi possível entrar. Tente novamente.";
        return;
      }
      if (typeof result.session_token !== "string" || !result.session_token) {
        throw new Error("A API não retornou uma sessão válida.");
      }
      sessionStorage.setItem(sessionKey, result.session_token);
      loginForm.reset();
      await loadLogs();
    } catch (error) {
      console.error("Não foi possível iniciar a sessão administrativa.", error);
      loginMessage.textContent =
        "Não foi possível entrar. Verifique a conexão e tente novamente.";
    } finally {
      loginButton.disabled = false;
    }
  });

  document.querySelector("#refreshLogs").addEventListener("click", loadLogs);
  document.querySelector("#logout").addEventListener("click", () => {
    setLoggedOut("Sessão encerrada.");
  });

  loadLogs();
})();

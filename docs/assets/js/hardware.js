document.addEventListener("DOMContentLoaded", () => {
  const toast = document.querySelector("#toast");
  const diagnosticsButton = document.querySelector("#runDiagnosticsButton");

  const showToast = (message) => {
    if (!toast) return;
    const toastText = toast.querySelector("span");
    if (toastText) toastText.textContent = message;
    toast.classList.add("show");
    window.setTimeout(() => toast.classList.remove("show"), 3000);
  };

  if (diagnosticsButton) {
    diagnosticsButton.addEventListener("click", async () => {
      diagnosticsButton.disabled = true;
      try {
        const apiBase =
          document.documentElement.dataset.apiBase ||
          window.CUIDA_API_URL ||
          window.location.origin;
        const baseUrl = apiBase.replace(/\/$/, "");
        const healthResponse = await fetch(`${baseUrl}/api/v1/health`, {
          cache: "no-store",
        });
        if (!healthResponse.ok) throw new Error("API indisponível");
        const health = await healthResponse.json();
        if (health.status !== "ok" || health.database !== "ok") {
          throw new Error("API ou banco indisponível");
        }
        const headers = window.CUIDA_ADMIN_HEADERS();
        if (!headers) {
          showToast("Informe a chave de administrador para consultar a telemetria.");
          return;
        }
        const response = await fetch(
          `${baseUrl}/api/v1/latest`,
          { cache: "no-store", headers },
        );
        if (response.status === 401) {
          window.CUIDA_ADMIN_TOKEN_REJECTED();
          showToast("Chave de administrador inválida. Recarregue para tentar novamente.");
          return;
        }
        if (!response.ok) throw new Error("API indisponível");
        const { reading } = await response.json();
        if (!reading) {
          showToast(
            "API online; aguardando a primeira leitura do dispositivo.",
          );
        } else if (!reading.sensor_contact) {
          showToast("API online; MAX30102 sem contato com o sensor.");
        } else {
          const receivedAt = Date.parse(reading.received_at);
          if (!Number.isFinite(receivedAt) || Date.now() - receivedAt > 6 * 60 * 1000) {
            showToast(
              "API online; última leitura do dispositivo está há mais de 6 minutos.",
            );
          } else {
            showToast(
              "API online; telemetria recente recebida do dispositivo.",
            );
          }
        }
      } catch {
        showToast(
          "Não foi possível consultar a API. Verifique o serviço local.",
        );
      } finally {
        diagnosticsButton.disabled = false;
      }
    });
  }
});

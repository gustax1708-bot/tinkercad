// Registra o service worker e guarda o evento de instalação do navegador.
(function () {
  const hostname = window.location.hostname;
  const isCodespacesPreview =
    hostname === "github.dev" ||
    hostname.endsWith(".app.github.dev") ||
    hostname.endsWith(".githubpreview.dev");

  // currentScript só existe enquanto o script roda, por isso guardamos agora.
  const scriptSrc = document.currentScript && document.currentScript.src;

  // Remove instalações antigas do preview e não pede novo manifesto nem worker protegido.
  if (isCodespacesPreview) {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.getRegistrations().then((registrations) => {
        registrations.forEach((registration) => registration.unregister());
      });
    }
    document.querySelectorAll('link[rel="manifest"]').forEach((link) => link.remove());
    return;
  }

  const isIOS =
    /iPhone|iPad|iPod/i.test(window.navigator.userAgent) ||
    (window.navigator.platform === "MacIntel" && window.navigator.maxTouchPoints > 1);
  const isAndroid = /Android/i.test(window.navigator.userAgent);
  const isStandalone = () =>
    window.matchMedia("(display-mode: standalone)").matches ||
    window.navigator.standalone === true;
  let deferredInstallPrompt = null;
  let installCard = null;
  let privacyCloseBound = false;

  const positionInstallCard = () => {
    if (!installCard) return;
    const privacyNotice = document.querySelector(".privacy-notice");
    if (
      privacyNotice &&
      !privacyNotice.hidden &&
      window.getComputedStyle(privacyNotice).display !== "none"
    ) {
      const noticeTop = privacyNotice.getBoundingClientRect().top;
      const offset = Math.ceil(window.innerHeight - noticeTop + 12);
      installCard.style.bottom = `calc(${offset}px + env(safe-area-inset-bottom, 0px))`;
    } else {
      installCard.style.removeProperty("bottom");
    }
  };

  if (scriptSrc) {
    const manifestUrl = new URL("../../manifest.json", scriptSrc);
    if (!document.querySelector('link[rel="manifest"]')) {
      const manifest = document.createElement("link");
      manifest.rel = "manifest";
      manifest.href = manifestUrl.href;
      document.head.appendChild(manifest);
    }

    if (!document.querySelector("#pwaStylesheet")) {
      const stylesheet = document.createElement("link");
      stylesheet.id = "pwaStylesheet";
      stylesheet.rel = "stylesheet";
      stylesheet.href = new URL("../css/pwa.css", scriptSrc).href;
      document.head.appendChild(stylesheet);
    }
  }

  const showInstallCard = (mode) => {
    if (isStandalone()) {
      installCard?.remove();
      installCard = null;
      return;
    }

    const render = () => {
      if (!document.body) return;
      if (!installCard) {
        installCard = document.createElement("section");
        installCard.className = "pwa-install-card";
        installCard.setAttribute("aria-label", "Instalar CUIDA+");

        const content = document.createElement("div");
        const title = document.createElement("h2");
        title.textContent = "Instale o CUIDA+";
        const instructions = document.createElement("p");
        instructions.className = "pwa-install-instructions";

        const actions = document.createElement("div");
        actions.className = "pwa-install-actions";
        const installButton = document.createElement("button");
        installButton.className = "pwa-install-action";
        installButton.type = "button";
        installButton.textContent = "Instalar";
        installButton.addEventListener("click", async () => {
          if (!deferredInstallPrompt) {
            showInstallCard("manual");
            return;
          }

          const promptEvent = deferredInstallPrompt;
          deferredInstallPrompt = null;
          installButton.disabled = true;
          try {
            await promptEvent.prompt();
            const { outcome } = await promptEvent.userChoice;
            if (outcome === "accepted") {
              installCard?.remove();
              installCard = null;
              return;
            }
          } catch (error) {
            console.warn("PWA: não foi possível abrir o instalador", error);
          }
          showInstallCard("manual");
        });

        const closeButton = document.createElement("button");
        closeButton.className = "pwa-install-close";
        closeButton.type = "button";
        closeButton.textContent = "Agora não";
        closeButton.addEventListener("click", () => {
          installCard?.remove();
          installCard = null;
        });

        actions.append(installButton, closeButton);
        content.append(title, instructions, actions);
        installCard.append(content);
        document.body.append(installCard);
        positionInstallCard();
      }

      const instructions = installCard.querySelector(".pwa-install-instructions");
      const installButton = installCard.querySelector(".pwa-install-action");
      if (mode === "prompt") {
        instructions.textContent =
          "Adicione o painel à tela inicial para abrir como um aplicativo.";
        installButton.hidden = false;
        installButton.disabled = false;
      } else {
        instructions.textContent = isIOS
          ? "No Safari, toque em Compartilhar e escolha “Adicionar à Tela de Início”."
          : "Abra o menu do navegador e escolha “Instalar app” ou “Adicionar à tela inicial”.";
        installButton.hidden = true;
      }
      positionInstallCard();

      if (!privacyCloseBound) {
        const privacyNotice = document.querySelector(".privacy-notice");
        const privacyButton = privacyNotice?.querySelector("button");
        privacyButton?.addEventListener(
          "click",
          () => window.setTimeout(positionInstallCard, 0),
          { once: true }
        );
        privacyCloseBound = Boolean(privacyButton);
      }
    };

    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", render, { once: true });
    } else {
      render();
    }
  };

  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredInstallPrompt = e;
    showInstallCard("prompt");
    document.dispatchEvent(new CustomEvent("cuida:pode-instalar"));
  });
  window.addEventListener("appinstalled", () => {
    deferredInstallPrompt = null;
    installCard?.remove();
    installCard = null;
  });

  window.instalarCuida = async () => {
    if (!deferredInstallPrompt) return false;
    const promptEvent = deferredInstallPrompt;
    deferredInstallPrompt = null;
    await promptEvent.prompt();
    const { outcome } = await promptEvent.userChoice;
    if (outcome === "accepted") {
      installCard?.remove();
      installCard = null;
    }
    return outcome === "accepted";
  };

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      const swUrl = new URL("../../sw.js", scriptSrc || window.location.href);
      navigator.serviceWorker.register(swUrl.href).catch((erro) =>
        console.warn("PWA: falha ao registrar", erro)
      );
    });
  }

  if (isIOS || isAndroid) {
    window.addEventListener("load", () => {
      window.setTimeout(() => {
        if (!deferredInstallPrompt && !isStandalone()) showInstallCard("manual");
      }, 1200);
    });
  }

  window.addEventListener("resize", positionInstallCard);
})();
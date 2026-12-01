(() => {
  const storageKey = "cuidaAdminToken";
  let promptAttempted = false;

  window.CUIDA_ADMIN_HEADERS = () => {
    let token = sessionStorage.getItem(storageKey);
    if (!token && !promptAttempted) {
      promptAttempted = true;
      token = window.prompt("Informe a chave ADMIN_TOKEN para acessar o painel.");
      token = token ? token.trim() : "";
      if (token) sessionStorage.setItem(storageKey, token);
    }
    return token ? { "X-Admin-Token": token } : null;
  };

  window.CUIDA_ADMIN_TOKEN_REJECTED = () => {
    sessionStorage.removeItem(storageKey);
    promptAttempted = true;
  };
})();

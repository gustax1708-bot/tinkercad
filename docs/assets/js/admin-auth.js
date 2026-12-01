(() => {
  const storageKey = "cuidaAdminSession";

  window.CUIDA_ADMIN_SESSION_HEADERS = () => {
    const token = sessionStorage.getItem(storageKey);
    return token ? { "X-Admin-Session": token } : null;
  };

  window.CUIDA_ADMIN_SESSION_REJECTED = () => {
    sessionStorage.removeItem(storageKey);
  };
})();

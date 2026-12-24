// Register the service worker and offer installation when the browser allows.
(function () {
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
    });
  }

  let installPrompt = null;
  const button = document.querySelector("[data-install-app]");
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    installPrompt = event;
    if (button) button.hidden = false;
  });
  if (button) {
    button.addEventListener("click", async () => {
      if (!installPrompt) return;
      installPrompt.prompt();
      await installPrompt.userChoice.catch(() => {});
      installPrompt = null;
      button.hidden = true;
    });
  }
  window.addEventListener("appinstalled", () => {
    if (button) button.hidden = true;
  });
})();

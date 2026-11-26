if ('serviceWorker' in navigator && import.meta.env.PROD) {
  window.addEventListener('load', () => {
    let refreshing = false;
    const hadController = Boolean(navigator.serviceWorker.controller);

    const notifyUpdateReady = (reg: ServiceWorkerRegistration) => {
      window.dispatchEvent(
        new CustomEvent('dc:sw-update', {
          detail: {
            applyUpdate: () => {
              if (reg.waiting) {
                reg.waiting.postMessage({ type: 'SKIP_WAITING' });
              }
              if (!refreshing) {
                refreshing = true;
                window.location.reload();
              }
            },
          },
        }),
      );
    };

    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (!hadController) return;
      navigator.serviceWorker.getRegistration().then((reg) => {
        if (reg) notifyUpdateReady(reg);
      });
    });

    const swPath = window.location.pathname === '/app' || window.location.pathname.startsWith('/app/')
      ? '/app/sw.js'
      : '/sw.js';
    navigator.serviceWorker
      .register(swPath)
      .then((reg) => {
        if (reg.waiting && hadController) {
          notifyUpdateReady(reg);
        }
        reg.addEventListener('updatefound', () => {
          const newWorker = reg.installing;
          if (!newWorker) return;
          newWorker.addEventListener('statechange', () => {
            if (newWorker.state === 'installed' && navigator.serviceWorker.controller) {
              notifyUpdateReady(reg);
            }
          });
        });
      })
      .catch(() => {
        // Offline boot with pre-registered SW remains unaffected
      });
  });
}

export function registerServiceWorker(): void {
  if (!import.meta.env.PROD || !window.isSecureContext || !('serviceWorker' in navigator)) return

  try {
    void navigator.serviceWorker.register('/sw.js').catch(() => {
      // Registration is optional and must not prevent the application from starting.
    })
  } catch {
    // Some browsers can reject registration synchronously.
  }
}

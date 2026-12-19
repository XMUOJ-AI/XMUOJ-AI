// A fresh tab may have a valid session cookie but no local profile yet.
export function createSessionGuard (store) {
  let navigation = 0
  return async to => {
    const current = ++navigation
    if (!to.matched.some(route => route.meta.requiresAuth) || store.getters.isAuthenticated) return
    try {
      await store.dispatch('getProfile')
    } catch {
      // The profile client reports network failures. Do not open the protected page.
      return current === navigation ? { name: 'home' } : false
    }
    if (current !== navigation) return false
    if (store.getters.isAuthenticated) return
    // Carry only a matched route within this tab, discarded when the modal closes.
    const { name, params, query, hash } = to
    store.dispatch('changeModalStatus', { mode: 'login', visible: true, returnTo: { name, params, query, hash } })
    return { name: 'home' }
  }
}

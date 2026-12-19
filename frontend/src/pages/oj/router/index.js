import { createRouter, createWebHistory } from 'vue-router'
import routes from './routes'
import store from '@/store'
import { createSessionGuard } from './session'
import ui from '@/services/ui'

const router = createRouter({
  history: createWebHistory('/'),
  scrollBehavior: (to, from, savedPosition) => savedPosition || { left: 0, top: 0 },
  routes
})
router.beforeEach(() => { ui.$Loading.start() })
router.beforeEach(createSessionGuard(store))
router.afterEach(() => ui.$Loading.finish())
router.onError(() => ui.$Loading.error())
export default router

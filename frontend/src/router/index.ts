import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

declare module 'vue-router' {
  interface RouteMeta {
    guest?: boolean
    requiresAuth?: boolean
    requiresAdmin?: boolean
    requiredPermission?: string
    requiredGroup?: string
  }
}

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { guest: true },
    },
    {
      path: '/',
      name: 'chat',
      component: () => import('@/views/ChatView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/admin',
      component: () => import('@/views/AdminLayout.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
      children: [
        {
          path: '',
          name: 'admin-dashboard',
          component: () => import('@/views/AdminDashboard.vue'),
        },
        {
          path: 'documents',
          name: 'admin-documents',
          component: () => import('@/views/DocumentsView.vue'),
          meta: { requiredGroup: 'knowledge' },
        },
        {
          path: 'knowledge',
          redirect: '/admin/documents',
        },
        {
          path: 'users',
          name: 'admin-users',
          component: () => import('@/views/AdminUsers.vue'),
          meta: { requiredGroup: 'users' },
        },
        {
          path: 'agent',
          name: 'admin-agent',
          component: () => import('@/views/AdminAgentConfig.vue'),
          meta: { requiredPermission: 'agent.config' },
        },
        {
          path: 'mcp',
          name: 'admin-mcp',
          component: () => import('@/views/AdminMcpView.vue'),
          meta: { requiredPermission: 'mcp.manage' },
        },
        {
          path: 'audit',
          name: 'admin-audit',
          component: () => import('@/views/AdminAuditView.vue'),
          meta: { requiredPermission: 'audit.view' },
        },
      ],
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: '/',
    },
  ],
})

// Vue Router 5 return-value navigation guard (no deprecated next() calls)
router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.isLoggedIn && auth.token) {
    await auth.fetchMe()
  }

  if (to.meta.requiresAuth && !auth.isLoggedIn) {
    return '/login'
  }
  if (to.meta.guest && auth.isLoggedIn) {
    return auth.isAdmin ? '/admin' : '/'
  }
  if (to.meta.requiresAdmin && !auth.isAdmin) {
    return '/'
  }
  if (to.meta.requiredPermission && !auth.hasPermission(to.meta.requiredPermission)) {
    return '/admin'
  }
  if (to.meta.requiredGroup && !auth.hasGroupPermission(to.meta.requiredGroup)) {
    return '/admin'
  }
  return true
})

export default router

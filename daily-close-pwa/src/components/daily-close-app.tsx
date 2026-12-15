'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity, BarChart3, Bell, Boxes, CalendarDays, Check, ChevronDown, CircleDollarSign, ClipboardCheck, CreditCard,
  FileText, LayoutDashboard, LogOut, Menu, MoreHorizontal, Search, Settings, ShoppingCart, Users, Wallet,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import type { LucideIcon } from 'lucide-react'
import { AuthScreen } from '@/components/auth-screen'
import { EmptyState, LoadingState, StatusChip, useOnline } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { CreditView } from '@/components/views/credit-view'
import { DailyCloseView } from '@/components/views/daily-close-view'
import { ExpensesView } from '@/components/views/expenses-view'
import { InventoryView } from '@/components/views/inventory-view'
import { PaymentsView } from '@/components/views/payments-view'
import { PosView } from '@/components/views/pos-view'
import { ReportsView } from '@/components/views/reports-view'
import { SettingsView } from '@/components/views/settings-view'
import { TeamView } from '@/components/views/team-view'
import { TodayView } from '@/components/views/today-view'
import { apiRequest, asRecord, getApiStatus, readText, setAccessToken } from '@/lib/api'
import { getOutbox } from '@/lib/offline/database'
import { syncOutbox } from '@/lib/offline/sync'
import { LANGUAGE_KEY, t, type Language } from '@/lib/i18n'

const navigation: Array<{ id: string; key: 'today' | 'pos' | 'inventory' | 'credit' | 'payments' | 'dailyClose' | 'expenses' | 'reports' | 'team' | 'settings'; icon: LucideIcon; section: 'workspace' | 'management' }> = [
  { id: 'today', key: 'today', icon: LayoutDashboard, section: 'workspace' },
  { id: 'pos', key: 'pos', icon: ShoppingCart, section: 'workspace' },
  { id: 'inventory', key: 'inventory', icon: Boxes, section: 'workspace' },
  { id: 'credit', key: 'credit', icon: Wallet, section: 'workspace' },
  { id: 'payments', key: 'payments', icon: CreditCard, section: 'workspace' },
  { id: 'daily-close', key: 'dailyClose', icon: ClipboardCheck, section: 'management' },
  { id: 'expenses', key: 'expenses', icon: FileText, section: 'management' },
  { id: 'reports', key: 'reports', icon: BarChart3, section: 'management' },
  { id: 'team', key: 'team', icon: Users, section: 'management' },
  { id: 'settings', key: 'settings', icon: Settings, section: 'management' },
]

type AppUser = { id: string; name: string; shopName: string; role: string; identifier: string }
type ViewId = (typeof navigation)[number]['id']

function normalizeUser(value: unknown): AppUser {
  const top = asRecord(value)
  const data = asRecord(top.user ?? top.account ?? value)
  const shop = asRecord(top.shop ?? data.shop)
  return {
    id: readText(data, 'id', 'userId', 'sub') ?? 'current-user',
    name: readText(data, 'displayName', 'fullName', 'name', 'ownerName') ?? 'Shop user',
    shopName: readText(data, 'tenantName', 'shopName', 'businessName') ?? readText(shop, 'name', 'shopName') ?? 'My shop',
    role: (readText(data, 'role', 'userRole') ?? 'cashier').toLowerCase(),
    identifier: readText(data, 'identifier', 'email', 'phone') ?? '',
  }
}

function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join('') || 'DC'
}

function viewFromLocation(): ViewId {
  if (typeof window === 'undefined') return 'today'
  const requested = new URLSearchParams(window.location.search).get('view')
  return navigation.some((item) => item.id === requested) ? requested as ViewId : 'today'
}

export function DailyCloseApp() {
  const queryClient = useQueryClient()
  const online = useOnline()
  const [language, setLanguage] = useState<Language>('en')
  const [languageReady, setLanguageReady] = useState(false)
  const [cachedUser, setCachedUser] = useState<AppUser | null>(null)
  const [activeView, setActiveView] = useState<ViewId>('today')
  const [globalSearch, setGlobalSearch] = useState('')
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const authQuery = useQuery({ queryKey: ['auth-me'], queryFn: () => apiRequest('/api/v1/auth/me'), retry: false, staleTime: 0 })
  const outboxQuery = useQuery({ queryKey: ['offline-outbox'], queryFn: getOutbox, refetchInterval: 8_000 })
  const syncMutation = useMutation({
    mutationFn: syncOutbox,
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['offline-outbox'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard-today'] }),
        queryClient.invalidateQueries({ queryKey: ['pos-catalog'] }),
        queryClient.invalidateQueries({ queryKey: ['retailers'] }),
        queryClient.invalidateQueries({ queryKey: ['inventory-products'] }),
        queryClient.invalidateQueries({ queryKey: ['inventory-sku-analytics'] }),
        queryClient.invalidateQueries({ queryKey: ['payment-verification-queue'] }),
        queryClient.invalidateQueries({ queryKey: ['payment-leakage-audit'] }),
      ])
    },
    onError: async () => { await queryClient.invalidateQueries({ queryKey: ['offline-outbox'] }) },
  })

  useEffect(() => {
    const savedLanguage = window.localStorage.getItem(LANGUAGE_KEY)
    if (savedLanguage === 'en' || savedLanguage === 'am') {
      setLanguage(savedLanguage)
      document.documentElement.lang = savedLanguage
    }
    const profile = window.localStorage.getItem('dailyclose-profile') ?? window.sessionStorage.getItem('dailyclose-profile')
    if (profile) {
      try { setCachedUser(JSON.parse(profile) as AppUser) } catch {
        window.localStorage.removeItem('dailyclose-profile')
        window.sessionStorage.removeItem('dailyclose-profile')
      }
    }
    setActiveView(viewFromLocation())
    setLanguageReady(true)
    const onPopState = () => setActiveView(viewFromLocation())
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])

  const authenticatedUser = useMemo(() => authQuery.data ? normalizeUser(authQuery.data) : null, [authQuery.data])
  useEffect(() => {
    if (authenticatedUser) {
      const serialized = JSON.stringify(authenticatedUser)
      window.localStorage.setItem('dailyclose-profile', serialized)
      window.sessionStorage.setItem('dailyclose-profile', serialized)
      setCachedUser(authenticatedUser)
    }
  }, [authenticatedUser])
  useEffect(() => {
    if (getApiStatus(authQuery.error) === 401 || getApiStatus(authQuery.error) === 403) {
      setAccessToken(null)
      window.localStorage.removeItem('dailyclose-profile')
      window.sessionStorage.removeItem('dailyclose-profile')
      setCachedUser(null)
    }
  }, [authQuery.error])

  const offlineSession = !online && getApiStatus(authQuery.error) === 0 && cachedUser !== null
  const user = authenticatedUser ?? (offlineSession ? cachedUser : null)
  const pendingOperations = (outboxQuery.data ?? []).filter((operation) => operation.status !== 'synced')
  const syncFailed = pendingOperations.some((operation) => operation.status === 'error')

  useEffect(() => {
    if (online && pendingOperations.length > 0 && !syncMutation.isPending && !syncMutation.isError) syncMutation.mutate()
  }, [online, pendingOperations.length])

  const changeLanguage = useCallback((next: Language) => {
    setLanguage(next)
    document.documentElement.lang = next
    window.localStorage.setItem(LANGUAGE_KEY, next)
  }, [])
  const navigate = useCallback((id: string) => {
    const next = navigation.some((item) => item.id === id) ? id as ViewId : 'today'
    setActiveView(next)
    setMobileMenuOpen(false)
    const basePath = (import.meta.env.BASE_URL || '/').replace(/\/+$/, '') || '/'
    const targetUrl = next === 'today' ? (basePath === '/' ? '/' : `${basePath}/`) : `${basePath === '/' ? '' : basePath}/?view=${encodeURIComponent(next)}`
    window.history.pushState(null, '', targetUrl)
  }, [])
  const onAuthSuccess = useCallback(() => {
    void authQuery.refetch()
  }, [authQuery])
  const onLogout = useCallback(async () => {
    try { await apiRequest('/api/v1/auth/logout', { method: 'POST' }) } catch { /* Local credentials are still cleared if the network is unavailable. */ }
    setAccessToken(null)
    window.localStorage.removeItem('dailyclose-profile')
    window.sessionStorage.removeItem('dailyclose-profile')
    setCachedUser(null)
    await queryClient.removeQueries({ queryKey: ['auth-me'] })
  }, [queryClient])

  if (!languageReady || authQuery.isPending) return <main className="boot-screen"><span className="boot-brand"><CircleDollarSign /> DAILY CLOSE</span><LoadingState label="Connecting to your shop…" /></main>
  if (!user) {
    return <AuthScreen language={language} onLanguageChange={changeLanguage} onSuccess={onAuthSuccess} errorText={authQuery.isError && getApiStatus(authQuery.error) !== 401 ? `Shop service: ${authQuery.error.message}` : undefined} />
  }

  const isOwner = user.role === 'owner' || user.role === 'shop_owner'
  const isManager = user.role === 'manager'
  const isCashier = user.role === 'cashier'
  const canSeeCosts = isOwner || isManager || user.role === 'storekeeper' || user.role === 'warehouse_manager' || user.role === 'accountant'
  const canModifyStock = isOwner || isManager || user.role === 'storekeeper' || user.role === 'warehouse_manager'
  const visibleNavigation = navigation.filter((item) => {
    if (item.id === 'team') return isOwner
    if (item.id === 'inventory') return canSeeCosts
    return true
  })
  const visibleView = visibleNavigation.some((item) => item.id === activeView) ? activeView : 'today'
  const mobileItems = visibleNavigation.filter((item) => ['today', 'pos', 'credit', 'reports'].includes(item.id)).slice(0, 4)
  const mobileMore = visibleNavigation.filter((item) => !mobileItems.some((mobileItem) => mobileItem.id === item.id))
  const activeItem = navigation.find((item) => item.id === visibleView) ?? navigation[0]
  const outboxError = pendingOperations.find((operation) => operation.status === 'error')?.error

  function renderView() {
    if (visibleView === 'today') return <TodayView language={language} onNavigate={navigate} globalSearch={globalSearch} canVoid={isOwner || isManager} canManageInventory={canModifyStock} />
    if (visibleView === 'pos') return <PosView language={language} globalSearch={globalSearch} shopName={user?.shopName ?? ''} canManageInventory={canModifyStock} onNavigate={navigate} />
    if (visibleView === 'inventory') return <InventoryView language={language} canSeeCost={canSeeCosts} />
    if (visibleView === 'credit') return <CreditView language={language} shopName={user?.shopName ?? ''} canManageCredit={isOwner || isManager} canSeeSuppliers={canModifyStock} />
    if (visibleView === 'payments') return <PaymentsView language={language} canAudit={isOwner || isManager} />
    if (visibleView === 'daily-close') return <DailyCloseView language={language} />
    if (visibleView === 'expenses') return <ExpensesView language={language} isCashier={isCashier} />
    if (visibleView === 'reports') return <ReportsView language={language} canSeeCost={canSeeCosts} canAudit={isOwner || isManager} shopName={user?.shopName ?? 'Daily Close'} />
    if (visibleView === 'team') return <TeamView language={language} isOwner={isOwner} />
    if (visibleView === 'settings') return <SettingsView language={language} onLanguageChange={changeLanguage} onSync={() => syncMutation.mutate()} isSyncing={syncMutation.isPending} isOnline={online} />
    return <EmptyState title={t('noData', language)} />
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <button className="app-brand" onClick={() => navigate('today')} aria-label="Daily Close home"><span className="brand-symbol"><CircleDollarSign /></span><span>daily<span className="brand-light">close</span><small>BRANA TECHNOLOGY</small></span></button>
        <div className="shop-switcher"><span className="shop-avatar">{initials(user.shopName)}</span><span><strong>{user.shopName}</strong><small>Business workspace</small></span><ChevronDown aria-hidden="true" /></div>
        <nav className="sidebar-navigation" aria-label="Main navigation">
          <p className="nav-section-label">WORKSPACE</p>
          {visibleNavigation.filter((item) => item.section === 'workspace').map((item) => <NavButton key={item.id} item={item} label={t(item.key, language)} active={visibleView === item.id} onClick={() => navigate(item.id)} />)}
          <p className="nav-section-label nav-section-spaced">MANAGE</p>
          {visibleNavigation.filter((item) => item.section === 'management').map((item) => <NavButton key={item.id} item={item} label={t(item.key, language)} active={visibleView === item.id} onClick={() => navigate(item.id)} />)}
        </nav>
        <div className="sidebar-footer"><div className="help-note"><span className="help-note-mark"><Activity /></span><span><strong>Keep the day in view</strong><small>Your server remains the source of truth.</small></span></div><button className="profile-button" onClick={() => navigate('settings')}><span className="profile-avatar">{initials(user.name)}</span><span><strong>{user.name}</strong><small>{user.role.replaceAll('_', ' ')}</small></span><MoreHorizontal /></button></div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-left"><span className="breadcrumb-parent">Workspace</span><span className="breadcrumb-separator">/</span><strong>{t(activeItem.key, language)}</strong></div>
          <div className="topbar-center"><label className="global-search"><Search aria-hidden="true" /><input value={globalSearch} onChange={(event) => { setGlobalSearch(event.target.value); if (event.target.value) navigate('pos') }} placeholder={t('search', language)} aria-label={t('search', language)} /><kbd>⌘ K</kbd></label></div>
          <div className="topbar-actions">
            <div className="sync-indicator" title={outboxError ?? undefined}>
              <span className={`sync-dot${online ? ' dot-online' : ' dot-offline'}`} />
              <span>{!online ? t('offlineMode', language) : syncMutation.isPending ? `${t('syncing', language)} ${pendingOperations.length}` : syncFailed ? t('syncError', language) : pendingOperations.length ? `${pendingOperations.length} ${t('pendingSync', language)}` : t('onlineSynced', language)}</span>
              {(pendingOperations.length > 0 || syncFailed) && <button className="sync-retry" onClick={() => syncMutation.mutate()} disabled={!online || syncMutation.isPending} aria-label={t('retrySync', language)}><RefreshIcon /></button>}
            </div>
            <div className="topbar-divider" />
            <button className="language-toggle" aria-label={t('language', language)} onClick={() => changeLanguage(language === 'en' ? 'am' : 'en')}>{language === 'en' ? 'EN' : 'አማ'}</button>
            <button className="icon-button notification-button" aria-label="Payment notifications" onClick={() => navigate('payments')}><Bell /><span /></button>
            <span className="topbar-divider" />
            <button className="topbar-user" onClick={() => navigate('settings')}><span className="profile-avatar">{initials(user.name)}</span><ChevronDown /></button>
            <Button className="logout-button" variant="ghost" size="icon" onClick={() => void onLogout()} aria-label={t('logout', language)}><LogOut /></Button>
          </div>
        </header>

        <main className="content-area">
          <div className="content-meta"><span><CalendarDays />{formatDate(language)}</span><span className="meta-separator" /><span>{user?.shopName ?? ''}</span>{offlineSession && <StatusChip tone="warning">Offline session · limited to saved catalog</StatusChip>}</div>
          {renderView()}
          <footer className="app-footer"><span>DAILY CLOSE</span><span>Secure shop operations · Server-verified ledger</span></footer>
        </main>
      </div>

      <nav className="mobile-nav" aria-label="Mobile navigation">
        {mobileItems.map((item) => <NavButton key={item.id} item={item} label={t(item.key, language)} active={visibleView === item.id} onClick={() => navigate(item.id)} mobile />)}
        <button className={`mobile-nav-item${mobileMenuOpen ? ' mobile-nav-active' : ''}`} onClick={() => setMobileMenuOpen((value) => !value)} aria-expanded={mobileMenuOpen} aria-label="More navigation"><MoreHorizontal /><span>More</span></button>
      </nav>
      {mobileMenuOpen && <div className="mobile-more-menu">{mobileMore.map((item) => <NavButton key={item.id} item={item} label={t(item.key, language)} active={visibleView === item.id} onClick={() => navigate(item.id)} />)}</div>}
    </div>
  )
}

function NavButton({ item, label, active, onClick, mobile = false }: { item: (typeof navigation)[number]; label: string; active: boolean; onClick: () => void; mobile?: boolean }) {
  const Icon = item.icon
  return <button className={`nav-item${active ? ' nav-active' : ''}${mobile ? ' mobile-nav-item' : ''}`} onClick={onClick} aria-current={active ? 'page' : undefined}><Icon aria-hidden="true" /><span>{label}</span>{active && !mobile && <span className="nav-active-mark" />}</button>
}

function formatDate(language: Language) {
  const date = new Date()
  const gregorian = new Intl.DateTimeFormat(language === 'am' ? 'am-ET' : 'en-ET', { dateStyle: 'full' }).format(date)
  try {
    const ethiopian = new Intl.DateTimeFormat(language === 'am' ? 'am-ET-u-ca-ethiopic' : 'en-ET-u-ca-ethiopic', { dateStyle: 'medium' }).format(date)
    return `${gregorian} · ${ethiopian}`
  } catch { return gregorian }
}

function RefreshIcon() {
  return <span aria-hidden="true">↻</span>
}

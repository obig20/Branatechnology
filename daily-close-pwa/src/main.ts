import './styles.css';
import { esc, icon, message, money } from './ui';
import { api, ApiError, type AuthUser, type Balance, type Dashboard, type Language, type ReviewItem, type Shop, type InventoryKPIs, type ProductItem, type ReplenishmentItem, type RepaymentInput, type CreditInsights, type POSCheckoutInput, type POSProductLookup, type DailyClosePreview, type DailyCloseResult, type DailyCloseSubmitInput, type DailyBriefing, type DigitalLeakageAudit, type DigitalVerifyInput, type DigitalVerifyResponse, type UnverifiedPaymentQueueItem, type SupplierItem, type ReceiveBatchInput, type MarginHealthReport, type MarginCompressionAlert, type BatchHealthAlert, type ExpenseCategory, type ExpenseInput } from './api';
import './register-sw';
import { formatBilingualDate, formatEthiopian } from './calendar';
import {
  addOutboxItem,
  getPendingOutboxItems,
  updateOutboxStatus,
  removeOutboxItem,
  getOutboxCount,
  findProductByCode,
  searchProducts,
  saveProducts,
  saveCustomers,
  deductLocalStock,
  receiveLocalStock,
  getAllCustomers,
  updateLocalCustomerBalance,
  saveSuppliers,
  getAllSuppliers,
  migrateLegacyLocalStorage,
  getLastSyncCursor,
  setLastSyncCursor,
  saveRecentReceipt,
  getRecentReceipts,
  getRecentReceiptById,
  type OfflineProduct,
  checkAndLockPersistentStorage,
  saveDraftState,
  getDraftState,
  clearDraftState,
  exportOutboxQueue,
  importOutboxQueue,
  type StorageHealth,
  type POSDraftState,
} from './db';
import { openCameraBarcodeScanner } from './scanner';
import {
  buildPosReceiptOffline,
  buildRepaymentReceiptOffline,
  posReceiptFromApi,
  repaymentReceiptFromApi,
  getReceiptText,
  etbToSantimExact,
  formatEtbSantim,
  type BilingualReceipt,
  type ReceiptLanguage,
} from './receipts';
import {
  shareReceiptWhatsApp,
  buildWhatsAppShareUrl,
  printReceiptThermal58mm,
  copyReceiptText,
} from './printer';

type Copy = Record<string, string>;
const copy: Record<Language, Copy> = {
  en: {
    today: 'Today', todaySub: 'Your credit ledger, at a glance.', addSale: 'Add sale', overdue: 'Overdue', review: 'Review',
    totalOwed: 'Total owed', overdueTotal: 'Overdue total', paidToday: 'Verified today', topOverdue: 'Top overdue shops', daysLate: 'days late',
    saleTitle: 'Record a credit sale', chooseShop: 'Choose a shop', shop: 'Shop', amount: 'Amount (ETB)', due: 'Due in', days: 'days', saveSale: 'Save sale', saved: 'Sale sent',
    saleNote: 'Your entry is sent to the backend. Payment matching and money calculations are not done here.', queue: 'Suggested payment matches',
    verified: 'Verified', unverified: 'Unverified', receipt: 'Receipt photo on file – not counted as paid', approve: 'Approve', reject: 'Reject',
    balance: 'Shop balance', confirm: 'Confirm balance', dispute: 'Dispute balance', public: 'Public balance link · no login', updated: 'Updated',
    retry: 'Try again', loading: 'Loading…', call: 'Call shop', telegram: 'Telegram', noShops: 'No overdue shops to show.', noMatches: 'No suggested matches right now.',
    overviewTip: 'Only payment status reported as verified by the backend appears as Verified.',
    overdueIntro: 'Oldest overdue first, then largest balance. Reach out in one tap.',
    reviewIntro: 'Review backend suggestions. A receipt photo is evidence on file, not a paid status.',
    confirmNote: 'Confirm only if this balance matches your records. Dispute it if something looks wrong.',
    actionSent: 'Request sent', disputeSent: 'Dispute sent', errorTitle: 'This view could not load', language: 'Switch language', brand: 'Daily Close',
    overdueKicker: 'FOLLOW-UP LIST', reviewKicker: 'PAYMENT REVIEW', saleKicker: 'QUICK ENTRY', balanceKicker: 'SHARED STATEMENT', backToday: 'Back to today',
    // Auth
    loginTitle: 'Sign in', identifier: 'Email / Phone / Username', password: 'Password', signIn: 'Sign in', signOut: 'Sign out',
    loginError: 'Invalid credentials. Please try again.',
    inventory: 'Inventory', inventorySub: 'Business control & profit intelligence.',
    inventoryKicker: 'STOCK & PROFIT', stockValuation: 'Stock Value (Cost)', grossProfit: 'Gross Profit',
    grossMargin: 'Gross Margin', reorderTitle: 'Smart Reorder Suggestions', noReorders: 'All stock levels are healthy.',
    productListTitle: 'Product Catalog & Margins', unitsOnHand: 'on hand', sellPrice: 'Sell', costPrice: 'Cost',
    urgencyBadge: 'Urgent', receiveStockBtn: 'Receive Goods', potentialMargin: 'Retail Value',
    // Repayment Drawer
    collectPayment: 'Collect', repayTitle: 'Customer Repayment', repaySub: 'Record in-person settlement (Cash / Telebirr / CBE).',
    payMethod: 'Payment Method', cash: 'Cash', telebirr: 'Telebirr', cbe: 'CBE', reference: 'Reference # (optional)',
    notes: 'Notes / Voucher', confirmRepayment: 'Confirm Repayment', repaymentSuccess: 'Repayment recorded successfully!',
    offlineQueued: 'Saved offline. Will sync when back online.',
    // POS & Barcode Checkout
    pos: 'POS', posSub: 'Fast barcode scanner & split-tender counter.',
    scanOrSearch: 'Scan barcode or SKU...',
    cartEmpty: 'Your POS cart is empty. Scan a barcode to start.',
    splitTitle: 'Split Payment Tender', splitSub: 'Combine Cash, Mobile Money, and Customer Credit.',
    tenderBalanced: 'Exact Payment (Balanced)', tenderRemaining: 'Remaining to allocate',
    completePOSSale: 'Complete POS Sale', posSuccess: 'POS Checkout Completed!',
    checkout: 'Checkout', clearCart: 'Clear',
    // Daily Close & Business Briefing (Honest Terminology)
    dailyClose: 'Daily Close', dailyCloseSub: 'Reconcile cash drawer, digital payments & business briefing.',
    closeKicker: 'END-OF-DAY CLOSEOUT', expectedCash: 'Expected Cash', countedCash: 'Counted Physical Cash',
    digitalTransfers: 'Digital Transfers', netCreditDelta: 'Net Credit Delta', cashVariance: 'Cash Variance',
    balancedBadge: 'Balanced / ትክክል', shortBadge: 'Short / ጉድለት', overBadge: 'Over / ትርፍ',
    varianceReason: 'Variance Explanation Note', varianceNoteRequired: 'Explanation is required for non-zero variance (mandatory for > 50 ETB).',
    submitClose: 'Submit Daily Close', closedToday: 'Day Closed & Locked',
    aiBriefingTitle: 'Daily Business Briefing & Action Plan / የዕለት የንግድ ማጠቃለያ', whatHappenedTitle: '1. What Happened Today',
    whyItHappenedTitle: '2. Why It Happened', whatToDoTomorrowTitle: '3. What To Do Tomorrow',
    // Module 004: Payment Verification & Leakage
    verifyDigital: 'Verify Digital', verifyDigitalSub: 'Paste Telebirr / CBE SMS notification or type reference.',
    verifyDrawerTitle: 'Verify Digital Receipt', verifyDrawerSub: 'Paste SMS alert to promote tender to L2 verified evidence.',
    receiptTextLabel: 'Paste SMS Text or Reference Code', receiptTextPlaceholder: 'e.g. You have received ETB 450.00 from... or TB1234567890',
    verifyAction: 'Verify & Confirm Tender', verifySuccess: 'Payment verified and confirmed as L2 evidence!',
    unverifiedBadge: 'Unverified Digital', verifiedBadge: 'L2 Verified', unverifiedTransfers: 'Unverified Digital Transfers',
    digitalLeakageAudit: 'Digital Leakage Audit', leakageRate: 'Leakage Risk Rate',
    auditQueueEmpty: 'All digital transfers are verified. No leakage detected.', quickVerifyBtn: 'Verify SMS Slip',
    // Module 005: Offline Engine Hardening & Scanner
    scanCamera: 'Scan Camera', syncPillSynced: 'Synced', syncPillSyncing: 'Syncing…', syncPillQueued: 'queued',
    syncNow: 'Sync Now', offlineSaved: 'Saved offline. Queued for sync.',
    // Module 006: Stock Receiving, Suppliers & Gross Margin BI
    receiveStock: 'Receive Stock', receiveStockSub: 'Log supplier delivery, landed unit cost & batch expiry.',
    supplierLabel: 'Supplier', warehouseLabel: 'Warehouse', paidCash: 'Paid Cash',
    paidTransfer: 'Transfer (L2)', supplierCredit: 'Supplier Credit',
    transferRefRequired: 'L2 Bank / Telebirr reference is required for transfer payment.',
    receiveConfirm: 'Confirm Stock Receipt', receiveSuccess: 'Stock delivery received & unit cost updated!',
    marginHealthTitle: 'Margin & Batch Health Alerts', realCogsLabel: 'Real COGS', grossMarginPctLabel: 'Gross Margin',
    // Module 007: Bilingual Receipt Sharing & Print
    receiptTitle: 'Digital Receipt', shareWhatsApp: 'Share WhatsApp / በዋትስአፕ ላክ',
    printThermal: 'Print 58mm / አትም', copyReceipt: 'Copy Text', viewReceipt: 'Receipt / ደረሰኝ',
    recentReceiptsTitle: 'Recent Transactions', langBilingual: 'Bilingual / ሁለቱም',
    langAmharic: 'አማርኛ', langEnglish: 'English', receiptCopied: 'Receipt copied to clipboard!',
  },
  am: {
    today: 'ዛሬ', todaySub: 'የብድር መዝገብዎን በአንድ እይታ ይመልከቱ።', addSale: 'ሽያጭ ጨምር', overdue: 'ያለሙከሪ', review: 'ግምገማ',
    totalOwed: 'ጠቅላላ ዕዳ', overdueTotal: 'ያለሙ ዕዳ', paidToday: 'ዛሬ የተረጋገጠ', topOverdue: 'ቀደሚ የዘገዩ ሱቆች', daysLate: 'ቀን ዘግይቷ',
    saleTitle: 'የብድር ሽያጭ መዝግብ', chooseShop: 'ሱቅ ይምረጡ', shop: 'ሱቅ', amount: 'መጠን (ETB)', due: 'የሚከፈሉበት ቀን', days: 'ቀን', saveSale: 'ሽያጩን መዝግብ', saved: 'ሽያጭ ተመዝግቧ',
    saleNote: 'የጀመሩ መዘዝ ወደ ባክኤንድ ይሄዳሉ። የክፍያ ጣጣሚ ወይም የሒሳብ ስሌቶ እዚህ አይደረጋሉ።', queue: 'የተጠቆሙ የክፍያ ጣጣሚዎች',
    verified: 'ተረጋግቷ', unverified: 'አምተረጋገጠህ', receipt: 'የደረሰኝ ፎቶ ተቀምጧ – እንደተከፈለ አይቆጠርም', approve: 'አጽድቅ', reject: 'አትቀቡ',
    balance: 'የሱቅ ዕዳ', confirm: 'ዕዳውን አረጋግጥ', dispute: 'አከራከር', public: 'የህዝቡ የዕዳ አገናኝ · መግቢያ አይስፈልግም', updated: 'የተዘምነ',
    retry: 'እንደገና ሞክር', loading: 'በመጫን ላይ…', call: 'ሱቁን ደውለ', telegram: 'ቴሌግራም', noShops: 'ለማሳየት ያለሙከሪ የለም።', noMatches: 'አሁን የተጠቆሜ ጣጣሚ የለም።',
    overviewTip: 'ባክኤንዱ እንደተረጋገጠ ሲዘግብ ብቻ እንደ Verified ይታያሉ።',
    overdueIntro: 'በዘገዩበት ቀን ቅደሚ ይደረደራሉ፤ ቀዠሉ ሒሳብ ቀዠ። በአንድ ንካ ያሳጋጡ።',
    reviewIntro: 'የባክኤንዱ ጥቆሞዎን ይመልከቱ። የደረሰኝ ፎቶ ማስረጃ ነው፤ ክፍያ መርጋቱን አይረጋጥም።',
    confirmNote: 'ይህ ዕዳ ከመዝገብዎ ጋር ቢስማማ ብቻ ያረጋግጡ። ልዩነት ካለ ያከራክሩ።',
    actionSent: 'ጥያቄ ተመዝግቷ', disputeSent: 'ክርክር ተመዝግቷ', errorTitle: 'ይህ ገጽ መጫን አልቻለም', language: 'ቋንቋ ቀይር', brand: 'የዕለት መዝጊያ',
    overdueKicker: 'የክትትል ዝርዝር', reviewKicker: 'የክፍያ ግምገማ', saleKicker: 'ፍጣን መዝገብ', balanceKicker: 'የተጋራ መጠለፊ', backToday: 'ወደ ዛሬ ተመለስ',
    // Auth
    loginTitle: 'ይግቡ', identifier: 'ኢሜይል / ስልክ / ተጠቃሚ', password: 'የምስጢር ቁጥር', signIn: 'ይግቡ', signOut: 'ይውጡ',
    loginError: 'መረጃዎ ትክክለኛ አይደለም። እባክዎ እንደገና ይሞክሩ።',
    // Repayment Drawer
    collectPayment: 'ክፍያ ተቀበል', repayTitle: 'የደንበኛ ክፍያ መዝግብ', repaySub: 'በአካል የተሰበሰበ ክፍያ (ጥሬ ገንዘብ / ቴሌብር / ሲቢኢ)።',
    payMethod: 'የክፍያ ዘዴ', cash: 'ጥሬ ገንዘብ', telebirr: 'ቴሌብር', cbe: 'ሲቢኢ', reference: 'የደረሰኝ / ማመሳከሪያ ቁጥር',
    notes: 'ማስታወሻ', confirmRepayment: 'ክፍያውን አረጋግጥ', repaymentSuccess: 'ክፍያው በተሳካ ሁኔታ ተመዝግቧል!',
    offlineQueued: 'ከመስመር ውጭ ተቀምጧል። መስመር ሲገኝ በራሱ ይላካል።',
    // POS & Barcode Checkout
    pos: 'POS', posSub: 'ፈጣን የባርኮድ አንባቢ እና የተከፈለ ክፍያ መዝገብ።',
    scanOrSearch: 'ባርኮድ አንብብ ወይም እቃ ፈልግ...',
    cartEmpty: 'ጋሪው ባዶ ነው። ለመጀመር ባርኮድ ያንብቡ።',
    splitTitle: 'የተከፈለ ክፍያ', splitSub: 'ጥሬ ገንዘብ፣ ሞባይል ባንኪንግ እና የደንበኛ ብድር ያጣምሩ።',
    tenderBalanced: 'ትክክለኛ ክፍያ (የተስተካከለ)', tenderRemaining: 'የቀረ መጠን',
    completePOSSale: 'የሽያጭ ሂደቱን ጨርስ', posSuccess: 'ሽያጩ በተሳካ ሁኔታ ተጠናቋል!',
    checkout: 'ክፍያ', clearCart: 'አጽዳ',
    // Daily Close & Business Briefing (Honest Terminology)
    dailyClose: 'ዕለታዊ መዝጊያ', dailyCloseSub: 'የጥሬ ገንዘብ ሳጥን፣ የዲጂታል ክፍያዎች ማጠቃለያ እና የዕለቱ የንግድ ሪፖርት።',
    closeKicker: 'የቀኑ ማጠቃለያ', expectedCash: 'የሚጠበቅ ጥሬ ገንዘብ', countedCash: 'የተቆጠረ ጥሬ ገንዘብ (ብር)',
    digitalTransfers: 'ዲጂታል ክፍያዎች', netCreditDelta: 'የተጣራ የብድር ልዩነት', cashVariance: 'የሳጥን ልዩነት',
    balancedBadge: 'ትክክል', shortBadge: 'ጉድለት', overBadge: 'ትርፍ',
    varianceReason: 'የልዩነት ማብራሪያ ማስታወሻ', varianceNoteRequired: 'ልዩነት ካለ ማብራሪያ ማስገባት ግዴታ ነው (ከ 50 ብር በላይ)።',
    submitClose: 'የዕለት መዝጊያ ጨርስ', closedToday: 'ቀኑ ተዘግቷል እና ተቆልፏል',
    aiBriefingTitle: 'የዕለት የንግድ ማጠቃለያ እና የድርጊት መርሃ ግብር (Daily Business Briefing & Action Plan)', whatHappenedTitle: '1. ዛሬ ምን ተፈጠረ?',
    whyItHappenedTitle: '2. ለምን ተፈጠረ?', whatToDoTomorrowTitle: '3. ነገ ምን መደረግ አለበት?',
    // Module 004: Payment Verification & Leakage
    verifyDigital: 'ዲጂታል ክፍያ አረጋግጥ', verifyDigitalSub: 'የቴሌብር ወይም ሲቢኢ አጭር የጽሑፍ መልዕክት (SMS) ወይም ማመሳከሪያ ቁጥር ያስገቡ።',
    verifyDrawerTitle: 'የዲጂታል ደረሰኝ ማረጋገጫ', verifyDrawerSub: 'ያልተረጋገጡ የቴሌብር ወይም ሲቢኢ ክፍያዎችን ወደ L2 የተረጋገጠ ማስረጃ ለማሳደግ መልዕክቱን እዚህ ይለጥፉ።',
    receiptTextLabel: 'የደረሰኝ ጽሑፍ ወይም ማመሳከሪያ ቁጥር', receiptTextPlaceholder: 'ምሳሌ፦ ከ ... 450.00 ብር ደርሶዎታል። ወይም TB1234567890',
    verifyAction: 'ክፍያውን አረጋግጥ', verifySuccess: 'ክፍያው በተሳካ ሁኔታ ተረጋግጧል (L2 ማስረጃ)!',
    unverifiedBadge: 'ያልተረጋገጠ ዲጂታል', verifiedBadge: 'L2 የተረጋገጠ', unverifiedTransfers: 'ያልተረጋገጡ ዲጂታል ክፍያዎች',
    digitalLeakageAudit: 'የዲጂታል ክፍያ ኦዲት', leakageRate: 'የስጋት መጠን',
    auditQueueEmpty: 'ሁሉም የዲጂታል ክፍያዎች ተረጋግጠዋል። ምንም የጠፋ ገንዘብ የለም።', quickVerifyBtn: 'ደረሰኝ አረጋግጥ',
    // Module 005: Offline Engine Hardening & Scanner
    scanCamera: 'በካሜራ ይቃኙ', syncPillSynced: 'የተመሳሰለ', syncPillSyncing: 'በማመሳሰል ላይ…', syncPillQueued: 'ተራ ላይ',
    syncNow: 'አሁን አመሳስል', offlineSaved: 'ከመስመር ውጭ ተቀምጧል። መስመር ሲገኝ ይላካል።',
    // Module 006: Stock Receiving, Suppliers & Gross Margin BI
    receiveStock: 'ዕቃ መቀበያ', receiveStockSub: 'የአቅራቢ ዕቃ፣ የግዢ ዋጋ እና የባች ቀን መዝግብ።',
    supplierLabel: 'አቅራቢ', warehouseLabel: 'መጋዘን', paidCash: 'በጥሬ ገንዘብ',
    paidTransfer: 'በባንክ / ቴሌብር (L2)', supplierCredit: 'የአቅራቢ ብድር',
    transferRefRequired: 'ለባንክ ወይም ቴሌብር ክፍያ የማመሳከሪያ ቁጥር ያስገቡ።',
    receiveConfirm: 'የዕቃ መቀበያውን አረጋግጥ', receiveSuccess: 'ዕቃው ተረክቧል፣ የግዢ ዋጋውም ዘምኗል!',
    marginHealthTitle: 'የትርፍ ህዳግ እና የባች ማስጠንቀቂያዎች', realCogsLabel: 'የተሸጠ እቃ ወጪ', grossMarginPctLabel: 'ጠቅላላ ትርፍ %',
    // Module 007: Bilingual Receipt Sharing & Print
    receiptTitle: 'ደረሰኝ / Receipt', shareWhatsApp: 'Share WhatsApp / በዋትስአፕ ላክ',
    printThermal: 'Print 58mm / አትም', copyReceipt: 'ጽሑፍ ቅዳ', viewReceipt: 'Receipt / ደረሰኝ',
    recentReceiptsTitle: 'የቅርብ ግብይቶች', langBilingual: 'Bilingual / ሁለቱም',
    langAmharic: 'አማርኛ', langEnglish: 'English', receiptCopied: 'ደረሰኙ ተቀድቷል!',
  },
};

const app = document.querySelector<HTMLDivElement>('#app');
if (!app) throw new Error('Daily Close could not find its app root.');
function readLanguage(): Language {
  try { return localStorage.getItem('dailyclose-lang') === 'am' ? 'am' : 'en'; } catch { return 'en'; }
}
const normalizePath = (rawPath: string) => {
  if (rawPath === '/app' || rawPath === '/app/') return '/';
  return rawPath.startsWith('/app/') ? rawPath.slice(4) || '/' : rawPath || '/';
};
const currentRoute = () => (location.hash ? location.hash.slice(1) : normalizePath(location.pathname));
const state: { lang: Language; route: string; dashboard: Dashboard | null; shops: Shop[]; reviews: ReviewItem[]; balance: Balance | null; user: AuthUser | null } = {
  lang: readLanguage(), route: currentRoute(), dashboard: null, shops: [], reviews: [], balance: null, user: api.getStoredUser(),
};
const t = () => copy[state.lang];

let storageHealthState: StorageHealth | null = null;
let storageBannerDismissed = false;
let deferredInstallPrompt: { prompt: () => Promise<void>; userChoice?: Promise<{ outcome: string }> } | null = null;

window.addEventListener('beforeinstallprompt', (e) => {
  e.preventDefault();
  deferredInstallPrompt = e as unknown as { prompt: () => Promise<void>; userChoice?: Promise<{ outcome: string }> };
});

window.addEventListener('appinstalled', () => {
  deferredInstallPrompt = null;
  void runStoragePersistenceCheck().then(() => {
    const banner = document.querySelector('#storage-alert-banner');
    if (storageHealthState?.isPersisted && !storageHealthState.isCriticallyLow) banner?.remove();
  });
});

async function runStoragePersistenceCheck(): Promise<void> {
  try {
    storageHealthState = await checkAndLockPersistentStorage();
  } catch (err) {
    console.warn('Storage health check error:', err);
  }
}

function navItem(route: string, iconName: 'home' | 'plus' | 'clock' | 'check' | 'box' | 'cart' | 'lock', label: string) {
  const active = state.route.split('?')[0] === route;
  return `<button class="nav-item${active ? ' active' : ''}" type="button" data-route="${route}" aria-current="${active ? 'page' : 'false'}">${icon(iconName)}<span>${esc(label)}</span></button>`;
}
function shell(content: string, title: string, subtitle = '') {
  document.documentElement.lang = state.lang;
  document.documentElement.dir = 'ltr';
  const signOutLabel = state.lang === 'am' ? 'ውጣ' : 'Sign out';
  const isOwner = ['owner', 'admin'].includes((state.user?.role || '').toLowerCase());
  const teamBtn = api.isAuthenticated() && isOwner
    ? `<button class="lang-toggle" id="team-mgmt-btn" type="button" title="Team / ሰራተኞች" style="font-size:11px;">👥 ${state.lang === 'am' ? 'ሰራተኞች' : 'Team'}</button>`
    : '';
  const userChip = state.user
    ? `<span class="user-badge" title="${esc(state.user.displayName)} · ${esc(state.user.tenantName)}">${esc(state.user.displayName.split(' ')[0])}</span>`
    : '';
  const signOutBtn = api.isAuthenticated()
    ? `<button class="signout-pill" id="sign-out-btn" type="button" aria-label="${esc(t().signOut)}" title="${esc(t().signOut)}">${userChip}${icon('logout')}<span>${esc(signOutLabel)}</span></button>`
    : '';
  const invNavItem = api.isInventoryEnabled() ? navItem('/inventory', 'box', t().inventory) : '';
  const posNavItem = navItem('/pos', 'cart', t().pos);
  const closeNavItem = navItem('/daily-close', 'lock', t().dailyClose);

  const storageBannerHtml = (api.isAuthenticated() && storageHealthState && !storageBannerDismissed && (!storageHealthState.isPersisted || storageHealthState.isCriticallyLow))
    ? `
      <div class="storage-alert-banner ${storageHealthState.isCriticallyLow ? 'critical' : ''}" id="storage-alert-banner">
        <div>
          <strong>${storageHealthState.isCriticallyLow ? (state.lang === 'am' ? '⚠️ ዝቅተኛ ማከማቻ (ከ50MB በታች)' : '⚠️ Low Device Storage (<50MB Free)') : (state.lang === 'am' ? '📲 ዳታዎ በቋሚነት እንዲቀመጥ መተግበሪያውን ወደ ስልክዎ ገጽ ይጫኑ' : '📲 Install App to Home Screen to lock permanent offline storage')}</strong>
          <p>${storageHealthState.isCriticallyLow ? (state.lang === 'am' ? 'ስልኩ ቦታ ሲያጥር የቆዩ መረጃዎችን ሊያጠፋ ይችላል። አሁኑኑ ዳታዎን ያውርዱ።' : 'Device disk space is below 50 MB. Sync or export a backup of your offline queue now.') : (state.lang === 'am' ? 'የChrome ምናሌ (⋮) → Install App በመንካት ከመስመር ውጭ ሽያጭዎን በቋሚነት ይቆልፉ።' : 'Tap Chrome menu (⋮) → Install App so Android keeps offline sales stored permanently.')}</p>
        </div>
        <div style="display:flex;gap:6px;align-items:center;">
          <button type="button" class="storage-alert-btn" id="storage-backup-btn">${storageHealthState.isCriticallyLow ? (state.lang === 'am' ? 'ባክአፕ' : 'Backup') : (state.lang === 'am' ? 'ጫን / መመሪያ' : 'Install Tip')}</button>
          <button type="button" class="storage-alert-btn" id="storage-dismiss-btn">✕</button>
        </div>
      </div>
    `
    : '';

  app!.innerHTML = `<div class="app-shell">
    <header class="topbar">
      <a class="brand" href="#/" data-route="/" aria-label="${esc(t().brand)} – ${esc(t().backToday)}"><img src="/icons/icon.svg" alt="" width="32" height="32"><span>${esc(t().brand)}</span><span class="mode-pill"><i></i>${api.mode()}</span><button id="sync-pill-btn" class="sync-pill synced" type="button" title="${esc(t().syncNow)}"><i></i><span>${esc(t().syncPillSynced)}</span></button></a>
      <div class="topbar-actions">
        <div class="eth-calendar-badge" title="${esc(formatBilingualDate(new Date()))}"><span class="eth-cal-icon">📅</span><span class="eth-cal-date">${esc(formatEthiopian(new Date(), state.lang === 'am' ? 'am' : 'en'))}</span></div>
        ${teamBtn}
        <button class="lang-toggle" id="lang-toggle" type="button" aria-label="${esc(t().language)}">${state.lang === 'en' ? 'አማ' : 'EN'}</button>
        ${signOutBtn}
      </div>
      <div class="page-heading"><h1>${esc(title)}</h1>${subtitle ? `<p>${esc(subtitle)}</p>` : ''}</div>
    </header>
    ${storageBannerHtml}
    <main id="main-content">${content}</main>
    <nav class="bottom-nav" aria-label="${state.lang === 'am' ? 'ዋና ምናሌ' : 'Main navigation'}">${navItem('/', 'home', t().today)}${posNavItem}${invNavItem}${navItem('/overdue', 'clock', t().overdue)}${closeNavItem}</nav>
  </div>`;
  document.querySelector<HTMLButtonElement>('#sync-pill-btn')?.addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();
    void openSyncAndBackupDrawer();
  });
  document.querySelector<HTMLButtonElement>('#storage-backup-btn')?.addEventListener('click', async () => {
    if (!storageHealthState?.isCriticallyLow && deferredInstallPrompt) {
      try {
        await deferredInstallPrompt.prompt();
        await deferredInstallPrompt.userChoice?.catch(() => null);
        deferredInstallPrompt = null;
        return;
      } catch {
        // Fall through to drawer tip
      }
    }
    void openSyncAndBackupDrawer();
  });
  document.querySelector<HTMLButtonElement>('#storage-dismiss-btn')?.addEventListener('click', () => {
    storageBannerDismissed = true;
    document.querySelector('#storage-alert-banner')?.remove();
  });
  updateSyncPillUI();
  document.querySelector<HTMLButtonElement>('#lang-toggle')?.addEventListener('click', () => {
    state.lang = state.lang === 'en' ? 'am' : 'en';
    try { localStorage.setItem('dailyclose-lang', state.lang); } catch { /* keep the choice for this view */ }
    render();
  });
  document.querySelector<HTMLButtonElement>('#team-mgmt-btn')?.addEventListener('click', () => {
    void openTeamManagementDrawer();
  });
  document.querySelector<HTMLButtonElement>('#sign-out-btn')?.addEventListener('click', async () => {
    await api.logout();
    state.user = null;
    render();
  });
  document.querySelectorAll<HTMLElement>('[data-route]').forEach((element) => element.addEventListener('click', (event) => {
    event.preventDefault(); navigate(element.dataset.route || '/');
  }));
}
function navigate(route: string) { if (route !== state.route || location.hash !== `#${route}`) location.hash = route; }
function loading(title: string, subtitle = '') {
  shell(`<section class="loading-panel" role="status"><span class="spinner"></span><p>${esc(t().loading)}</p></section>`, title, subtitle);
}
function showError(messageText: string, retry: () => void, title = t().today) {
  shell(`<section class="empty-state error-state"><span class="state-icon">!</span><h2>${esc(t().errorTitle)}</h2><p>${esc(messageText)}</p><button class="button primary" id="retry" type="button">${esc(t().retry)}</button></section>`, title);
  document.querySelector<HTMLButtonElement>('#retry')?.addEventListener('click', retry);
}
function metric(label: string, value: number, tone: 'feature' | 'amber' | 'blue') {
  const symbol = tone === 'feature' ? icon('arrow') : tone === 'amber' ? icon('clock') : icon('shield');
  return `<article class="metric-card ${tone}"><div class="metric-label"><span>${esc(label)}</span><span class="metric-icon">${symbol}</span></div><strong>${esc(money(value))}</strong></article>`;
}
function shopRow(shop: Shop, index: number, hideCollect = false) {
  const repayHtml = !hideCollect && shop.owed > 0
    ? `<button class="repay-btn" type="button" data-repay-shop="${esc(shop.id)}" data-shop-name="${esc(shop.name)}" data-shop-owed="${shop.owed}" title="${esc(t().collectPayment)}"><span>💰</span><span>${esc(t().collectPayment)}</span></button>`
    : '';
  return `<article class="shop-row"><span class="rank">${String(index + 1).padStart(2, '0')}</span>
    <button class="shop-main" type="button" data-route="/shop/${encodeURIComponent(shop.id)}"><span class="shop-name">${esc(shop.name)}</span><span class="shop-meta">${esc(shop.overdueDays)} ${esc(t().daysLate)} <span aria-hidden="true">·</span> ${esc(shop.lastSale)}</span></button>
    <strong class="shop-balance">${esc(money(shop.owed))}</strong>
    ${repayHtml}
    <span class="row-arrow" aria-hidden="true">${icon('arrow')}</span></article>`;
}

// ---------------------------------------------------------------------------
// Login screen
// ---------------------------------------------------------------------------
function renderLogin(mode: 'signin' | 'register' = 'signin') {
  document.documentElement.lang = state.lang;
  document.documentElement.dir = 'ltr';
  const showLbl = state.lang === 'am' ? 'አሳይ' : 'Show';
  const hideLbl = state.lang === 'am' ? 'ደብቅ' : 'Hide';
  const signInTabLbl = state.lang === 'am' ? 'ይግቡ' : 'Sign in';
  const createShopTabLbl = state.lang === 'am' ? 'አዲስ ሱቅ ይመዝግቡ' : 'Create New Shop';

  app!.innerHTML = `<div class="app-shell login-shell">
    <header class="topbar">
      <span class="brand"><img src="/icons/icon.svg" alt="" width="32" height="32"><span>${esc(t().brand)}</span></span>
      <div class="topbar-actions">
        <button class="lang-toggle" id="lang-toggle" type="button" aria-label="${esc(t().language)}">${state.lang === 'en' ? 'አማ' : 'EN'}</button>
      </div>
    </header>
    <main id="main-content">
      <section class="form-card login-card">
        <div class="dual-tab-bar" role="tablist">
          <button class="dual-tab-btn${mode === 'signin' ? ' active' : ''}" id="auth-tab-signin" type="button">${signInTabLbl}</button>
          <button class="dual-tab-btn${mode === 'register' ? ' active' : ''}" id="auth-tab-register" type="button">${createShopTabLbl}</button>
        </div>
        ${
          mode === 'signin'
            ? `
          <h1>${esc(t().loginTitle)}</h1>
          <form id="login-form" novalidate>
            <label for="login-identifier">${esc(t().identifier)}</label>
            <input id="login-identifier" name="identifier" type="text" autocomplete="username" inputmode="email" required placeholder="${esc(t().identifier)}">
            <label for="login-password">${esc(t().password)}</label>
            <div class="password-field">
              <input id="login-password" name="password" type="password" autocomplete="current-password" required placeholder="••••••••">
              <button class="password-toggle" id="toggle-password-visibility" type="button" aria-label="${showLbl}">${showLbl}</button>
            </div>
            <p class="form-feedback" id="login-feedback" role="alert" aria-live="assertive"></p>
            <button class="button primary full" id="login-submit" type="submit">${esc(t().signIn)} ${icon('arrow')}</button>
          </form>
        `
            : `
          <h1>${createShopTabLbl}</h1>
          <form id="register-shop-form" novalidate>
            <label for="reg-shop-name">${state.lang === 'am' ? 'የሱቅ ስም' : 'Shop Name'}</label>
            <input id="reg-shop-name" name="shopName" type="text" required placeholder="e.g. Bole Fresh Mart">
            <label for="reg-owner-name">${state.lang === 'am' ? 'የባለቤት ሙሉ ስም' : 'Owner Full Name'}</label>
            <input id="reg-owner-name" name="ownerName" type="text" required placeholder="e.g. Abebe Kebede">
            <label for="reg-identifier">${esc(t().identifier)}</label>
            <input id="reg-identifier" name="identifier" type="text" required placeholder="0911... or owner@shop.et">
            <label for="login-password">${esc(t().password)} (${state.lang === 'am' ? 'ቢያንስ 10 ፊደላት፤ አቢይ/ንኡስ ፊደል እና ቁጥር' : 'min 10 chars, upper/lower/number'})</label>
            <div class="password-field">
              <input id="login-password" name="password" type="password" autocomplete="new-password" required placeholder="••••••••••">
              <button class="password-toggle" id="toggle-password-visibility" type="button" aria-label="${showLbl}">${showLbl}</button>
            </div>
            <label for="reg-telebirr">${state.lang === 'am' ? 'የቴሌብር ቁጥር (አማራጭ)' : 'Telebirr Account / Phone (optional)'}</label>
            <input id="reg-telebirr" name="telebirrAccount" type="text" placeholder="0911...">
            <label for="reg-cbe">${state.lang === 'am' ? 'የሲቢኢ ሂሳብ ቁጥር (አማራጭ)' : 'CBE Account # (optional)'}</label>
            <input id="reg-cbe" name="cbeAccount" type="text" placeholder="1000...">
            <label class="consent-checkbox" for="reg-consent" style="display:flex;align-items:flex-start;gap:10px;margin:12px 0;font-size:13px;line-height:1.4;cursor:pointer;">
              <input id="reg-consent" name="termsAccepted" type="checkbox" required style="width:auto;margin-top:3px;flex-shrink:0;">
              <span>${
                state.lang === 'am'
                  ? 'የብራና ቴክኖሎጂ (Brana Technology) የአገልግሎት ውሎችን እና የኢትዮጵያ የግል መረጃ ጥበቃ አዋጅ (Proclamation No. 1321/2024) መመሪያን አንብቤ ተስማምቻለሁ። / I agree to the Brana Technology Terms & Ethiopian Data Protection Notice (Proclamation No. 1321/2024).'
                  : 'I agree to the Brana Technology Terms & Ethiopian Data Protection Notice (Proclamation No. 1321/2024). / የብራና ቴክኖሎጂ (Brana Technology) የአገልግሎት ውሎችን እና የኢትዮጵያ የግል መረጃ ጥበቃ አዋጅ (Proclamation No. 1321/2024) መመሪያን ተስማምቻለሁ።'
              }</span>
            </label>
            <p class="form-feedback" id="login-feedback" role="alert" aria-live="assertive"></p>
            <button class="button primary full" id="register-submit" type="submit">${createShopTabLbl} ${icon('arrow')}</button>
            <p style="margin:12px 0 0;font-size:12px;color:#52645b;text-align:center;">${
              state.lang === 'am'
                ? 'ዴይሊ ክሎዝ በብራና ቴክኖሎጂ (Brana Technology) — አዲስ አበባ፣ ኢትዮጵያ'
                : 'Daily Close by Brana Technology — Addis Ababa, Ethiopia'
            }</p>
          </form>
        `
        }
      </section>
    </main>
  </div>`;

  document.querySelector<HTMLButtonElement>('#lang-toggle')?.addEventListener('click', () => {
    state.lang = state.lang === 'en' ? 'am' : 'en';
    try { localStorage.setItem('dailyclose-lang', state.lang); } catch { /* ok */ }
    renderLogin(mode);
  });
  document.querySelector<HTMLButtonElement>('#auth-tab-signin')?.addEventListener('click', () => renderLogin('signin'));
  document.querySelector<HTMLButtonElement>('#auth-tab-register')?.addEventListener('click', () => renderLogin('register'));

  const pwdInput = document.querySelector<HTMLInputElement>('#login-password');
  const pwdToggle = document.querySelector<HTMLButtonElement>('#toggle-password-visibility');
  pwdToggle?.addEventListener('click', () => {
    if (!pwdInput || !pwdToggle) return;
    const showing = pwdInput.type === 'text';
    pwdInput.type = showing ? 'password' : 'text';
    pwdToggle.textContent = showing ? showLbl : hideLbl;
    pwdToggle.setAttribute('aria-label', showing ? showLbl : hideLbl);
  });

  document.querySelector<HTMLFormElement>('#register-shop-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget as HTMLFormElement;
    const data = new FormData(form);
    const shopName = String(data.get('shopName') || '').trim();
    const ownerName = String(data.get('ownerName') || '').trim();
    const identifier = String(data.get('identifier') || '').trim();
    const password = String(data.get('password') || '');
    const telebirrAccount = String(data.get('telebirrAccount') || '').trim();
    const cbeAccount = String(data.get('cbeAccount') || '').trim();
    const consentEl = document.querySelector<HTMLInputElement>('#reg-consent');
    const feedback = document.querySelector<HTMLElement>('#login-feedback');
    const submit = document.querySelector<HTMLButtonElement>('#register-submit');
    if (!shopName || !ownerName || !identifier || !password) return;
    if (!consentEl?.checked) {
      if (feedback) {
        feedback.textContent =
          state.lang === 'am'
            ? 'ሱቅ ለመመዝገብ የብራና ቴክኖሎጂ (Brana Technology) የአገልግሎት ውሎችን እና የግል መረጃ ጥበቃ መመሪያን መቀበል አለብዎት።'
            : 'Please accept the Brana Technology Terms & Ethiopian Data Protection Notice (Proclamation No. 1321/2024) to register.';
      }
      return;
    }
    if (submit) submit.disabled = true;
    if (feedback) feedback.textContent = '';
    try {
      const result = await api.registerShop({
        shopName,
        ownerName,
        identifier,
        password,
        telebirrAccount: telebirrAccount || undefined,
        cbeAccount: cbeAccount || undefined,
        termsAccepted: true,
        termsAcceptedAt: new Date().toISOString(),
      });
      state.user = result.user;
      render();
    } catch (error) {
      if (feedback) feedback.textContent = error instanceof Error ? error.message : 'Registration failed.';
      if (submit) submit.disabled = false;
    }
  });

  document.querySelector<HTMLFormElement>('#login-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget as HTMLFormElement;
    const data = new FormData(form);
    const identifier = String(data.get('identifier') || '').trim();
    const password = String(data.get('password') || '');
    const feedback = document.querySelector<HTMLElement>('#login-feedback');
    const submit = document.querySelector<HTMLButtonElement>('#login-submit');
    if (!identifier || !password) return;
    if (submit) submit.disabled = true;
    if (feedback) feedback.textContent = '';
    try {
      const result = await api.login(identifier, password);
      state.user = result.user;
      void runStoragePersistenceCheck();
      render();
    } catch (error) {
      if (feedback) feedback.textContent = error instanceof Error ? error.message : t().loginError;
      if (submit) submit.disabled = false;
    }
  });
}

// ---------------------------------------------------------------------------
// Unified FIFO Outbox Sync Manager (Rule 10: Strict Chronological Replay)
// ---------------------------------------------------------------------------
let isSyncing = false;

async function syncOutboxQueue(): Promise<void> {
  if (isSyncing || !navigator.onLine || !api.isAuthenticated()) {
    await updateSyncPillUI();
    return;
  }
  isSyncing = true;
  await updateSyncPillUI();

  try {
    const pending = await getPendingOutboxItems();
    for (const item of pending) {
      await updateOutboxStatus(item.idempotencyKey, 'syncing');
      try {
        if (item.actionType === 'pos.checkout') {
          const checkoutRes = await api.posCheckout(item.payload);
          const existingRcp = await getRecentReceiptById(item.idempotencyKey);
          if (existingRcp && checkoutRes?.invoiceId) {
            await saveRecentReceipt({
              ...existingRcp,
              resourceId: checkoutRes.invoiceId,
              receiptNumber: checkoutRes.invoiceNumber || existingRcp.receiptNumber,
              isOfflineGenerated: false,
            });
          }
        } else if (item.actionType === 'credit.repayment') {
          const repayRes = await api.recordRepayment(item.payload);
          const existingRcp = await getRecentReceiptById(item.idempotencyKey);
          if (existingRcp && repayRes?.repaymentId) {
            await saveRecentReceipt({
              ...existingRcp,
              resourceId: repayRes.repaymentId,
              isOfflineGenerated: false,
            });
          }
        } else if (item.actionType === 'payment.verify') {
          await api.verifyDigitalReceipt(item.payload);
        } else if (item.actionType === 'expense.recorded') {
          await api.recordExpense(item.payload);
        } else if (item.actionType === 'daily_close.submit') {
          await api.submitDailyClose(item.payload);
        } else if (item.actionType === 'inventory.receive_batch') {
          await api.receiveStockBatch(item.payload);
        } else if (item.actionType === 'receipt.log_share') {
          await api.logReceiptShare(item.payload);
        }
        await removeOutboxItem(item.idempotencyKey);
      } catch (err) {
        const msg = message(err);
        const isConflict =
          (err instanceof ApiError && err.status === 409) ||
          msg.includes('already processed') ||
          msg.includes('already been verified') ||
          msg.includes('already completed') ||
          msg.includes('idempotent') ||
          msg.includes('Replay detected');

        const isNetworkDrop =
          (err instanceof ApiError && err.status === 0) ||
          msg.includes('Could not reach the API') ||
          msg.includes('Failed to fetch') ||
          msg.includes('NetworkError');

        if (isConflict) {
          // Idempotent duplicate: server already accepted transaction, safe to retire from outbox
          await removeOutboxItem(item.idempotencyKey);
        } else if (isNetworkDrop) {
          // Transient network disconnection: leave as 'pending' so next auto-sync retry drains it
          await updateOutboxStatus(item.idempotencyKey, 'pending');
          break; // Pause replay loop until connection stabilizes
        } else {
          // Hard business rule or validation failure
          await updateOutboxStatus(item.idempotencyKey, 'failed', msg);
          break; // Stop replay to preserve strict causal order
        }
      }
    }

    // Refresh catalog after outbox sync
    await syncCatalog();
  } catch (err) {
    console.error('Outbox sync error:', err);
  } finally {
    isSyncing = false;
    await updateSyncPillUI();
  }
}

async function syncCatalog(): Promise<void> {
  if (!navigator.onLine || !api.isAuthenticated()) return;
  try {
    const cursor = getLastSyncCursor() || undefined;
    const res = await api.posCatalogSync(cursor);
    if (res.products && res.products.length > 0) {
      await saveProducts(res.products);
    }
    if (res.customers && res.customers.length > 0) {
      await saveCustomers(res.customers);
    }
    if (res.serverTime) {
      setLastSyncCursor(res.serverTime);
    }
    try {
      const supRes = await api.getSuppliers();
      if (supRes.suppliers && supRes.suppliers.length > 0) {
        await saveSuppliers(supRes.suppliers);
      }
    } catch {
      // Suppliers sync is non-blocking
    }
  } catch {
    // Non-blocking delta sync
  }
}

async function updateSyncPillUI(): Promise<void> {
  const btn = document.querySelector<HTMLButtonElement>('#sync-pill-btn');
  if (!btn) return;
  const count = await getOutboxCount();
  const online = navigator.onLine;

  if (isSyncing) {
    btn.className = 'sync-pill syncing';
    btn.innerHTML = `<i></i><span>${esc(t().syncPillSyncing)}</span>`;
  } else if (!online) {
    btn.className = count > 0 ? 'sync-pill pending' : 'sync-pill failed';
    btn.innerHTML = `<i></i><span>${count > 0 ? `${count} ${esc(t().syncPillQueued)}` : (state.lang === 'am' ? 'ከመስመር ውጭ' : 'Offline')}</span>`;
  } else if (count > 0) {
    btn.className = 'sync-pill pending';
    btn.innerHTML = `<i></i><span>${count} ${esc(t().syncPillQueued)} (${esc(t().syncNow)})</span>`;
  } else {
    btn.className = 'sync-pill synced';
    btn.innerHTML = `<i></i><span>${esc(t().syncPillSynced)}</span>`;
  }
}

window.addEventListener('online', () => {
  void syncOutboxQueue();
});
window.addEventListener('offline', () => {
  void updateSyncPillUI();
});

// Periodic 60s auto-sync heartbeat to drain queued offline sales automatically
setInterval(() => {
  if (navigator.onLine && api.isAuthenticated()) {
    void syncOutboxQueue();
  }
}, 60000);

// ---------------------------------------------------------------------------
// Stabilization Sprint 1: Offline Sync & Emergency Queue Backup Drawer
// ---------------------------------------------------------------------------
async function openSyncAndBackupDrawer() {
  document.querySelector('#sync-backup-backdrop')?.remove();
  const count = await getOutboxCount();
  const title = state.lang === 'am' ? 'የዳታ ማመሳሰል እና ባክአፕ' : 'Sync & Offline Queue Backup';
  const health = storageHealthState;

  const storageStatusHtml = health
    ? `
      <div class="sync-stat-box" style="margin-bottom:12px;">
        <h4>${state.lang === 'am' ? 'የስልክ ማከማቻ ደህንነት' : 'Device Storage Health'}</h4>
        <p>${health.isPersisted ? '✅ Storage Persistent: Protected against OS cache eviction.' : (state.lang === 'am' ? '📲 ዳታዎ በቋሚነት እንዲቀመጥ መተግበሪያውን ወደ ስልክዎ ገጽ ይጫኑ (Install App to Home Screen)።' : '📲 Install App to Home Screen to lock permanent offline storage.')}</p>
        ${health.availableBytes !== undefined ? `<p style="margin-top:4px;">${state.lang === 'am' ? 'ክፍት ቦታ' : 'Free Quota'}: ~${Math.round(health.availableBytes / (1024 * 1024))} MB</p>` : ''}
      </div>
    `
    : '';

  document.body.insertAdjacentHTML(
    'beforeend',
    `
    <div class="drawer-backdrop" id="sync-backup-backdrop">
      <div class="drawer" role="dialog" aria-modal="true">
        <div class="drawer-header">
          <div>
            <span class="eyebrow">${esc(t().brand)}</span>
            <h3>${title}</h3>
          </div>
          <button class="drawer-close" id="sync-backup-close" type="button" aria-label="Close">✕</button>
        </div>
        <div class="sync-menu-content">
          ${storageStatusHtml}
          <div class="sync-stat-box">
            <h4>${state.lang === 'am' ? 'ያልተላኩ የሽያጭ እና ክፍያ መረጃዎች' : 'Pending Offline Queue'}</h4>
            <p><strong>${count}</strong> ${state.lang === 'am' ? 'መረጃዎች ተራ ላይ ይጠብቃሉ' : 'action(s) waiting to sync'}</p>
          </div>
          <div class="sync-action-grid">
            <button class="sync-backup-btn primary" id="sync-now-action-btn" type="button">
              🔄 ${state.lang === 'am' ? 'አሁን አመሳስል (Sync Now)' : 'Sync Now with Cloud'}
            </button>
            <button class="sync-backup-btn" id="export-queue-btn" type="button">
              📥 ${state.lang === 'am' ? 'ያልተላኩ መረጃዎችን አውርድ (.json)' : 'Export Offline Queue File (.json)'}
            </button>
            <button class="sync-backup-btn" id="import-queue-btn" type="button">
              📤 ${state.lang === 'am' ? 'የዳታ ፋይል አስገባ (Import Backup)' : 'Import & Merge Queue Backup'}
            </button>
            <input type="file" id="import-queue-file-input" accept=".json" style="display:none;">
          </div>
          <p class="form-feedback" id="sync-backup-feedback" role="status" style="margin-top:10px;"></p>
        </div>
      </div>
    </div>
    `
  );

  const backdrop = document.querySelector<HTMLElement>('#sync-backup-backdrop');
  const close = () => backdrop?.remove();
  document.querySelector('#sync-backup-close')?.addEventListener('click', close);
  backdrop?.addEventListener('click', (e) => { if (e.target === backdrop) close(); });

  const feedback = document.querySelector<HTMLElement>('#sync-backup-feedback');

  document.querySelector('#sync-now-action-btn')?.addEventListener('click', async () => {
    if (feedback) {
      feedback.textContent = state.lang === 'am' ? 'በማመሳሰል ላይ...' : 'Syncing outbox items...';
      feedback.className = 'form-feedback';
    }
    await syncOutboxQueue();
    const newCount = await getOutboxCount();
    if (feedback) {
      feedback.textContent = state.lang === 'am'
        ? `✓ ማመሳሰል ተጠናቋል! የቀሩ፡ ${newCount}`
        : `✓ Sync complete! Remaining pending: ${newCount}`;
      feedback.className = 'form-feedback success';
    }
  });

  document.querySelector('#export-queue-btn')?.addEventListener('click', async () => {
    try {
      const jsonStr = await exportOutboxQueue();
      const blob = new Blob([jsonStr], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      const dateTag = new Date().toISOString().slice(0, 10);
      a.href = url;
      a.download = `dailyclose_queue_backup_${dateTag}.json`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      if (feedback) {
        feedback.textContent = state.lang === 'am'
          ? '✓ የዳታ ፋይሉ ወርዷል! በቴሌግራም/ዋትስአፕ ለደህንነት መላክ ይችላሉ።'
          : '✓ Backup file exported! You can send via WhatsApp/Bluetooth for safekeeping.';
        feedback.className = 'form-feedback success';
      }
    } catch (err) {
      if (feedback) {
        feedback.textContent = message(err);
        feedback.className = 'form-feedback error';
      }
    }
  });

  const fileInput = document.querySelector<HTMLInputElement>('#import-queue-file-input');
  document.querySelector('#import-queue-btn')?.addEventListener('click', () => {
    fileInput?.click();
  });

  fileInput?.addEventListener('change', async () => {
    const file = fileInput.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const res = await importOutboxQueue(text);
      await updateSyncPillUI();
      if (feedback) {
        feedback.textContent = state.lang === 'am'
          ? `✓ ${res.importedCount} መረጃዎች ገብተዋል (${res.skippedDuplicateCount} ቀድሞ የነበሩ)።`
          : `✓ Successfully merged ${res.importedCount} item(s) (${res.skippedDuplicateCount} duplicate(s) skipped).`;
        feedback.className = 'form-feedback success';
      }
    } catch (err) {
      if (feedback) {
        feedback.textContent = message(err);
        feedback.className = 'form-feedback error';
      }
    }
  });
}

// ---------------------------------------------------------------------------
// Module 007: Post-Transaction Bilingual Receipt Modal & Share Telemetry
// ---------------------------------------------------------------------------
async function logOrQueueReceiptShare(
  receipt: BilingualReceipt,
  channel: 'whatsapp' | 'bluetooth_thermal' | 'copy',
  lang: ReceiptLanguage
): Promise<void> {
  if (!receipt.resourceId) return;
  const shareKey =
    typeof crypto !== 'undefined' && crypto.randomUUID
      ? crypto.randomUUID()
      : `share-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
  const sharePayload = {
    idempotencyKey: shareKey,
    receiptType: receipt.receiptType,
    resourceId: receipt.resourceId,
    channel,
    language: lang,
    recipientPhone: receipt.customerPhone || undefined,
  };

  if (!navigator.onLine) {
    await addOutboxItem({
      actionType: 'receipt.log_share',
      endpoint: '/api/v1/receipts/log-share',
      method: 'POST',
      payload: sharePayload,
      idempotencyKey: shareKey,
      description: `Receipt share audit (${channel})`,
    });
    await updateSyncPillUI();
    return;
  }

  try {
    await api.logReceiptShare(sharePayload);
  } catch {
    // Non-blocking audit logging
  }
}

function openReceiptModal(initialReceipt: BilingualReceipt): void {
  const existing = document.querySelector('#receipt-modal-backdrop');
  if (existing) existing.remove();

  let receipt = initialReceipt;
  let selectedLang: ReceiptLanguage = 'bilingual';

  const modalHtml = `
    <div class="drawer-backdrop" id="receipt-modal-backdrop">
      <div class="drawer" role="dialog" aria-modal="true" aria-labelledby="receipt-modal-title">
        <div class="drawer-header">
          <div>
            <span class="eyebrow">${esc(t().brand)} · ${esc(t().receiptTitle)}</span>
            <h3 id="receipt-modal-title">${esc(receipt.receiptNumber)}</h3>
            <p>${esc(receipt.customerName)} · ${esc(receipt.dateTimeEatFormatted)}${receipt.isOfflineGenerated ? ' · 📶 Offline Ready' : ''}</p>
          </div>
          <button class="drawer-close" id="receipt-modal-close" type="button" aria-label="Close">✕</button>
        </div>

        <div class="receipt-lang-pills" role="group" aria-label="Receipt Language">
          <button type="button" class="receipt-lang-pill active" data-rcp-lang="bilingual">${esc(t().langBilingual)}</button>
          <button type="button" class="receipt-lang-pill" data-rcp-lang="am">${esc(t().langAmharic)}</button>
          <button type="button" class="receipt-lang-pill" data-rcp-lang="en">${esc(t().langEnglish)}</button>
        </div>

        <pre class="receipt-preview-box" id="receipt-preview-text"></pre>

        <div class="receipt-actions-grid">
          <button type="button" id="receipt-whatsapp-btn" class="btn-whatsapp">
            💬 ${esc(t().shareWhatsApp)}
          </button>
          <button type="button" id="receipt-print-btn" class="btn-thermal-print">
            🖨️ ${esc(t().printThermal)}
          </button>
        </div>

        <div style="display:flex;gap:8px;">
          <button type="button" id="receipt-copy-btn" class="button quiet" style="flex:1;min-height:42px;">
            📋 ${esc(t().copyReceipt)}
          </button>
          <button type="button" id="receipt-done-btn" class="button outline" style="flex:1;min-height:42px;">
            ${state.lang === 'am' ? 'ዝጋ' : 'Done'}
          </button>
        </div>

        <p class="form-feedback" id="receipt-modal-feedback" role="status" aria-live="polite" style="margin-top:10px;"></p>
      </div>
    </div>
  `;

  document.body.insertAdjacentHTML('beforeend', modalHtml);

  const backdrop = document.querySelector<HTMLElement>('#receipt-modal-backdrop');
  const previewEl = document.querySelector<HTMLElement>('#receipt-preview-text');
  const feedbackEl = document.querySelector<HTMLElement>('#receipt-modal-feedback');

  const updatePreview = () => {
    if (previewEl) {
      previewEl.textContent = getReceiptText(receipt, selectedLang);
    }
  };
  updatePreview();

  // If online and transaction has a server resourceId, hydrate canonical receipt in background
  if (navigator.onLine && receipt.resourceId && receipt.isOfflineGenerated) {
    const resId = receipt.resourceId;
    (receipt.receiptType === 'pos' ? api.getPosReceipt(resId).then((dto) => posReceiptFromApi(dto, receipt.idempotencyKey)) : api.getRepaymentReceipt(resId).then((dto) => repaymentReceiptFromApi(dto, receipt.idempotencyKey)))
      .then(async (hydrated) => {
        receipt = hydrated;
        await saveRecentReceipt(hydrated);
        updatePreview();
      })
      .catch(() => { /* offline receipt already accurate */ });
  }

  const closeModal = () => backdrop?.remove();
  document.querySelector<HTMLButtonElement>('#receipt-modal-close')?.addEventListener('click', closeModal);
  document.querySelector<HTMLButtonElement>('#receipt-done-btn')?.addEventListener('click', closeModal);
  backdrop?.addEventListener('click', (e) => {
    if (e.target === backdrop) closeModal();
  });

  document.querySelectorAll<HTMLButtonElement>('[data-rcp-lang]').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('[data-rcp-lang]').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      selectedLang = (btn.dataset.rcpLang as ReceiptLanguage) || 'bilingual';
      updatePreview();
    });
  });

  document.querySelector<HTMLButtonElement>('#receipt-whatsapp-btn')?.addEventListener('click', async () => {
    await shareReceiptWhatsApp(receipt, selectedLang);
    void logOrQueueReceiptShare(receipt, 'whatsapp', selectedLang);
    if (feedbackEl) {
      feedbackEl.style.color = 'var(--green-dark)';
      feedbackEl.textContent = state.lang === 'am' ? 'በዋትስአፕ ለመላክ ተከፍቷል።' : 'Opened WhatsApp receipt share.';
    }
  });

  document.querySelector<HTMLButtonElement>('#receipt-print-btn')?.addEventListener('click', async () => {
    const printBtn = document.querySelector<HTMLButtonElement>('#receipt-print-btn');
    if (printBtn) printBtn.disabled = true;
    const result = await printReceiptThermal58mm(receipt, selectedLang);
    if (printBtn) printBtn.disabled = false;
    void logOrQueueReceiptShare(receipt, 'bluetooth_thermal', selectedLang);
    if (feedbackEl) {
      feedbackEl.style.color = 'var(--green-dark)';
      feedbackEl.textContent = state.lang === 'am' ? result.messageAm : result.messageEn;
    }
  });

  document.querySelector<HTMLButtonElement>('#receipt-copy-btn')?.addEventListener('click', async () => {
    const ok = await copyReceiptText(getReceiptText(receipt, selectedLang));
    void logOrQueueReceiptShare(receipt, 'copy', selectedLang);
    if (feedbackEl) {
      feedbackEl.style.color = ok ? 'var(--green-dark)' : '#9b3d32';
      feedbackEl.textContent = ok ? t().receiptCopied : 'Clipboard unavailable.';
    }
  });
}

function renderRecentReceiptsSection(receipts: BilingualReceipt[]): string {
  if (!receipts.length) return '';
  const canVoid = ['owner', 'manager', 'admin'].includes((state.user?.role || '').toLowerCase());
  const rows = receipts.map((r) => {
    const amtStr = r.receiptType === 'pos' ? formatEtbSantim(r.totalSantim) : formatEtbSantim(r.amountPaidSantim);
    const kindLabel = r.receiptType === 'pos'
      ? (state.lang === 'am' ? 'POS ሽያጭ' : 'POS Sale')
      : (state.lang === 'am' ? 'የብድር ክፍያ' : 'Credit Repayment');
    const voidBtn = canVoid && r.receiptType === 'pos' && r.resourceId && !r.isOfflineGenerated
      ? `<button class="btn-void-mini" type="button" data-void-invoice="${esc(r.resourceId)}" data-void-number="${esc(r.receiptNumber)}">↩️ ${state.lang === 'am' ? 'ሰርዝ' : 'Void'}</button>`
      : '';
    return `
      <div class="recent-receipt-row">
        <div class="recent-receipt-meta">
          <h4>${esc(r.receiptNumber)} · ${amtStr} ETB</h4>
          <p>${esc(kindLabel)} · ${esc(r.customerName)} · ${esc(r.dateTimeEatFormatted)}</p>
        </div>
        <div style="display:flex;gap:6px;align-items:center;">
          ${voidBtn}
          <button class="btn-receipt-mini" type="button" data-open-receipt="${esc(r.id)}">
            🧾 ${esc(t().viewReceipt)}
          </button>
        </div>
      </div>
    `;
  }).join('');

  return `
    <section class="section-block" style="margin-top:16px;">
      <div class="section-heading">
        <div>
          <p class="eyebrow">${esc(t().brand)}</p>
          <h2>${esc(t().recentReceiptsTitle)}</h2>
        </div>
      </div>
      <div class="recent-receipts-list">${rows}</div>
    </section>
  `;
}

function openVoidSaleDrawer(invoiceId: string, invoiceNumber: string, onVoided?: () => void): void {
  document.querySelector('#void-sale-backdrop')?.remove();
  const title = state.lang === 'am' ? 'ሽያጭ ሰርዝ / Void Sale' : 'Void Sale / ሽያጭ ሰርዝ';
  document.body.insertAdjacentHTML(
    'beforeend',
    `
    <div class="drawer-backdrop" id="void-sale-backdrop">
      <div class="drawer" role="dialog" aria-modal="true">
        <div class="drawer-header">
          <div>
            <span class="eyebrow">${esc(invoiceNumber)}</span>
            <h3>${title}</h3>
          </div>
          <button class="drawer-close" id="void-sale-close" type="button" aria-label="Close">✕</button>
        </div>
        <p style="font-size:12px;color:#991b1b;background:#fef2f2;border:1px solid #fecaca;border-radius:10px;padding:10px 12px;margin:0 0 12px;">
          ${state.lang === 'am'
            ? 'ይህ ድርጊት ደረሰኙን ይሰርዛል፣ ዕቃውን ወደ መጋዘን ይመልሳል፣ እና የገንዘብ ሪፖርቱን ያስተካክላል።'
            : 'Voiding restores sold items back to stock, reverses payment lines, and logs an immutable audit event.'}
        </p>
        <form id="void-sale-form" novalidate>
          <div class="field">
            <label for="void-reason-input" style="font-size:12px;font-weight:800;color:#1b3528;">${state.lang === 'am' ? 'የመሰረዝ ምክንያት (ግዴታ)' : 'Void Reason (Required)'}</label>
            <input id="void-reason-input" type="text" required minlength="3" placeholder="${state.lang === 'am' ? 'ለምሳሌ፡ ደንበኛ ዕቃ መለሰ / የተሳሳተ ሽያጭ' : 'e.g. Customer returned item / wrong SKU'}" style="width:100%;height:42px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;margin-top:6px;">
          </div>
          <p class="form-feedback" id="void-sale-feedback" role="alert"></p>
          <button class="button full" id="void-sale-submit" type="submit" style="margin-top:10px;background:#b91c1c;color:#fff;border:none;">
            ${state.lang === 'am' ? 'ሽያጩን ሰርዝ' : 'Confirm Void Sale'}
          </button>
        </form>
      </div>
    </div>
    `
  );
  const backdrop = document.querySelector<HTMLElement>('#void-sale-backdrop');
  const close = () => backdrop?.remove();
  document.querySelector('#void-sale-close')?.addEventListener('click', close);
  backdrop?.addEventListener('click', (e) => { if (e.target === backdrop) close(); });

  document.querySelector<HTMLFormElement>('#void-sale-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const reason = document.querySelector<HTMLInputElement>('#void-reason-input')?.value.trim() || '';
    const feedback = document.querySelector<HTMLElement>('#void-sale-feedback');
    const submitBtn = document.querySelector<HTMLButtonElement>('#void-sale-submit');
    if (reason.length < 3) {
      if (feedback) {
        feedback.textContent = state.lang === 'am' ? 'እባክዎ ቢያንስ 3 ፊደላት ምክንያት ያስገቡ' : 'Please enter a reason (at least 3 characters).';
        feedback.className = 'form-feedback error';
      }
      return;
    }
    if (submitBtn) submitBtn.disabled = true;
    try {
      const idempotencyKey = (typeof crypto !== 'undefined' && crypto.randomUUID)
        ? crypto.randomUUID()
        : `void-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      const res = await api.voidPosSale(invoiceId, { reason, idempotencyKey });
      if (feedback) {
        feedback.textContent = `✓ Voided ${res.invoiceNumber} · ${res.restoredUnits} unit(s) restored to stock.`;
        feedback.className = 'form-feedback success';
      }
      await syncCatalog().catch(() => {});
      setTimeout(() => {
        close();
        onVoided?.();
      }, 900);
    } catch (err) {
      if (feedback) {
        feedback.textContent = message(err);
        feedback.className = 'form-feedback error';
      }
      if (submitBtn) submitBtn.disabled = false;
    }
  });
}

function openRecordExpenseDrawer(onRecorded?: () => void): void {
  document.querySelector('#expense-drawer-backdrop')?.remove();
  let selectedCat: ExpenseCategory = 'transport';
  const categories: Array<{ id: ExpenseCategory; label: string }> = [
    { id: 'transport', label: state.lang === 'am' ? '🚗 ትራንስፖርት' : '🚗 Transport / ትራንስፖርት' },
    { id: 'utilities', label: state.lang === 'am' ? '💡 መብራትና ውሃ' : '💡 Utilities / መብራትና ውሃ' },
    { id: 'supplies', label: state.lang === 'am' ? '📦 ዕቃ' : '📦 Supplies / ዕቃ' },
    { id: 'staff_allowance', label: state.lang === 'am' ? '👤 ሰራተኛ' : '👤 Staff / ሰራተኛ' },
    { id: 'supplier_cash', label: state.lang === 'am' ? '🏪 አቅራቢ' : '🏪 Supplier / አቅራቢ' },
    { id: 'other', label: state.lang === 'am' ? '📝 ሌላ' : '📝 Other / ሌላ' },
  ];

  const catPills = categories.map((c, idx) =>
    `<button type="button" class="expense-cat-pill ${idx === 0 ? 'active' : ''}" data-exp-cat="${c.id}">${c.label}</button>`
  ).join('');

  document.body.insertAdjacentHTML(
    'beforeend',
    `
    <div class="drawer-backdrop" id="expense-drawer-backdrop">
      <div class="drawer" role="dialog" aria-modal="true">
        <div class="drawer-header">
          <div>
            <span class="eyebrow">${esc(t().brand)}</span>
            <h3>${state.lang === 'am' ? '💸 የጥሬ ገንዘብ ወጪ መዝግብ' : '💸 Record Cash Expense / ወጪ መዝግብ'}</h3>
          </div>
          <button class="drawer-close" id="expense-drawer-close" type="button" aria-label="Close">✕</button>
        </div>
        <form id="record-expense-form" novalidate>
          <div class="field" style="margin-bottom:10px;">
            <label style="font-size:12px;font-weight:800;color:#1b3528;display:block;margin-bottom:6px;">${state.lang === 'am' ? 'የወጪ አይነት' : 'Category / የወጪ አይነት'}</label>
            <div class="expense-cat-grid" id="expense-cat-grid">${catPills}</div>
          </div>
          <div class="field" style="margin-bottom:10px;">
            <label for="expense-amount-input" style="font-size:12px;font-weight:800;color:#1b3528;">${state.lang === 'am' ? 'መጠን (ብር)' : 'Amount (ETB)'}</label>
            <input id="expense-amount-input" type="number" step="0.01" min="0.01" required placeholder="e.g. 150.00" style="width:100%;height:44px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;font-size:16px;font-weight:800;margin-top:4px;">
          </div>
          <div class="field" style="margin-bottom:10px;">
            <label for="expense-note-input" style="font-size:12px;font-weight:800;color:#1b3528;">${state.lang === 'am' ? 'ማብራሪያ' : 'Note / Description'}</label>
            <input id="expense-note-input" type="text" required placeholder="${state.lang === 'am' ? 'ለምሳሌ፡ የባጃጅ ኪራይ / ላስቲክ ግዢ' : 'e.g. Bajaj delivery / packaging bags'}" style="width:100%;height:42px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;margin-top:4px;">
          </div>
          <div class="field" style="margin-bottom:10px;">
            <label for="expense-ref-input" style="font-size:12px;font-weight:800;color:#1b3528;">${state.lang === 'am' ? 'የደረሰኝ ቁጥር (አማራጭ)' : 'Voucher / Receipt Ref (Optional)'}</label>
            <input id="expense-ref-input" type="text" placeholder="e.g. VCH-014" style="width:100%;height:40px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;margin-top:4px;">
          </div>
          <p class="form-feedback" id="expense-form-feedback" role="status"></p>
          <button class="button primary full" id="expense-submit-btn" type="submit" style="margin-top:8px;">
            ${state.lang === 'am' ? 'ወጪ መዝግብ' : 'Save Cash Expense'}
          </button>
        </form>
      </div>
    </div>
    `
  );

  const backdrop = document.querySelector<HTMLElement>('#expense-drawer-backdrop');
  const close = () => backdrop?.remove();
  document.querySelector('#expense-drawer-close')?.addEventListener('click', close);
  backdrop?.addEventListener('click', (e) => { if (e.target === backdrop) close(); });

  document.querySelectorAll<HTMLButtonElement>('[data-exp-cat]').forEach((btn) => {
    btn.addEventListener('click', () => {
      selectedCat = (btn.dataset.expCat as ExpenseCategory) || 'other';
      document.querySelectorAll<HTMLButtonElement>('[data-exp-cat]').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
    });
  });

  document.querySelector<HTMLFormElement>('#record-expense-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const amount = Number(document.querySelector<HTMLInputElement>('#expense-amount-input')?.value || 0);
    const note = document.querySelector<HTMLInputElement>('#expense-note-input')?.value.trim() || '';
    const reference = document.querySelector<HTMLInputElement>('#expense-ref-input')?.value.trim() || undefined;
    const feedback = document.querySelector<HTMLElement>('#expense-form-feedback');
    const submitBtn = document.querySelector<HTMLButtonElement>('#expense-submit-btn');

    if (!(amount > 0) || !note) {
      if (feedback) {
        feedback.textContent = state.lang === 'am' ? 'እባክዎ ትክክለኛ መጠንና ማብራሪያ ያስገቡ' : 'Please enter an amount greater than 0 and a note.';
        feedback.className = 'form-feedback error';
      }
      return;
    }

    if (submitBtn) submitBtn.disabled = true;
    const idempotencyKey = (typeof crypto !== 'undefined' && crypto.randomUUID)
      ? crypto.randomUUID()
      : `exp-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const payload: ExpenseInput = {
      idempotencyKey,
      amount,
      category: selectedCat,
      note,
      ...(reference ? { reference } : {}),
    };

    try {
      if (!navigator.onLine) {
        await addOutboxItem({
          idempotencyKey,
          actionType: 'expense.recorded',
          endpoint: '/api/v1/expenses',
          payload,
          createdAt: new Date().toISOString(),
          status: 'pending',
          retryCount: 0,
        });
        await updateSyncPillUI();
        if (feedback) {
          feedback.textContent = state.lang === 'am' ? '✓ ከመስመር ውጭ ተቀምጧል (ሲገናኝ ይላካል)' : '✓ Saved offline — will sync when online.';
          feedback.className = 'form-feedback success';
        }
        setTimeout(() => { close(); onRecorded?.(); }, 800);
        return;
      }

      const res = await api.recordExpense(payload);
      if (feedback) {
        feedback.textContent = `✓ Recorded ${money(res.amountEtb)} (${res.category})`;
        feedback.className = 'form-feedback success';
      }
      setTimeout(() => { close(); onRecorded?.(); }, 800);
    } catch (err) {
      const errMsg = message(err);
      if (!navigator.onLine || errMsg.toLowerCase().includes('fetch') || errMsg.toLowerCase().includes('network')) {
        await addOutboxItem({
          idempotencyKey,
          actionType: 'expense.recorded',
          endpoint: '/api/v1/expenses',
          payload,
          createdAt: new Date().toISOString(),
          status: 'pending',
          retryCount: 0,
        });
        await updateSyncPillUI();
        if (feedback) {
          feedback.textContent = '✓ Saved to offline queue.';
          feedback.className = 'form-feedback success';
        }
        setTimeout(() => { close(); onRecorded?.(); }, 800);
        return;
      }
      if (feedback) {
        feedback.textContent = errMsg;
        feedback.className = 'form-feedback error';
      }
      if (submitBtn) submitBtn.disabled = false;
    }
  });
}

function attachRecentReceiptListeners(onVoided?: () => void): void {
  document.querySelectorAll<HTMLButtonElement>('[data-void-invoice]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const invoiceId = btn.dataset.voidInvoice;
      const invoiceNumber = btn.dataset.voidNumber || 'POS Sale';
      if (invoiceId) openVoidSaleDrawer(invoiceId, invoiceNumber, onVoided);
    });
  });
  document.querySelectorAll<HTMLButtonElement>('[data-open-receipt]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.dataset.openReceipt;
      if (!id) return;
      const localRcp = await getRecentReceiptById(id);
      if (localRcp) {
        if (navigator.onLine && localRcp.resourceId) {
          try {
            const hydrated = localRcp.receiptType === 'pos'
              ? posReceiptFromApi(await api.getPosReceipt(localRcp.resourceId), localRcp.idempotencyKey)
              : repaymentReceiptFromApi(await api.getRepaymentReceipt(localRcp.resourceId), localRcp.idempotencyKey);
            await saveRecentReceipt(hydrated);
            openReceiptModal(hydrated);
            return;
          } catch {
            // Fall back cleanly to local cached receipt
          }
        }
        openReceiptModal(localRcp);
      }
    });
  });
}

async function openRepaymentDrawer(shopId: string, shopName: string, owed: number) {
  let insights: CreditInsights | null = null;
  try {
    insights = await api.getCreditInsights(shopId);
  } catch {
    // Graceful fallback if insights are loading or unavailable
  }

  const existingDrawer = document.querySelector('#repayment-drawer-backdrop');
  if (existingDrawer) existingDrawer.remove();

  const halfOwed = Math.round((owed / 2) * 100) / 100;
  let selectedMethod = 'cash';
  const idempotencyKey = (typeof crypto !== 'undefined' && crypto.randomUUID) ? crypto.randomUUID() : 'idemp-' + Date.now() + '-' + Math.random().toString(36).slice(2, 9);

  const insightBadge = insights ? `
    <div class="insights-badge">
      <span>${insights.riskTier === 'LOW' ? '🟢' : insights.riskTier === 'MEDIUM' ? '🟡' : '🔴'}</span>
      <span>${esc(insights.riskTier)} Risk · ${insights.recoveryRatePercent}% Repaid</span>
    </div>
  ` : '';

  const drawerHtml = `
    <div class="drawer-backdrop" id="repayment-drawer-backdrop">
      <div class="drawer" role="dialog" aria-modal="true" aria-labelledby="drawer-title">
        <div class="drawer-header">
          <div>
            <span class="eyebrow">${esc(t().brand)} · ${esc(t().repayTitle)}</span>
            <h3 id="drawer-title">${esc(shopName)}</h3>
            <p>${esc(t().totalOwed)}: <strong>${money(owed)}</strong></p>
            ${insightBadge}
          </div>
          <button class="drawer-close" id="drawer-close" type="button" aria-label="Close">✕</button>
        </div>

        <form id="repayment-form" novalidate>
          <label style="display:block;margin:12px 0 6px;font-size:12px;font-weight:800;color:#2c493b;">${esc(t().amount)}</label>
          <div class="drawer-chips">
            <button class="drawer-chip active" type="button" data-amt="${owed}">${state.lang === 'am' ? 'ሙሉ' : 'Full'} (${money(owed)})</button>
            <button class="drawer-chip" type="button" data-amt="${halfOwed}">50% (${money(halfOwed)})</button>
            <button class="drawer-chip" type="button" data-amt="">${state.lang === 'am' ? 'ሌላ' : 'Custom'}</button>
          </div>

          <div class="amount-input">
            <span>ETB</span>
            <input id="repay-amount-input" name="amount" type="number" step="0.01" min="0.01" max="${owed}" value="${owed}" required>
          </div>

          <label style="display:block;margin:14px 0 6px;font-size:12px;font-weight:800;color:#2c493b;">${esc(t().payMethod)}</label>
          <div class="method-grid">
            <button class="method-card active" type="button" data-method="cash">💵 ${esc(t().cash)}</button>
            <button class="method-card" type="button" data-method="telebirr">📱 ${esc(t().telebirr)}</button>
            <button class="method-card" type="button" data-method="cbe">🏦 ${esc(t().cbe)}</button>
          </div>

          <label for="repay-ref" style="display:block;margin:12px 0 6px;font-size:12px;font-weight:800;color:#2c493b;">${esc(t().reference)}</label>
          <input id="repay-ref" name="reference" type="text" placeholder="TXN-12345 or Cash receipt #" style="width:100%;height:46px;border:1px solid #cbd8ce;border-radius:11px;padding:0 12px;background:#fcfdfb;">

          <label for="repay-notes" style="display:block;margin:12px 0 6px;font-size:12px;font-weight:800;color:#2c493b;">${esc(t().notes)}</label>
          <input id="repay-notes" name="notes" type="text" placeholder="${state.lang === 'am' ? 'ተጨማሪ ማስታወሻ...' : 'Partial collection notes...'}" style="width:100%;height:46px;border:1px solid #cbd8ce;border-radius:11px;padding:0 12px;background:#fcfdfb;">

          <p class="form-feedback" id="repay-feedback" role="status" aria-live="polite"></p>

          <button class="button primary full" id="repay-submit" type="submit" style="margin-top:16px;">
            ${icon('check')} ${esc(t().confirmRepayment)}
          </button>
        </form>
      </div>
    </div>
  `;

  document.body.insertAdjacentHTML('beforeend', drawerHtml);

  const backdrop = document.querySelector<HTMLElement>('#repayment-drawer-backdrop');
  const closeBtn = document.querySelector<HTMLButtonElement>('#drawer-close');
  const amountInput = document.querySelector<HTMLInputElement>('#repay-amount-input');
  const form = document.querySelector<HTMLFormElement>('#repayment-form');
  const feedback = document.querySelector<HTMLElement>('#repay-feedback');
  const submitBtn = document.querySelector<HTMLButtonElement>('#repay-submit');

  const closeDrawer = () => backdrop?.remove();
  closeBtn?.addEventListener('click', closeDrawer);
  backdrop?.addEventListener('click', (e) => {
    if (e.target === backdrop) closeDrawer();
  });

  document.querySelectorAll<HTMLButtonElement>('.drawer-chip').forEach((chip) => {
    chip.addEventListener('click', () => {
      document.querySelectorAll('.drawer-chip').forEach((c) => c.classList.remove('active'));
      chip.classList.add('active');
      const val = chip.dataset.amt;
      if (val && amountInput) {
        amountInput.value = val;
      } else if (amountInput) {
        amountInput.value = '';
        amountInput.focus();
      }
    });
  });

  document.querySelectorAll<HTMLButtonElement>('.method-card').forEach((card) => {
    card.addEventListener('click', () => {
      document.querySelectorAll('.method-card').forEach((c) => c.classList.remove('active'));
      card.classList.add('active');
      selectedMethod = card.dataset.method || 'cash';
    });
  });

  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const amountVal = Number(amountInput?.value);
    const refVal = (document.querySelector<HTMLInputElement>('#repay-ref')?.value || '').trim();
    const notesVal = (document.querySelector<HTMLInputElement>('#repay-notes')?.value || '').trim();

    if (!amountVal || amountVal <= 0 || !Number.isFinite(amountVal)) {
      if (feedback) feedback.textContent = state.lang === 'am' ? 'እባክዎ ትክክለኛ መጠን ያስገቡ።' : 'Please enter a valid repayment amount.';
      return;
    }

    if (submitBtn) submitBtn.disabled = true;
    if (feedback) feedback.textContent = '';

    const payload: RepaymentInput = {
      shopId,
      amount: amountVal,
      paymentMethod: selectedMethod,
      idempotencyKey,
      reference: refVal || undefined,
      notes: notesVal || undefined,
    };

    try {
      const customers = await getAllCustomers();
      const matchedCustomer = customers.find((c) => c.id === shopId);
      const fallbackShop = state.shops.find((s) => s.id === shopId);
      const customerPhone = matchedCustomer?.phone || fallbackShop?.phone || null;
      const shopNameDisplay = state.user?.tenantName || t().brand;
      const prevSantim = matchedCustomer ? matchedCustomer.openBalanceSantim : etbToSantimExact(owed);
      const paidSantim = etbToSantimExact(amountVal);

      if (!navigator.onLine) {
        await addOutboxItem({
          actionType: 'credit.repayment',
          endpoint: '/api/v1/credits/repayments',
          method: 'POST',
          payload,
          idempotencyKey,
          description: `Repayment: ${payload.amount} ETB (${payload.paymentMethod})`,
        });
        await updateLocalCustomerBalance(shopId, -paidSantim);
        await updateSyncPillUI();
        const remSantim = Math.max(0, prevSantim - paidSantim);
        const offlineRcp = buildRepaymentReceiptOffline({
          idempotencyKey,
          shopName: shopNameDisplay,
          customerId: shopId,
          customerName: shopName,
          customerPhone,
          previousBalanceSantim: prevSantim,
          amountPaidSantim: paidSantim,
          remainingBalanceSantim: remSantim,
          paymentMethod: selectedMethod,
          reference: refVal || null,
          notes: notesVal || null,
          isOfflineGenerated: true,
        });
        await saveRecentReceipt(offlineRcp);
        if (feedback) feedback.textContent = t().offlineSaved;
        window.setTimeout(async () => {
          closeDrawer();
          await render();
          openReceiptModal(offlineRcp);
        }, 450);
        return;
      }

      const repayRes = await api.recordRepayment(payload);
      await updateLocalCustomerBalance(shopId, -paidSantim);
      let finalReceipt: BilingualReceipt;
      try {
        const dto = await api.getRepaymentReceipt(repayRes.repaymentId);
        finalReceipt = repaymentReceiptFromApi(dto, idempotencyKey);
      } catch {
        finalReceipt = buildRepaymentReceiptOffline({
          idempotencyKey,
          repaymentId: repayRes.repaymentId,
          shopName: shopNameDisplay,
          customerId: shopId,
          customerName: shopName,
          customerPhone,
          previousBalanceSantim: etbToSantimExact(repayRes.customerOutstandingEtb) + paidSantim,
          amountPaidSantim: paidSantim,
          remainingBalanceSantim: etbToSantimExact(repayRes.customerOutstandingEtb),
          paymentMethod: selectedMethod,
          reference: refVal || null,
          notes: notesVal || null,
          isOfflineGenerated: false,
        });
      }
      await saveRecentReceipt(finalReceipt);

      if (feedback) {
        feedback.style.color = 'var(--green-dark)';
        feedback.textContent = t().repaymentSuccess;
      }
      window.setTimeout(async () => {
        closeDrawer();
        await render();
        openReceiptModal(finalReceipt);
      }, 400);
    } catch (err) {
      if (feedback) {
        feedback.style.color = '#9b3d32';
        feedback.textContent = message(err);
      }
      if (submitBtn) submitBtn.disabled = false;
    }
  });
}


function openVerifyDigitalDrawer(paymentLineId?: string, expectedAmountEtb?: number, initialText = '') {
  openDualPaymentSyncDrawer('qr', paymentLineId, expectedAmountEtb, initialText);
}

function openDualPaymentSyncDrawer(
  defaultTab: 'sms' | 'qr' = 'sms',
  paymentLineId?: string,
  expectedAmountEtb?: number,
  initialText = '',
) {
  const existingDrawer = document.querySelector('#verify-drawer-backdrop');
  if (existingDrawer) existingDrawer.remove();

  let activeTab: 'sms' | 'qr' = defaultTab;
  let smsAmountEtb = 0;
  let smsMethod = 'telebirr';
  let smsReference = '';
  let smsAlreadyRecorded = false;
  let smsCart: Array<{ product: OfflineProduct; quantity: number }> = [];

  const tabSmsLbl = state.lang === 'am' ? '📲 በSMS ሽያጭ' : '📲 Sync Bank SMS';
  const tabQrLbl = state.lang === 'am' ? '📷 ደረሰኝ QR አረጋግጥ' : '📷 Scan Receipt QR';
  const scanQrLabel = state.lang === 'am' ? '📷 ደረሰኝ QR ይቃኙ' : '📷 Scan Receipt QR';
  const pasteSmsLabel = state.lang === 'am' ? '📋 የባንክ SMS ለጥፍ' : '📋 Paste Bank SMS';
  const expectedAmtLbl = state.lang === 'am' ? 'የሚጠበቅ መጠን (ETB — ለQR አማራጭ)' : 'Expected Amount (ETB, optional for QR URLs)';

  const drawerHtml = `
    <div class="drawer-backdrop" id="verify-drawer-backdrop">
      <div class="drawer" role="dialog" aria-modal="true" aria-labelledby="verify-drawer-title">
        <div class="drawer-header">
          <div>
            <span class="eyebrow">${esc(t().brand)} · ${state.lang === 'am' ? 'ክፍያ እና ሽያጭ' : 'PAYMENT SYNC'}</span>
            <h3 id="verify-drawer-title">${state.lang === 'am' ? 'SMS ሽያጭ / QR ማረጋገጫ' : 'SMS Sale / Verify QR'}</h3>
          </div>
          <button class="drawer-close" id="verify-drawer-close" type="button" aria-label="Close">✕</button>
        </div>

        <div class="dual-tab-bar" role="tablist">
          <button class="dual-tab-btn${activeTab === 'sms' ? ' active' : ''}" id="tab-btn-sms" type="button" role="tab">${tabSmsLbl}</button>
          <button class="dual-tab-btn${activeTab === 'qr' ? ' active' : ''}" id="tab-btn-qr" type="button" role="tab">${tabQrLbl}</button>
        </div>

        <!-- TAB 1: Sync Bank SMS -> Select Sold Products -->
        <div id="panel-sms-sync" style="display:${activeTab === 'sms' ? 'block' : 'none'};">
          <div style="display:flex;gap:8px;margin-bottom:8px;">
            <button class="button primary" id="btn-sms-paste-clip" type="button" style="flex:1;min-height:42px;font-size:12px;">${pasteSmsLabel}</button>
            <button class="button outline" id="btn-sms-parse-now" type="button" style="min-height:42px;font-size:12px;">${state.lang === 'am' ? 'ተንትን' : 'Parse SMS'}</button>
          </div>
          <div class="sms-examples-bar" aria-label="Sample SMS templates">
            <span style="font-size:11px;font-weight:700;color:#476356;">${state.lang === 'am' ? 'ምሳሌ ሞክር:' : 'Try sample:'}</span>
            <button type="button" class="sms-example-chip" id="btn-sample-telebirr-sms">📲 127 Telebirr SMS</button>
            <button type="button" class="sms-example-chip" id="btn-sample-cbe-sms">🏦 CBE Credit SMS</button>
          </div>
          <textarea id="sms-sale-input" rows="3" placeholder="${esc(t().receiptTextPlaceholder)}" style="width:100%;border:1px solid #cce0d2;border-radius:12px;padding:10px 12px;font-size:12px;font-family:inherit;resize:vertical;">${esc(activeTab === 'sms' ? initialText : '')}</textarea>

          <div id="sms-parsed-banner" class="sms-parsed-banner" style="display:none;margin-top:10px;"></div>

          <div id="sms-product-section" style="display:none;margin-top:10px;">
            <p style="margin:0 0 6px;font-size:12px;font-weight:800;color:#183327;">${state.lang === 'am' ? 'የተሸጠው ዕቃ እና ብዛት ምንድነው?' : 'Which product & how many did you sell?'}</p>
            <div id="sms-suggestions-container" class="sms-suggestions-grid"></div>

            <div style="display:flex;gap:6px;margin-bottom:10px;">
              <select id="sms-product-select" style="flex:1;min-width:0;height:40px;border:1px solid #cbd8ce;border-radius:10px;padding:0 10px;font-size:12px;background:#fff;">
                <option value="">-- ${state.lang === 'am' ? 'ዕቃ ይምረጡ' : 'Add product from catalog'} --</option>
              </select>
              <button id="sms-scan-product-btn" class="btn-scan-cam" type="button" style="height:40px;padding:0 10px;">📷</button>
            </div>

            <div id="sms-alloc-list"></div>
            <div id="sms-alloc-diff" class="tender-diff-badge" style="margin:10px 0;">
              <span>${state.lang === 'am' ? 'ለመመደብ የቀረ' : 'Remaining to allocate'}</span>
              <strong>0.00 ETB</strong>
            </div>

            <p class="form-feedback" id="sms-sale-feedback" role="alert"></p>
            <button id="btn-sms-record-sale" class="button primary full" type="button" style="margin-top:8px;">
              ${state.lang === 'am' ? 'ሽያጭ መዝግብ እና ስቶክ ቀንስ' : 'Record Sale & Deduct Stock'}
            </button>
          </div>
          <p class="form-feedback" id="sms-parse-error" role="alert" style="margin-top:8px;"></p>
        </div>

        <!-- TAB 2: Scan Receipt QR Fraud Check -->
        <div id="panel-qr-verify" style="display:${activeTab === 'qr' ? 'block' : 'none'};">
          <div class="verify-mode-bar">
            <button class="btn-scan-cam verify-qr-btn" id="btn-scan-receipt-qr" type="button">${scanQrLabel}</button>
            <button class="button outline verify-paste-btn" id="btn-paste-clipboard-sms" type="button">${pasteSmsLabel}</button>
          </div>

          <form id="verify-digital-form" novalidate>
            <div class="field">
              <label for="receipt-text-input">${esc(t().receiptTextLabel)}</label>
              <textarea id="receipt-text-input" rows="3" placeholder="https://apps.cbe.com.et:100/?id=FT... or SMS text" style="width:100%; border:1px solid #cce0d2; border-radius:12px; padding:10px 12px; font-size:12px; font-family:inherit; resize:vertical;">${esc(activeTab === 'qr' ? initialText : '')}</textarea>
            </div>

            <div class="field" style="margin-top:8px;">
              <label for="verify-expected-amount">${expectedAmtLbl}</label>
              <input id="verify-expected-amount" type="number" step="0.01" min="0" value="${expectedAmountEtb && expectedAmountEtb > 0 ? expectedAmountEtb : ''}" placeholder="0.00" style="width:100%; height:40px; border:1px solid #cce0d2; border-radius:10px; padding:0 12px; font-size:13px;">
            </div>

            <div id="parsed-preview-box" class="parsed-preview-box" style="display:none;"></div>

            <div id="verify-verdict-banner" class="verify-verdict-banner" style="display:none;" role="alert"></div>
            <div id="verify-feedback" class="form-feedback" style="min-height:20px; font-size:11px; margin-bottom:12px;"></div>

            <button class="btn btn-primary" id="btn-submit-verify" type="submit" style="width:100%; min-height:46px; font-size:13px; font-weight:800; background:var(--green-dark); color:#fff; border:none; border-radius:12px; cursor:pointer;">
              ${esc(t().verifyAction)}
            </button>
          </form>
        </div>
      </div>
    </div>
  `;

  document.body.insertAdjacentHTML('beforeend', drawerHtml);
  const backdrop = document.querySelector<HTMLDivElement>('#verify-drawer-backdrop');
  const closeBtn = document.querySelector<HTMLButtonElement>('#verify-drawer-close');
  const tabBtnSms = document.querySelector<HTMLButtonElement>('#tab-btn-sms');
  const tabBtnQr = document.querySelector<HTMLButtonElement>('#tab-btn-qr');
  const panelSms = document.querySelector<HTMLElement>('#panel-sms-sync');
  const panelQr = document.querySelector<HTMLElement>('#panel-qr-verify');

  const closeDrawer = () => backdrop?.remove();
  closeBtn?.addEventListener('click', closeDrawer);
  backdrop?.addEventListener('click', (e) => { if (e.target === backdrop) closeDrawer(); });

  const switchTab = (tab: 'sms' | 'qr') => {
    activeTab = tab;
    tabBtnSms?.classList.toggle('active', tab === 'sms');
    tabBtnQr?.classList.toggle('active', tab === 'qr');
    if (panelSms) panelSms.style.display = tab === 'sms' ? 'block' : 'none';
    if (panelQr) panelQr.style.display = tab === 'qr' ? 'block' : 'none';
  };
  tabBtnSms?.addEventListener('click', () => switchTab('sms'));
  tabBtnQr?.addEventListener('click', () => switchTab('qr'));

  // -------------------------------------------------------------------------
  // TAB 1 LOGIC: Sync Bank SMS -> Select Sold Products
  // -------------------------------------------------------------------------
  const smsInput = document.querySelector<HTMLTextAreaElement>('#sms-sale-input');
  const smsBanner = document.querySelector<HTMLElement>('#sms-parsed-banner');
  const smsProdSection = document.querySelector<HTMLElement>('#sms-product-section');
  const smsSuggestionsEl = document.querySelector<HTMLElement>('#sms-suggestions-container');
  const smsProdSelect = document.querySelector<HTMLSelectElement>('#sms-product-select');
  const smsAllocList = document.querySelector<HTMLElement>('#sms-alloc-list');
  const smsAllocDiff = document.querySelector<HTMLElement>('#sms-alloc-diff');
  const smsSaleFb = document.querySelector<HTMLElement>('#sms-sale-feedback');
  const smsParseErr = document.querySelector<HTMLElement>('#sms-parse-error');
  const smsRecordBtn = document.querySelector<HTMLButtonElement>('#btn-sms-record-sale');

  let cachedCatalog: OfflineProduct[] = [];
  searchProducts('', 300).then((prods) => {
    cachedCatalog = prods;
    if (smsProdSelect) {
      smsProdSelect.innerHTML = `<option value="">-- ${state.lang === 'am' ? 'ዕቃ ይምረጡ' : 'Add product from catalog'} --</option>`
        + prods.map((p) => `<option value="${esc(p.id)}">${esc(p.name)} (${money(p.retailPriceEtb)} · ${p.quantityOnHand} left)</option>`).join('');
    }
  }).catch(() => {});

  const renderSmsAllocations = () => {
    if (!smsAllocList || !smsAllocDiff) return;
    smsAllocList.innerHTML = smsCart.map((line) => `
      <div class="sms-alloc-row">
        <div>
          <h4>${esc(line.product.name)}</h4>
          <small>${money(line.product.retailPriceEtb)} × ${line.quantity} = <strong>${money(line.product.retailPriceEtb * line.quantity)}</strong></small>
        </div>
        <div class="pos-qty-stepper">
          <button type="button" data-sms-dec="${esc(line.product.id)}">-</button>
          <span>${line.quantity}</span>
          <button type="button" data-sms-inc="${esc(line.product.id)}">+</button>
        </div>
      </div>
    `).join('');

    smsAllocList.querySelectorAll<HTMLButtonElement>('[data-sms-dec]').forEach((b) => {
      b.addEventListener('click', () => {
        const id = b.dataset.smsDec;
        const idx = smsCart.findIndex((x) => x.product.id === id);
        if (idx >= 0) {
          if (smsCart[idx].quantity > 1) smsCart[idx].quantity -= 1;
          else smsCart.splice(idx, 1);
          renderSmsAllocations();
        }
      });
    });
    smsAllocList.querySelectorAll<HTMLButtonElement>('[data-sms-inc]').forEach((b) => {
      b.addEventListener('click', () => {
        const id = b.dataset.smsInc;
        const item = smsCart.find((x) => x.product.id === id);
        if (item) {
          item.quantity += 1;
          renderSmsAllocations();
        }
      });
    });

    const allocatedSantim = smsCart.reduce((acc, l) => acc + l.product.retailPriceSantim * l.quantity, 0);
    const targetSantim = Math.round(smsAmountEtb * 100);
    const remSantim = targetSantim - allocatedSantim;
    const balanced = smsCart.length > 0 && Math.abs(remSantim) <= 1 && !smsAlreadyRecorded;
    smsAllocDiff.className = `tender-diff-badge${balanced ? ' balanced' : ''}`;
    smsAllocDiff.innerHTML = balanced
      ? `<span>✅ ${state.lang === 'am' ? 'ትክክለኛ ምደባ' : 'Exact Match Ready'}</span><strong>${money(smsAmountEtb)}</strong>`
      : `<span>${state.lang === 'am' ? 'ለመመደብ የቀረ' : 'Remaining to allocate'}</span><strong>${money(remSantim / 100)}</strong>`;
    if (smsRecordBtn) smsRecordBtn.disabled = !balanced;
  };

  const runSmsPreview = async () => {
    const raw = (smsInput?.value || '').trim();
    if (!raw) return;
    if (smsParseErr) smsParseErr.textContent = '';
    if (smsSaleFb) smsSaleFb.textContent = '';
    try {
      let amountEtb = 0;
      let method = 'telebirr';
      let referenceCode = '';
      let alreadyRecorded = false;
      let alreadyAt: string | null = null;
      let suggestions: Array<{ productId: string; sku: string; name: string; quantity: number; unitPriceEtb: number; totalEtb: number; onHand: number }> = [];

      if (navigator.onLine) {
        const prev = await api.posSmsSalePreview(raw);
        amountEtb = prev.amountEtb;
        method = prev.method;
        referenceCode = prev.referenceCode;
        alreadyRecorded = prev.alreadyRecorded;
        alreadyAt = prev.alreadyRecordedAt;
        suggestions = prev.suggestions;
      } else {
        // Offline SMS regex fallback
        const amtM = raw.match(/(?:ETB|Birr|ብር)\s*([\d,]+(?:\.\d{1,2})?)/i) || raw.match(/([\d,]+(?:\.\d{1,2})?)\s*(?:ETB|Birr|ብር)/i);
        const refM = raw.match(/(?:Transaction\s+(?:number|ID|no)|Txn\s*ID|Ref\s*No|ትራንዛክሽን)\s*[:.]?\s*([A-Za-z0-9_-]+)/i) || raw.match(/\b((?:TB|FT)[A-Za-z0-9]{4,})\b/i);
        if (!amtM || !refM) throw new Error('Could not parse ETB amount or reference offline.');
        amountEtb = Number(amtM[1].replace(/,/g, ''));
        referenceCode = refM[1].toUpperCase();
        method = /cbe|ንግድ ባንክ|^FT/i.test(raw) || referenceCode.startsWith('FT') ? 'cbe_birr' : 'telebirr';
        const targetSantim = Math.round(amountEtb * 100);
        suggestions = cachedCatalog
          .filter((p) => p.retailPriceSantim > 0 && targetSantim % p.retailPriceSantim === 0)
          .map((p) => ({
            productId: p.id,
            sku: p.sku,
            name: p.name,
            quantity: targetSantim / p.retailPriceSantim,
            unitPriceEtb: p.retailPriceEtb,
            totalEtb: amountEtb,
            onHand: p.quantityOnHand,
          }));
      }

      smsAmountEtb = amountEtb;
      smsMethod = method;
      smsReference = referenceCode;
      smsAlreadyRecorded = alreadyRecorded;

      if (smsBanner) {
        smsBanner.style.display = 'block';
        smsBanner.className = `sms-parsed-banner${alreadyRecorded ? ' duplicate' : ''}`;
        const labelProv = method === 'cbe_birr' ? 'CBE Birr' : 'Telebirr';
        smsBanner.innerHTML = alreadyRecorded
          ? `🚨 <strong>DUPLICATE SMS (${esc(referenceCode)})</strong> — Already recorded${alreadyAt ? ` on ${esc(alreadyAt.slice(0, 16).replace('T', ' '))}` : ''}. DO NOT DOUBLE-BOOK.`
          : `✅ <strong>${money(amountEtb)} Received via ${labelProv}</strong> — Ref <code>${esc(referenceCode)}</code>`;
      }

      if (smsProdSection) smsProdSection.style.display = 'block';
      if (smsSuggestionsEl) {
        smsSuggestionsEl.innerHTML = suggestions.map((s) => `
          <button type="button" class="sms-suggestion-chip" data-sugg-id="${esc(s.productId)}" data-sugg-qty="${s.quantity}">
            Tap: ${s.quantity} × ${esc(s.name)} = ${money(s.totalEtb)}
          </button>
        `).join('');
        smsSuggestionsEl.querySelectorAll<HTMLButtonElement>('[data-sugg-id]').forEach((chip) => {
          chip.addEventListener('click', () => {
            const pid = chip.dataset.suggId || '';
            const qty = Number(chip.dataset.suggQty || 1);
            const found = cachedCatalog.find((p) => p.id === pid);
            if (found) {
              smsCart = [{ product: found, quantity: qty }];
              renderSmsAllocations();
            }
          });
        });
      }
      renderSmsAllocations();
    } catch (err) {
      if (smsParseErr) smsParseErr.textContent = message(err);
    }
  };

  document.querySelector('#btn-sms-paste-clip')?.addEventListener('click', async () => {
    try {
      if (navigator.clipboard?.readText) {
        const txt = await navigator.clipboard.readText();
        if (txt && smsInput) {
          smsInput.value = txt.trim();
          await runSmsPreview();
          return;
        }
      }
      smsInput?.focus();
    } catch {
      smsInput?.focus();
    }
  });
  document.querySelector('#btn-sms-parse-now')?.addEventListener('click', () => { void runSmsPreview(); });
  const sampleTelebirrSms =
    'Dear Merchant, You have received ETB 450.00 from Abebe Bikila (251911000123) on 29/11/2026. '
    + 'Your Telebirr account balance is ETB 12,450.00. Transaction number TB94X81K2M.';
  const sampleCbeSms =
    'Dear Customer, your Account 1000***45 has been credited with ETB 1,200.00 '
    + 'from Selamawit Tadesse on 29-11-2026. Ref No FT26333K9L1P.';
  document.querySelector('#btn-sample-telebirr-sms')?.addEventListener('click', () => {
    if (smsInput) smsInput.value = sampleTelebirrSms;
    void runSmsPreview();
  });
  document.querySelector('#btn-sample-cbe-sms')?.addEventListener('click', () => {
    if (smsInput) smsInput.value = sampleCbeSms;
    void runSmsPreview();
  });
  if (activeTab === 'sms' && initialText) { void runSmsPreview(); }

  smsProdSelect?.addEventListener('change', () => {
    const pid = smsProdSelect.value;
    if (!pid) return;
    const prod = cachedCatalog.find((p) => p.id === pid);
    if (prod) {
      const existing = smsCart.find((x) => x.product.id === pid);
      if (existing) existing.quantity += 1;
      else smsCart.push({ product: prod, quantity: 1 });
      renderSmsAllocations();
    }
    smsProdSelect.value = '';
  });

  document.querySelector('#sms-scan-product-btn')?.addEventListener('click', () => {
    openCameraBarcodeScanner(async (code) => {
      const localProd = await findProductByCode(code);
      if (localProd) {
        const existing = smsCart.find((x) => x.product.id === localProd.id);
        if (existing) existing.quantity += 1;
        else smsCart.push({ product: localProd, quantity: 1 });
        renderSmsAllocations();
      }
    }, { mode: 'product' });
  });

  smsRecordBtn?.addEventListener('click', async () => {
    if (!smsCart.length || !smsReference || smsAmountEtb <= 0) return;
    smsRecordBtn.disabled = true;
    if (smsSaleFb) smsSaleFb.textContent = '';

    const idempotencyKey = (typeof crypto !== 'undefined' && crypto.randomUUID)
      ? crypto.randomUUID()
      : 'smspos-' + Date.now() + '-' + Math.random().toString(36).slice(2, 9);

    const payload: POSCheckoutInput = {
      idempotencyKey,
      items: smsCart.map((l) => ({ productId: l.product.id, quantity: l.quantity })),
      tenders: [{ paymentMethod: smsMethod, amount: smsAmountEtb, reference: smsReference }],
    };

    try {
      let invId = '';
      let invNum = `POS-OFFLINE-${idempotencyKey.slice(0, 6).toUpperCase()}`;
      let isOfflineGen = true;
      let finalReceipt: BilingualReceipt | null = null;
      if (navigator.onLine) {
        const res = await api.posCheckout(payload);
        invId = res.invoiceId;
        invNum = res.invoiceNumber;
        isOfflineGen = false;
        try {
          const dto = await api.getPosReceipt(res.invoiceId);
          finalReceipt = posReceiptFromApi(dto, idempotencyKey);
        } catch {
          finalReceipt = null;
        }
      } else {
        await addOutboxItem({
          actionType: 'pos.checkout',
          endpoint: '/api/v1/pos/checkout',
          method: 'POST',
          payload,
          idempotencyKey,
          description: `SMS Sale ${smsReference}: ${money(smsAmountEtb)}`,
        });
        await updateSyncPillUI();
      }

      for (const l of smsCart) {
        await deductLocalStock(l.product.id, l.quantity);
      }

      const receipt: BilingualReceipt = finalReceipt ?? buildPosReceiptOffline({
        idempotencyKey,
        invoiceId: invId || null,
        receiptNumber: invNum,
        shopName: state.user?.tenantName || 'Daily Close',
        customerId: null,
        customerName: 'Walk-in Retail Customer',
        customerPhone: null,
        items: smsCart.map((l) => ({
          productId: l.product.id,
          sku: l.product.sku,
          name: l.product.name,
          quantity: l.quantity,
          uom: 'unit',
          unitPriceSantim: l.product.retailPriceSantim,
        })),
        tenders: [{
          paymentMethod: smsMethod,
          amountSantim: etbToSantimExact(smsAmountEtb),
          reference: smsReference,
        }],
        customerOpenBalanceAfterSantim: 0,
        isOfflineGenerated: isOfflineGen,
      });
      await saveRecentReceipt(receipt).catch(() => {});
      closeDrawer();
      render();
      openReceiptModal(receipt);
    } catch (err) {
      if (smsSaleFb) {
        smsSaleFb.style.color = '#9b3d32';
        smsSaleFb.textContent = message(err);
      }
      smsRecordBtn.disabled = false;
    }
  });

  // -------------------------------------------------------------------------
  // TAB 2 LOGIC: Scan Receipt QR Fraud Check
  // -------------------------------------------------------------------------
  const scanQrBtn = document.querySelector<HTMLButtonElement>('#btn-scan-receipt-qr');
  const pasteClipBtn = document.querySelector<HTMLButtonElement>('#btn-paste-clipboard-sms');
  const textarea = document.querySelector<HTMLTextAreaElement>('#receipt-text-input');
  const expectedInput = document.querySelector<HTMLInputElement>('#verify-expected-amount');
  const previewBox = document.querySelector<HTMLDivElement>('#parsed-preview-box');
  const verdictBanner = document.querySelector<HTMLDivElement>('#verify-verdict-banner');
  const form = document.querySelector<HTMLFormElement>('#verify-digital-form');
  const submitBtn = document.querySelector<HTMLButtonElement>('#btn-submit-verify');
  const feedback = document.querySelector<HTMLDivElement>('#verify-feedback');

  const updatePreview = () => {
    const txt = (textarea?.value || '').trim();
    if (!previewBox) return;
    if (txt.length < 4) {
      previewBox.style.display = 'none';
      return;
    }
    const isTele = /telebirr|ቴሌብር|ethiotelecom\.et|\bTB/i.test(txt);
    const isCbe = /cbe|ንግድ ባንክ|cbe\.com\.et|\bFT/i.test(txt);
    const provider = isTele ? 'Telebirr' : isCbe ? 'CBE Birr' : 'Digital';
    const amtMatch = txt.match(/(?:ETB|Birr|ብር)\s*([\d,]+(?:\.\d{1,2})?)/i) || txt.match(/([\d,]+(?:\.\d{1,2})?)\s*(?:ETB|Birr|ብር)/i);
    const refMatch = txt.match(/(?:Transaction\s+(?:number|ID|no)|Txn\s*ID|Txn\s*no|Txn\s*#|Ref\s*No|Reference\s*No|ትራንዛክሽን|የሂሳብ\s+ቁጥር(?:\/ትራንዛክሽን)?)\s*[:.]?\s*([A-Za-z0-9_-]+)/i)
      || txt.match(/[?&](?:id|trx|ref)=([A-Za-z0-9_-]+)/i)
      || txt.match(/\/receipt\/([A-Za-z0-9_-]+)/i)
      || txt.match(/\b((?:TB|FT)[A-Za-z0-9]{4,})\b/i);

    previewBox.style.display = 'flex';
    previewBox.innerHTML = `
      <span>Provider: <strong>${provider}</strong></span>
      ${amtMatch ? `<span>Amount: <strong>${amtMatch[1]} ETB</strong></span>` : ''}
      ${refMatch ? `<span>Ref: <strong>${refMatch[1].toUpperCase()}</strong></span>` : ''}
    `;
  };

  if (activeTab === 'qr' && initialText) updatePreview();
  textarea?.addEventListener('input', updatePreview);

  scanQrBtn?.addEventListener('click', () => {
    openCameraBarcodeScanner((scannedVal) => {
      if (textarea) {
        textarea.value = scannedVal;
        updatePreview();
        textarea.focus();
      }
    }, { mode: 'receipt_qr' });
  });

  pasteClipBtn?.addEventListener('click', async () => {
    try {
      if (navigator.clipboard && navigator.clipboard.readText) {
        const clipText = await navigator.clipboard.readText();
        if (clipText && textarea) {
          textarea.value = clipText.trim();
          updatePreview();
          if (feedback) feedback.textContent = '';
          return;
        }
      }
      textarea?.focus();
    } catch {
      textarea?.focus();
    }
  });

  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const raw = (textarea?.value || '').trim();
    if (!raw) {
      if (feedback) feedback.textContent = state.lang === 'am' ? 'እባክዎ የደረሰኝ ጽሑፍ ወይም ማመሳከሪያ ቁጥር ያስገቡ።' : 'Please paste receipt SMS or scan QR.';
      return;
    }

    if (submitBtn) submitBtn.disabled = true;
    if (feedback) feedback.textContent = '';
    if (verdictBanner) verdictBanner.style.display = 'none';

    const expVal = Number(expectedInput?.value || 0);
    const payload: DigitalVerifyInput = {
      receiptTextOrReference: raw,
      paymentLineId,
      expectedAmountEtb: expVal > 0 ? expVal : expectedAmountEtb,
    };

    try {
      if (!navigator.onLine) {
        const idempotencyKey = (typeof crypto !== 'undefined' && crypto.randomUUID) ? crypto.randomUUID() : 'verify-' + Date.now() + '-' + Math.random().toString(36).slice(2, 9);
        await addOutboxItem({
          actionType: 'payment.verify',
          endpoint: '/api/v1/payments/verify-digital',
          method: 'POST',
          payload,
          idempotencyKey,
          description: `Verify: ${raw.slice(0, 30)}`,
        });
        await updateSyncPillUI();
        if (feedback) {
          feedback.style.color = 'var(--green-dark)';
          feedback.textContent = t().offlineSaved;
        }
        window.setTimeout(() => {
          closeDrawer();
          render();
        }, 1000);
        return;
      }

      const res = await api.verifyDigitalReceipt(payload) as Awaited<ReturnType<typeof api.verifyDigitalReceipt>> & { verificationSource?: string; warning?: string | null };
      if (verdictBanner) {
        const src = res.verificationSource || (res.evidenceLevel === 'L4' ? 'UNVERIFIED_PENDING' : 'VERIFIED_SMS_SLIP');
        const isPending = src === 'UNVERIFIED_PENDING' || res.evidenceLevel === 'L4';
        const isPortal = src === 'VERIFIED_BANK_PORTAL';
        verdictBanner.className = `verify-verdict-banner ${isPending ? 'pending' : (isPortal ? 'verified' : 'sms-verified')}`;
        verdictBanner.style.display = 'block';
        const headline = isPending
          ? '⚠️ UNVERIFIED PENDING (L4)'
          : (isPortal ? '✅ VERIFIED BANK PORTAL (L2)' : '✅ VERIFIED SMS SLIP (L2)');
        verdictBanner.innerHTML = `
          <strong>${headline}</strong>
          <p>${esc(res.provider.toUpperCase())} · Ref <code>${esc(res.reference)}</code> · <strong>${money(res.amountEtb)}</strong></p>
          ${res.warning ? `<p style="margin-top:4px;font-weight:700;">${esc(res.warning)}</p>` : ''}
          ${res.payerName ? `<small>${esc(res.payerName)} · ${esc(res.verifiedAt.slice(0, 16).replace('T', ' '))}</small>` : `<small>${esc(res.verifiedAt.slice(0, 16).replace('T', ' '))}</small>`}
        `;
      }
      if (submitBtn) submitBtn.disabled = false;
      if (state.route === '/review') {
        renderReview();
      }
    } catch (err) {
      const errMsg = message(err);
      const isDuplicate = /already been verified|duplicate|409/i.test(errMsg);
      if (verdictBanner) {
        verdictBanner.className = 'verify-verdict-banner fraud';
        verdictBanner.style.display = 'block';
        verdictBanner.innerHTML = isDuplicate
          ? `<strong>🚨 DUPLICATE / FAKE ALERT — 409</strong><p>${esc(errMsg)}</p>`
          : `<strong>⚠️ VERIFICATION FAILED</strong><p>${esc(errMsg)}</p>`;
      } else if (feedback) {
        feedback.style.color = '#9b3d32';
        feedback.textContent = errMsg;
      }
      if (submitBtn) submitBtn.disabled = false;
    }
  });
}

function attachRepaymentListeners() {
  document.querySelectorAll<HTMLElement>('[data-repay-shop]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const shopId = btn.dataset.repayShop || '';
      const shopName = btn.dataset.shopName || '';
      const owed = Number(btn.dataset.shopOwed || 0);
      if (shopId) {
        openRepaymentDrawer(shopId, shopName, owed);
      }
    });
  });
}

// ---------------------------------------------------------------------------
// App views
// ---------------------------------------------------------------------------
let posDefaultToCredit = false;

function openCreateCustomerDrawer(onCreated?: (shop: Shop) => void) {
  document.querySelector('#create-customer-backdrop')?.remove();
  const title = state.lang === 'am' ? 'አዲስ ደንበኛ መዝግብ' : 'New Customer / አዲስ ደንበኛ';
  const nameLbl = state.lang === 'am' ? 'የሱቅ / የደንበኛ ስም' : 'Shop / Customer Name';
  const phoneLbl = state.lang === 'am' ? 'ስልክ ቁጥር (09... / 07...)' : 'Ethiopian Phone (09... / 07...)';
  const limitLbl = state.lang === 'am' ? 'የብድር ገደብ (ETB - አማራጭ)' : 'Credit Limit (ETB, optional)';
  const saveLbl = state.lang === 'am' ? 'ደንበኛ መዝግብ' : 'Save Customer';

  document.body.insertAdjacentHTML(
    'beforeend',
    `
    <div class="drawer-backdrop" id="create-customer-backdrop">
      <div class="drawer" role="dialog" aria-modal="true">
        <div class="drawer-header">
          <div>
            <span class="eyebrow">${esc(t().brand)}</span>
            <h3>${title}</h3>
          </div>
          <button class="drawer-close" id="create-customer-close" type="button" aria-label="Close">✕</button>
        </div>
        <form id="create-customer-form" novalidate>
          <div class="field">
            <label for="cust-name">${nameLbl}</label>
            <input id="cust-name" type="text" required placeholder="e.g. Bole Mini Market" style="width:100%;height:44px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;">
          </div>
          <div class="field" style="margin-top:10px;">
            <label for="cust-phone">${phoneLbl}</label>
            <input id="cust-phone" type="tel" inputmode="tel" placeholder="0911223344" style="width:100%;height:44px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;">
          </div>
          <div class="field" style="margin-top:10px;">
            <label for="cust-limit">${limitLbl}</label>
            <input id="cust-limit" type="number" step="0.01" min="0" placeholder="0.00" style="width:100%;height:44px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;">
          </div>
          <p class="form-feedback" id="create-customer-feedback" role="alert"></p>
          <button class="button primary full" id="create-customer-submit" type="submit" style="margin-top:10px;">${saveLbl}</button>
        </form>
      </div>
    </div>
  `
  );

  const backdrop = document.querySelector<HTMLElement>('#create-customer-backdrop');
  const close = () => backdrop?.remove();
  document.querySelector('#create-customer-close')?.addEventListener('click', close);
  backdrop?.addEventListener('click', (e) => { if (e.target === backdrop) close(); });

  const nameInput = document.querySelector<HTMLInputElement>('#cust-name');
  nameInput?.focus();

  document.querySelector<HTMLFormElement>('#create-customer-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const name = (nameInput?.value || '').trim();
    const phone = (document.querySelector<HTMLInputElement>('#cust-phone')?.value || '').trim();
    const limitVal = Number(document.querySelector<HTMLInputElement>('#cust-limit')?.value || 0);
    const fb = document.querySelector<HTMLElement>('#create-customer-feedback');
    const btn = document.querySelector<HTMLButtonElement>('#create-customer-submit');
    if (!name) {
      if (fb) fb.textContent = state.lang === 'am' ? 'የደንበኛ ስም ያስገቡ።' : 'Customer name is required.';
      return;
    }
    if (btn) btn.disabled = true;
    if (fb) fb.textContent = '';
    try {
      const created = await api.createRetailer({
        name,
        phone: phone || undefined,
        creditLimitEtb: limitVal > 0 ? limitVal : undefined,
      });
      await saveCustomers([{
        id: created.id,
        name: created.name,
        phone: created.phone,
        openBalanceSantim: 0,
        openBalanceEtb: 0,
        updatedAt: new Date().toISOString(),
      }]);
      const shopObj: Shop = {
        id: created.id,
        name: created.name,
        phone: created.phone || '',
        telegram: '',
        owed: 0,
        overdueDays: 0,
        lastSale: 'just now',
      };
      state.shops = [shopObj, ...state.shops];
      close();
      if (onCreated) onCreated(shopObj);
    } catch (err) {
      if (fb) fb.textContent = message(err);
      if (btn) btn.disabled = false;
    }
  });
}

function openCreateProductDrawer() {
  document.querySelector('#create-product-backdrop')?.remove();
  const title = state.lang === 'am' ? 'አዲስ ዕቃ መዝግብ' : 'New Product / አዲስ ዕቃ';
  const saveLbl = state.lang === 'am' ? 'ዕቃ መዝግብ' : 'Save Product';

  document.body.insertAdjacentHTML(
    'beforeend',
    `
    <div class="drawer-backdrop" id="create-product-backdrop">
      <div class="drawer" role="dialog" aria-modal="true">
        <div class="drawer-header">
          <div>
            <span class="eyebrow">${esc(t().inventoryKicker)}</span>
            <h3>${title}</h3>
          </div>
          <button class="drawer-close" id="create-product-close" type="button" aria-label="Close">✕</button>
        </div>
        <form id="create-product-form" novalidate>
          <div class="field">
            <label for="prod-name">${state.lang === 'am' ? 'የዕቃ ስም' : 'Product Name'}</label>
            <input id="prod-name" type="text" required placeholder="e.g. Teff Flour 25kg" style="width:100%;height:44px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;">
          </div>
          <div class="field" style="margin-top:10px;">
            <label for="prod-code">${state.lang === 'am' ? 'SKU / ባርኮድ' : 'SKU / Barcode'}</label>
            <div style="display:flex;gap:8px;">
              <input id="prod-code" type="text" required placeholder="e.g. 600100100099" style="flex:1;min-width:0;height:44px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;">
              <button id="prod-scan-btn" class="btn-scan-cam" type="button" style="height:44px;">📷</button>
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px;">
            <div class="field">
              <label for="prod-sell">${state.lang === 'am' ? 'መሸጫ ዋጋ (ETB)' : 'Retail Price (ETB)'}</label>
              <input id="prod-sell" type="number" step="0.01" min="0.01" required placeholder="0.00" style="width:100%;height:44px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;">
            </div>
            <div class="field">
              <label for="prod-cost">${state.lang === 'am' ? 'መግዣ ዋጋ (ETB)' : 'Cost Price (ETB)'}</label>
              <input id="prod-cost" type="number" step="0.01" min="0" value="0" placeholder="0.00" style="width:100%;height:44px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;">
            </div>
          </div>
          <div class="field" style="margin-top:10px;">
            <label for="prod-qty">${state.lang === 'am' ? 'የመጀመሪያ ብዛት' : 'Initial Stock Qty'}</label>
            <input id="prod-qty" type="number" step="1" min="0" value="0" style="width:100%;height:44px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;">
          </div>
          <p class="form-feedback" id="create-product-feedback" role="alert"></p>
          <button class="button primary full" id="create-product-submit" type="submit" style="margin-top:10px;">${saveLbl}</button>
        </form>
      </div>
    </div>
  `
  );

  const backdrop = document.querySelector<HTMLElement>('#create-product-backdrop');
  const close = () => backdrop?.remove();
  document.querySelector('#create-product-close')?.addEventListener('click', close);
  backdrop?.addEventListener('click', (e) => { if (e.target === backdrop) close(); });

  const codeInput = document.querySelector<HTMLInputElement>('#prod-code');
  document.querySelector('#prod-scan-btn')?.addEventListener('click', () => {
    openCameraBarcodeScanner((scanned) => {
      if (codeInput) codeInput.value = scanned;
    });
  });

  document.querySelector<HTMLFormElement>('#create-product-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const name = (document.querySelector<HTMLInputElement>('#prod-name')?.value || '').trim();
    const code = (codeInput?.value || '').trim();
    const sellEtb = Number(document.querySelector<HTMLInputElement>('#prod-sell')?.value || 0);
    const costEtb = Number(document.querySelector<HTMLInputElement>('#prod-cost')?.value || 0);
    const initQty = Math.max(0, Math.floor(Number(document.querySelector<HTMLInputElement>('#prod-qty')?.value || 0)));
    const fb = document.querySelector<HTMLElement>('#create-product-feedback');
    const btn = document.querySelector<HTMLButtonElement>('#create-product-submit');

    if (!name || !code || sellEtb <= 0) {
      if (fb) fb.textContent = state.lang === 'am' ? 'ስም፣ ባርኮድ/SKU እና መሸጫ ዋጋ ያስገቡ።' : 'Name, SKU/Barcode, and Retail Price are required.';
      return;
    }
    if (btn) btn.disabled = true;
    if (fb) fb.textContent = '';

    const sellSantim = Math.round(sellEtb * 100);
    const costSantim = Math.round(Math.max(0, costEtb) * 100);
    try {
      const created = await api.createProduct({
        sku: code,
        barcode: code,
        name,
        selling_price_santim: sellSantim,
        cost_price_santim: costSantim,
        initial_stock: initQty,
      });
      await saveProducts([{
        id: created.id,
        sku: created.sku,
        barcode: created.barcode || code,
        name: created.name,
        retailPriceSantim: created.selling_price_santim,
        retailPriceEtb: created.selling_price_santim / 100,
        costPriceSantim: created.cost_price_santim,
        quantityOnHand: created.total_on_hand,
        minStockLevel: 0,
        updatedAt: new Date().toISOString(),
      }]);
      close();
      renderInventory();
    } catch (err) {
      if (fb) fb.textContent = message(err);
      if (btn) btn.disabled = false;
    }
  });
}

async function seedStarterPackAndRefresh(
  btn: HTMLButtonElement | null,
  feedbackEl: HTMLElement | null,
  onSuccess: () => Promise<void> | void,
) {
  if (!btn) return;
  btn.disabled = true;
  if (feedbackEl) {
    feedbackEl.style.color = '#166534';
    feedbackEl.textContent = state.lang === 'am' ? 'የሙከራ ዕቃዎች በመጫን ላይ...' : 'Loading Sample Shop Pack...';
  }
  try {
    const res = await api.seedStarterPack();
    await syncCatalog();
    if (feedbackEl) {
      feedbackEl.textContent = res.already_populated
        ? (state.lang === 'am' ? 'ሱቅዎ ቀድሞውኑ ዕቃዎች አሉት።' : 'Your catalog already has products.')
        : (state.lang === 'am' ? `✅ ${res.products_created} ዕቃዎች እና ${res.customers_created} ደንበኞች ተጭነዋል።` : `✅ Loaded ${res.products_created} SKUs and ${res.customers_created} sample credit customers.`);
    }
    await onSuccess();
  } catch (err) {
    if (feedbackEl) {
      feedbackEl.style.color = '#9b3d32';
      feedbackEl.textContent = message(err);
    }
    btn.disabled = false;
  }
}

function openCsvImportDrawer(onSuccess: () => Promise<void> | void) {
  document.querySelector('#csv-import-backdrop')?.remove();
  const title = state.lang === 'am' ? 'ዕቃዎችን በCSV ጫን' : 'Import Products CSV / በCSV ጫን';
  document.body.insertAdjacentHTML(
    'beforeend',
    `
    <div class="drawer-backdrop" id="csv-import-backdrop">
      <div class="drawer" role="dialog" aria-modal="true" aria-labelledby="csv-import-title">
        <div class="drawer-header">
          <div>
            <span class="eyebrow">${esc(t().inventoryKicker)}</span>
            <h3 id="csv-import-title">${title}</h3>
          </div>
          <button class="drawer-close" id="csv-import-close" type="button" aria-label="Close">✕</button>
        </div>
        <form id="csv-import-form" novalidate>
          <p style="margin:0 0 10px;font-size:12px;color:#476356;">
            ${state.lang === 'am' ? 'አስፈላጊ አምዶች: sku, name, selling_price_etb (አማራጭ: cost_price_etb, base_uom, barcode)' : 'Required CSV columns: sku, name, selling_price_etb (optional: cost_price_etb, base_uom, barcode, min_stock)'}
          </p>
          <input id="csv-import-file" type="file" accept=".csv,text/csv" required style="width:100%;margin-bottom:12px;">
          <p class="form-feedback" id="csv-import-feedback" role="status" aria-live="polite"></p>
          <button class="button primary full" id="csv-import-submit" type="submit">
            📥 ${state.lang === 'am' ? 'CSV ፋይል ጫን' : 'Upload & Import CSV'}
          </button>
        </form>
      </div>
    </div>
    `
  );
  const backdrop = document.querySelector<HTMLElement>('#csv-import-backdrop');
  const close = () => backdrop?.remove();
  document.querySelector('#csv-import-close')?.addEventListener('click', close);
  backdrop?.addEventListener('click', (e) => { if (e.target === backdrop) close(); });

  document.querySelector<HTMLFormElement>('#csv-import-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const fileInput = document.querySelector<HTMLInputElement>('#csv-import-file');
    const fb = document.querySelector<HTMLElement>('#csv-import-feedback');
    const btn = document.querySelector<HTMLButtonElement>('#csv-import-submit');
    const file = fileInput?.files?.[0];
    if (!file) {
      if (fb) fb.textContent = state.lang === 'am' ? 'እባክዎ CSV ፋይል ይምረጡ።' : 'Please select a CSV file.';
      return;
    }
    if (btn) btn.disabled = true;
    if (fb) {
      fb.style.color = '#166534';
      fb.textContent = state.lang === 'am' ? 'በመጫን ላይ...' : 'Importing CSV...';
    }
    try {
      const res = await api.importProductsCsv(file);
      await syncCatalog();
      if (fb) {
        fb.textContent = `Imported ${res.imported_count} product(s)${res.failed_count ? ` (${res.failed_count} skipped)` : ''}.`;
      }
      window.setTimeout(async () => {
        close();
        await onSuccess();
      }, 650);
    } catch (err) {
      if (fb) {
        fb.style.color = '#9b3d32';
        fb.textContent = message(err);
      }
      if (btn) btn.disabled = false;
    }
  });
}

async function renderToday() {
  loading(t().today, t().todaySub);
  try {
    const isOwner = ['owner', 'admin'].includes((state.user?.role || '').toLowerCase());
    const hasProductsPromise = isOwner
      ? searchProducts('', 1).then((local) => {
          if (local.length > 0) return true;
          if (navigator.onLine && api.isInventoryEnabled()) {
            return api.getInventoryProducts().then((r) => r.products.length > 0).catch(() => false);
          }
          return false;
        }).catch(() => false)
      : Promise.resolve(true);

    const [dashboardRes, recentReceipts, hasProducts] = await Promise.all([
      api.getDashboard(),
      getRecentReceipts(5).catch(() => []),
      hasProductsPromise,
    ]);
    state.dashboard = dashboardRes;
    const dashboard = state.dashboard;
    const topShops = dashboard.topOverdue.slice(0, 5);
    const verifyLabel = state.lang === 'am' ? '📲 SMS ሽያጭ / 💳 QR' : '📲 SMS Sale / 💳 Verify QR';
    const creditSaleLabel = state.lang === 'am' ? '➕ የብድር ሽያጭ' : '➕ Credit Sale';
    const expenseLabel = state.lang === 'am' ? '💸 ወጪ መዝግብ' : '💸 - Expense / ወጪ';
    const starterPackBanner = (isOwner && !hasProducts && api.isInventoryEnabled())
      ? `
        <section class="section-block" style="padding-bottom:0;">
          <div class="starter-empty-card" id="today-starter-pack-card">
            <h3>🛍️ ${state.lang === 'am' ? 'አዲስ ሱቅ ጀምረዋል? በ1 ንካ ይሙሉ' : 'New Shop Setup — Try With Real Sample Data'}</h3>
            <p>${state.lang === 'am' ? '5 የተለመዱ የኢትዮጵያ ሱቅ ዕቃዎችን (ከባርኮድ እና የመጀመሪያ ክምችት ጋር) እና 2 የብድር ደንበኞችን በአንድ ንካ ይጫኑ።' : 'Populate 5 realistic Ethiopian retail SKUs (barcodes, ETB prices & initial stock) and 2 sample credit customers in 1 tap.'}</p>
            <button type="button" class="button primary" id="today-seed-starter-btn">✨ Load Sample Shop Pack / የሙከራ ዕቃዎችን ጫን</button>
            <p class="form-feedback" id="today-starter-feedback" role="status" aria-live="polite" style="margin-top:8px;"></p>
          </div>
        </section>
      `
      : '';
    shell(`<section class="quick-actions-bar three-col">
        <button class="quick-action-btn primary" id="today-dual-sync-btn" type="button">${verifyLabel}</button>
        <button class="quick-action-btn" id="today-credit-sale-btn" type="button">${creditSaleLabel}</button>
        <button class="quick-action-btn warn" id="today-record-expense-btn" type="button">${expenseLabel}</button>
      </section>
      ${starterPackBanner}
      <section class="metrics" aria-label="${esc(t().today)}">${metric(t().totalOwed, dashboard.totalOwed, 'feature')}${metric(t().overdueTotal, dashboard.overdueTotal, 'amber')}${metric(t().paidToday, dashboard.paidToday, 'blue')}</section>
      <section class="section-block"><div class="section-heading"><div><p class="eyebrow">${state.lang === 'en' ? 'NEEDS A FOLLOW-UP' : 'ክትትል የሚስፈልጉ'}</p><h2>${esc(t().topOverdue)}</h2></div><button class="inline-link" type="button" data-route="/overdue">${esc(t().overdue)} ${icon('arrow')}</button></div>
      <div class="shop-list">${topShops.length ? topShops.map((s, i) => shopRow(s, i)).join('') : `<div class="empty-inline">${esc(t().noShops)}</div>`}</div></section>
      ${renderRecentReceiptsSection(recentReceipts)}
      <aside class="trust-note"><span class="trust-symbol">${icon('shield')}</span><p>${esc(t().overviewTip)}</p></aside>`, t().today, t().todaySub);
    document.querySelector<HTMLButtonElement>('#today-seed-starter-btn')?.addEventListener('click', (ev) => {
      void seedStarterPackAndRefresh(
        ev.currentTarget as HTMLButtonElement,
        document.querySelector<HTMLElement>('#today-starter-feedback'),
        () => renderToday(),
      );
    });
    document.querySelector('#today-dual-sync-btn')?.addEventListener('click', () => {
      openDualPaymentSyncDrawer('sms');
    });
    document.querySelector('#today-credit-sale-btn')?.addEventListener('click', () => {
      posDefaultToCredit = true;
      navigate('/pos');
    });
    document.querySelector('#today-record-expense-btn')?.addEventListener('click', () => {
      openRecordExpenseDrawer(() => { renderToday(); });
    });
    attachRepaymentListeners();
    attachRecentReceiptListeners(() => { renderToday(); });
  } catch (error) { showError(message(error), renderToday, t().today); }
}
async function openTeamManagementDrawer() {
  document.querySelector('#team-mgmt-backdrop')?.remove();
  const title = state.lang === 'am' ? 'የሱቅ ሰራተኞች' : 'Team & Staff / ሰራተኞች';
  document.body.insertAdjacentHTML(
    'beforeend',
    `
    <div class="drawer-backdrop" id="team-mgmt-backdrop">
      <div class="drawer" role="dialog" aria-modal="true">
        <div class="drawer-header">
          <div>
            <span class="eyebrow">${esc(t().brand)}</span>
            <h3>${title}</h3>
          </div>
          <button class="drawer-close" id="team-mgmt-close" type="button" aria-label="Close">✕</button>
        </div>
        <div id="team-members-list" style="margin-bottom:14px;">
          <p style="font-size:12px;color:#6a7b73;">Loading staff...</p>
        </div>
        <form id="team-add-form" novalidate style="border-top:1px solid #e1e8e2;padding-top:12px;">
          <p style="margin:0 0 8px;font-size:12px;font-weight:800;color:#142720;">${state.lang === 'am' ? '+ አዲስ ሰራተኛ ጨምር' : '+ Add Staff Member'}</p>
          <div class="field">
            <input id="team-name" type="text" required placeholder="Full Name (e.g. Tigist Alemu)" style="width:100%;height:40px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;margin-bottom:8px;">
          </div>
          <div class="field">
            <input id="team-ident" type="text" required placeholder="Phone (09...) or Email" style="width:100%;height:40px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;margin-bottom:8px;">
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:8px;">
            <input id="team-pwd" type="password" required placeholder="Temp Password (10+)" style="height:40px;border:1px solid #cce0d2;border-radius:10px;padding:0 12px;">
            <select id="team-role" style="height:40px;border:1px solid #cce0d2;border-radius:10px;padding:0 10px;background:#fff;">
              <option value="cashier">Cashier</option>
              <option value="storekeeper">Storekeeper</option>
              <option value="manager">Manager</option>
            </select>
          </div>
          <p class="form-feedback" id="team-form-feedback" role="alert"></p>
          <button class="button primary full" id="team-add-submit" type="submit">${state.lang === 'am' ? 'ሰራተኛ መዝግብ' : 'Add Staff Account'}</button>
        </form>
      </div>
    </div>
  `
  );

  const backdrop = document.querySelector<HTMLElement>('#team-mgmt-backdrop');
  const close = () => backdrop?.remove();
  document.querySelector('#team-mgmt-close')?.addEventListener('click', close);
  backdrop?.addEventListener('click', (e) => { if (e.target === backdrop) close(); });

  const listEl = document.querySelector<HTMLElement>('#team-members-list');
  const loadMembers = async () => {
    if (!listEl) return;
    try {
      const members = await api.getTeamMembers();
      listEl.innerHTML = members.map((m) => `
        <div class="team-member-row">
          <div>
            <h4>${esc(m.displayName)} <span class="provider-pill">${esc(m.role)}</span></h4>
            <small>${esc(m.email || m.phone || '')} · ${m.isActive ? 'Active' : 'Disabled'}</small>
          </div>
          ${
            m.id !== state.user?.id
              ? `<button type="button" class="small-action" data-toggle-member="${esc(m.id)}" data-active="${m.isActive ? '1' : '0'}">${m.isActive ? 'Disable' : 'Enable'}</button>`
              : '<span class="user-badge">You</span>'
          }
        </div>
      `).join('');
      listEl.querySelectorAll<HTMLButtonElement>('[data-toggle-member]').forEach((b) => {
        b.addEventListener('click', async () => {
          const uid = b.dataset.toggleMember || '';
          const currentlyActive = b.dataset.active === '1';
          b.disabled = true;
          try {
            await api.updateTeamMember(uid, { isActive: !currentlyActive });
            await loadMembers();
          } catch {
            b.disabled = false;
          }
        });
      });
    } catch (err) {
      listEl.innerHTML = `<p class="form-feedback">${esc(message(err))}</p>`;
    }
  };
  await loadMembers();

  document.querySelector<HTMLFormElement>('#team-add-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const displayName = (document.querySelector<HTMLInputElement>('#team-name')?.value || '').trim();
    const identifier = (document.querySelector<HTMLInputElement>('#team-ident')?.value || '').trim();
    const password = (document.querySelector<HTMLInputElement>('#team-pwd')?.value || '');
    const role = (document.querySelector<HTMLSelectElement>('#team-role')?.value || 'cashier');
    const fb = document.querySelector<HTMLElement>('#team-form-feedback');
    const btn = document.querySelector<HTMLButtonElement>('#team-add-submit');
    if (!displayName || !identifier || !password) return;
    if (btn) btn.disabled = true;
    if (fb) fb.textContent = '';
    try {
      await api.createTeamMember({ displayName, identifier, password, role });
      (document.querySelector<HTMLFormElement>('#team-add-form'))?.reset();
      await loadMembers();
      if (fb) {
        fb.style.color = 'var(--green-dark)';
        fb.textContent = `${displayName} (${role}) added!`;
      }
      if (btn) btn.disabled = false;
    } catch (err) {
      if (fb) {
        fb.style.color = '#9b3d32';
        fb.textContent = message(err);
      }
      if (btn) btn.disabled = false;
    }
  });
}

async function renderOverdue() {
  loading(t().overdue);
  try {
    state.shops = await api.getOverdueShops();
    const isManager = ['owner', 'manager', 'admin'].includes((state.user?.role || '').toLowerCase());
    const ordered = [...state.shops].sort((a, b) => b.overdueDays - a.overdueDays || b.owed - a.owed);
    const rows = ordered.map((shop, index) => {
      const phone = shop.phone.replace(/[^\d+]/g, '');
      const telegram = shop.telegram.replace(/^@/, '');
      const collectBtn = shop.owed > 0
        ? `<button class="small-action collect" type="button" data-repay-shop="${esc(shop.id)}" data-shop-name="${esc(shop.name)}" data-shop-owed="${shop.owed}"><span>💰</span><span>${esc(t().collectPayment)}</span></button>`
        : '';
      const limitText = shop.creditLimitEtb != null ? `${money(shop.creditLimitEtb)} limit` : 'Unlimited';
      const limitBtn = isManager
        ? `<button class="small-action" type="button" data-limit-shop="${esc(shop.id)}" data-shop-name="${esc(shop.name)}" data-current-limit="${shop.creditLimitEtb ?? ''}">⚙️ ${esc(limitText)}</button>`
        : `<span class="insights-badge">${esc(limitText)}</span>`;
      const shareBtn = `<button class="small-action" type="button" data-share-shop="${esc(shop.id)}" data-shop-name="${esc(shop.name)}" data-shop-phone="${esc(shop.phone)}" data-shop-owed="${shop.owed}">📲 ${state.lang === 'am' ? 'መግለጫ ላክ' : 'Share Link'}</button>`;
      return `<div class="follow-up-card">${shopRow(shop, index, true)}<div class="contact-actions">${collectBtn}${shareBtn}${limitBtn}<a class="small-action" href="tel:${esc(phone)}">${icon('phone')}<span>${esc(t().call)}</span></a><a class="small-action" href="https://t.me/${encodeURIComponent(telegram)}" target="_blank" rel="noopener noreferrer">${icon('send')}<span>${esc(t().telegram)}</span></a></div></div>`;
    }).join('');
    const newCustLbl = state.lang === 'am' ? '+ አዲስ ደንበኛ' : '+ New Customer / አዲስ ደንበኛ';
    shell(`<section class="section-block">
      <div class="quick-actions-bar" style="grid-template-columns:1fr;margin-bottom:12px;">
        <button class="quick-action-btn primary" id="btn-new-customer-overdue" type="button">${newCustLbl}</button>
      </div>
      <div class="intro-card"><span class="eyebrow">${esc(t().overdueKicker)}</span><p>${esc(t().overdueIntro)}</p></div>
      <div class="shop-list">${rows || `<div class="empty-state"><h2>${esc(t().noShops)}</h2></div>`}</div>
    </section>`, t().overdue, t().overdueIntro);
    document.querySelector('#btn-new-customer-overdue')?.addEventListener('click', () => {
      openCreateCustomerDrawer(() => renderOverdue());
    });
    document.querySelectorAll<HTMLButtonElement>('[data-share-shop]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const sid = btn.dataset.shareShop || '';
        const sname = btn.dataset.shopName || 'Customer';
        const sphone = btn.dataset.shopPhone || '';
        const owed = Number(btn.dataset.shopOwed || 0);
        if (!sid) return;
        btn.disabled = true;
        try {
          const res = await api.getRetailerShareLink(sid);
          const pathPrefix = window.location.pathname.startsWith('/app') ? '/app/' : '/';
          const statementUrl = `${window.location.origin}${pathPrefix}#/shop/${encodeURIComponent(res.retailerId)}?sig=${encodeURIComponent(res.sig)}`;
          const msgText = state.lang === 'am'
            ? `${sname} — የብድር ቀሪ ሂሳብ: ${money(owed)}\nለማየት እና ለማረጋገጥ ይህን አገናኝ ይንኩ:\n${statementUrl}`
            : `${sname} — Current balance: ${money(owed)}\nView & confirm your statement (no login needed):\n${statementUrl}`;
          const waUrl = buildWhatsAppShareUrl(msgText, sphone);
          const win = window.open(waUrl, '_blank', 'noopener,noreferrer');
          if (!win) window.location.href = waUrl;
        } catch (err) {
          window.alert(message(err));
        } finally {
          btn.disabled = false;
        }
      });
    });
    document.querySelectorAll<HTMLButtonElement>('[data-limit-shop]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const sid = btn.dataset.limitShop || '';
        const sname = btn.dataset.shopName || 'Customer';
        const cur = btn.dataset.currentLimit || '';
        const raw = window.prompt(`Set Credit Limit (ETB) for ${sname} (leave blank for Unlimited):`, cur);
        if (raw === null) return;
        const trimmed = raw.trim();
        const val = trimmed === '' ? null : Number(trimmed);
        if (val !== null && (!Number.isFinite(val) || val < 0)) return;
        try {
          await api.updateRetailerCreditLimit(sid, val);
          await renderOverdue();
        } catch (err) {
          window.alert(message(err));
        }
      });
    });
    attachRepaymentListeners();
  } catch (error) { showError(message(error), renderOverdue, t().overdue); }
}
async function renderAddSale() {
  loading(t().addSale);
  try {
    if (!state.shops.length) state.shops = await api.getOverdueShops();
    const options = state.shops.map((shop) => `<option value="${esc(shop.id)}">${esc(shop.name)}</option>`).join('');
    shell(`<section class="form-card"><div class="form-intro"><span class="eyebrow">${esc(t().saleKicker)}</span><h2>${esc(t().saleTitle)}</h2><p>${esc(t().saleNote)}</p></div>
      <form id="sale-form" novalidate><label for="shop-select">${esc(t().shop)}</label><select name="shopId" id="shop-select" required><option value="">${esc(t().chooseShop)}</option>${options}</select>
      <label for="sale-amount">${esc(t().amount)}</label><div class="amount-input"><span>ETB</span><input name="amount" id="sale-amount" inputmode="decimal" type="number" min="0.01" step="0.01" placeholder="0.00" required></div>
      <fieldset class="due-field"><legend>${esc(t().due)}</legend><div class="day-pills">${[7, 14, 30].map((day) => `<label class="day-pill"><input type="radio" name="dueInDays" value="${day}" ${day === 14 ? 'checked' : ''}><span>${day} ${esc(t().days)}</span></label>`).join('')}</div></fieldset>
      <p class="form-feedback" id="sale-feedback" role="status" aria-live="polite"></p><button class="button primary full" id="sale-submit" type="submit">${esc(t().saveSale)} ${icon('arrow')}</button></form></section>`, t().addSale, t().saleNote);
    document.querySelector<HTMLFormElement>('#sale-form')?.addEventListener('submit', async (event) => {
      event.preventDefault(); const form = event.currentTarget as HTMLFormElement; const data = new FormData(form);
      const shopId = String(data.get('shopId') || ''); const amount = Number(data.get('amount')); const dueInDays = Number(data.get('dueInDays'));
      const feedback = document.querySelector<HTMLElement>('#sale-feedback'); const submit = document.querySelector<HTMLButtonElement>('#sale-submit');
      if (!shopId || !Number.isFinite(amount) || amount <= 0 || !dueInDays) {
        if (feedback) feedback.textContent = state.lang === 'en' ? 'Choose a shop and enter an amount greater than zero.' : 'ሱቅ ይምረጡ እና ከዜሮ በላይ የሆነ መጠን ያስገቡ።'; return;
      }
      if (submit) submit.disabled = true; if (feedback) feedback.textContent = '';
      try { await api.createSale({ shopId, amount, dueInDays }); if (feedback) feedback.textContent = t().saved; window.setTimeout(() => navigate('/'), 700); }
      catch (error) { if (feedback) feedback.textContent = message(error); if (submit) submit.disabled = false; }
    });
  } catch (error) { showError(message(error), renderAddSale, t().addSale); }
}
async function renderReview() {
  loading(t().review);
  try {
    const [reviews, leakageAudit] = await Promise.all([
      api.getReviewQueue(),
      api.getDigitalLeakageAudit().catch(() => null),
    ]);
    state.reviews = reviews;
    const cards = state.reviews.map(reviewCard).join('');

    const verifyCardTitle = state.lang === 'am' ? 'ክፍያ አረጋግጥ (Telebirr / CBE)' : 'Verify Payment / ክፍያ አረጋግጥ';
    const verifyCardSub = state.lang === 'am'
      ? 'የተጭበረበረ ወይም የተደገመ ደረሰኝ ለመከላከል QR ይቃኙ ወይም የSMS ጽሑፍ ይለጥፉ።'
      : 'Scan customer receipt QR or paste Telebirr / CBE SMS to catch duplicates instantly.';
    const scanQrBtnLbl = state.lang === 'am' ? '📷 የደረሰኝ QR ቃኝ' : '📷 Scan Receipt QR';
    const pasteSmsBtnLbl = state.lang === 'am' ? '📋 SMS / ኮድ አስገባ' : '📋 Paste SMS / Ref';

    const verifyHeroHtml = `
      <div class="verify-action-card">
        <div class="verify-action-head">
          <span class="eyebrow">${esc(t().verifyDigital)}</span>
          <h3>${verifyCardTitle}</h3>
          <p>${verifyCardSub}</p>
        </div>
        <div class="verify-action-buttons">
          <button class="button primary" id="btn-review-scan-qr" type="button">${scanQrBtnLbl}</button>
          <button class="button outline" id="btn-open-generic-verify" type="button">${pasteSmsBtnLbl}</button>
        </div>
      </div>
    `;

    let leakageHtml = '';
    if (leakageAudit && (leakageAudit.totalDigitalVolumeEtb > 0 || leakageAudit.unverifiedCount > 0)) {
      const isHighRisk = leakageAudit.leakageRiskRatePercent > 20;
      const unverifiedItemsHtml = leakageAudit.unverifiedLines.map((item) => `
        <div class="unverified-queue-item">
          <div class="unverified-info">
            <h4>${money(item.amountEtb)} <span class="provider-pill ${esc(item.providerGuess)}">${esc(item.providerGuess)}</span></h4>
            <p>${esc(item.counterpartyName || 'Customer')} · ${esc(item.rawReference || 'Digital Tender')} (${esc(item.valueDate)})</p>
          </div>
          <button class="btn-verify-quick" type="button" data-verify-line-id="${esc(item.paymentLineId)}" data-verify-amount="${item.amountEtb}">
            ${icon('check')} <span>${esc(t().verifyAction)}</span>
          </button>
        </div>
      `).join('');

      leakageHtml = `
        <div class="leakage-card">
          <div class="leakage-header">
            <span class="leakage-title">${icon('shield')} ${esc(t().digitalLeakageAudit)}</span>
            <span class="leakage-rate-pill ${isHighRisk ? 'high' : ''}">${leakageAudit.leakageRiskRatePercent}% ${esc(t().leakageRate)}</span>
          </div>
          <div class="leakage-body">
            <span>${esc(t().unverifiedTransfers)}: <strong>${leakageAudit.unverifiedCount} (${money(leakageAudit.unverifiedDigitalVolumeEtb)})</strong></span>
            <span>${esc(t().verifiedBadge)}: <strong>${money(leakageAudit.verifiedDigitalVolumeEtb)}</strong></span>
          </div>
          ${unverifiedItemsHtml ? `<div style="margin-top:10px;">${unverifiedItemsHtml}</div>` : ''}
        </div>
      `;
    }

    shell(`<section class="section-block">
      ${verifyHeroHtml}
      ${leakageHtml}
      <div class="intro-card"><span class="eyebrow">${esc(t().reviewKicker)}</span><p>${esc(t().reviewIntro)}</p></div>
      <div class="review-list">${cards || `<div class="empty-state"><h2>${esc(t().noMatches)}</h2></div>`}</div>
    </section>`, t().review, t().reviewIntro);

    document.querySelector('#btn-review-scan-qr')?.addEventListener('click', () => {
      openCameraBarcodeScanner((scannedVal) => {
        openDualPaymentSyncDrawer('qr', undefined, undefined, scannedVal);
      }, { mode: 'receipt_qr' });
    });
    document.querySelector('#btn-open-generic-verify')?.addEventListener('click', () => openDualPaymentSyncDrawer('sms'));

    document.querySelectorAll<HTMLButtonElement>('[data-verify-line-id]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const lineId = btn.dataset.verifyLineId;
        const amt = Number(btn.dataset.verifyAmount);
        openVerifyDigitalDrawer(lineId, amt);
      });
    });

    document.querySelectorAll<HTMLButtonElement>('[data-review-action]').forEach((button) => button.addEventListener('click', async () => {
      const id = button.dataset.id || ''; button.disabled = true;
      try {
        if (button.dataset.reviewAction === 'approve') {
          const confirmDiffering = button.dataset.confirmDiffering === 'true';
          await api.approveReview(id, confirmDiffering);
        } else {
          await api.rejectReview(id);
        }
        state.reviews = state.reviews.filter((item) => item.id !== id); renderReview();
      } catch (error) {
        const feedback = document.querySelector<HTMLElement>(`#review-feedback-${CSS.escape(id)}`);
        const msg = message(error);
        if (feedback) feedback.textContent = msg;
        button.disabled = false;
        if (msg.includes('confirm_differing') || msg.includes('Amounts differ')) {
          button.dataset.confirmDiffering = 'true';
          button.textContent = state.lang === 'am' ? 'ልዩነት አረጋግጥ (አጽድቅ)' : 'Confirm Partial Match';
        }
      }
    }));
  } catch (error) { showError(message(error), renderReview, t().review); }
}
function reviewCard(item: ReviewItem) {
  const isVerified = item.verification === 'verified'; const id = esc(item.id);
  const approveBtn = isVerified
    ? `<button class="button primary" type="button" data-review-action="approve" data-id="${id}">${esc(t().approve)}</button>`
    : `<button class="button outline" type="button" disabled title="Receipt photo cannot be confirmed as paid without statement verification (Rule 2)">${esc(t().unverified)}</button>`;
  return `<article class="review-card"><div class="review-card-head"><div class="review-shop"><span class="shop-name">${esc(item.shopName)}</span><span class="shop-meta">${esc(item.submittedAt)} · ${esc(item.source)}</span></div><strong>${esc(money(item.amount))}</strong></div>
    <div class="review-statuses"><span class="status-chip ${isVerified ? 'verified' : 'unverified'}"><i></i>${isVerified ? esc(t().verified) : esc(t().unverified)}</span>${item.receiptPhotoOnFile ? `<span class="receipt-note">${icon('shield')}<span>${esc(t().receipt)}</span></span>` : ''}</div>
    <p class="form-feedback" id="review-feedback-${id}" role="status" aria-live="polite"></p><div class="review-actions"><button class="button quiet" type="button" data-review-action="reject" data-id="${id}">${esc(t().reject)}</button>${approveBtn}</div></article>`;
}
function shopRouteContext(): { token: string; sig: string | null } {
  const [pathPart, queryPart = ''] = state.route.split('?');
  const segments = pathPart.split('/');
  let token = segments[2] || '';
  try {
    token = decodeURIComponent(token);
  } catch {
    token = segments[2] || '';
  }
  const hashParams = new URLSearchParams(queryPart);
  const searchParams = new URLSearchParams(window.location.search);
  const sig = hashParams.get('sig') ?? searchParams.get('sig');
  return { token, sig };
}
async function renderShopBalance() {
  const { token, sig } = shopRouteContext(); loading(t().balance);
  try {
    state.balance = await api.getShopBalance(token, sig); const balance = state.balance;
    shell(`<section class="public-banner">${icon('shield')}<span>${esc(t().public)}</span></section>
      <section class="balance-hero"><span class="eyebrow">${esc(t().balanceKicker)}</span><h2>${esc(balance.shopName)}</h2><strong>${esc(money(balance.owed))}</strong><p>${esc(t().updated)} ${esc(balance.updatedAt)}</p></section>
      <section class="balance-breakdown"><article><span>${esc(t().overdueTotal)}</span><strong>${esc(money(balance.overdue))}</strong></article><article><span>${esc(t().totalOwed)}</span><strong>${esc(money(balance.owed))}</strong></article></section>
      <section class="balance-actions"><button class="button primary full" id="confirm-balance" type="button">${icon('check')} ${esc(t().confirm)}</button><button class="button outline full" id="dispute-balance" type="button">! ${esc(t().dispute)}</button><p class="form-feedback" id="balance-feedback" role="status" aria-live="polite"></p></section><p class="balance-note">${esc(t().confirmNote)}</p>`, t().balance, t().public);
    document.querySelector<HTMLButtonElement>('#confirm-balance')?.addEventListener('click', () => balanceAction(token, sig, 'confirm'));
    document.querySelector<HTMLButtonElement>('#dispute-balance')?.addEventListener('click', () => balanceAction(token, sig, 'dispute'));
  } catch (error) { showError(message(error), renderShopBalance, t().balance); }
}
async function balanceAction(token: string, sig: string | null, action: 'confirm' | 'dispute') {
  const button = document.querySelector<HTMLButtonElement>(action === 'confirm' ? '#confirm-balance' : '#dispute-balance');
  const feedback = document.querySelector<HTMLElement>('#balance-feedback'); if (!button) return; button.disabled = true;
  try {
    if (action === 'confirm') await api.confirmShopBalance(token, sig); else await api.disputeShopBalance(token, 'WRONG_AMOUNT', 'Buyer reported balance discrepancy', sig);
    if (feedback) feedback.textContent = action === 'confirm' ? t().actionSent : t().disputeSent;
  } catch (error) { if (feedback) feedback.textContent = message(error); button.disabled = false; }
}

// ---------------------------------------------------------------------------
// Router – public balance routes bypass auth entirely
// ---------------------------------------------------------------------------
let initialAuthMode: 'signin' | 'register' =
  new URLSearchParams(window.location.search).get('mode') === 'register' || currentRoute().split('?')[0] === '/register'
    ? 'register'
    : 'signin';

function render() {
  const routePath = state.route.split('?')[0];
  if (routePath.startsWith('/shop/')) return void renderShopBalance();
  // Live mode: require login for all protected views
  if (!api.isAuthenticated()) {
    const mode = initialAuthMode;
    initialAuthMode = 'signin';
    if (new URLSearchParams(window.location.search).get('mode') === 'register') {
      const cleaned = new URLSearchParams(window.location.search);
      cleaned.delete('mode');
      const qs = cleaned.toString();
      window.history.replaceState({}, '', window.location.pathname + (qs ? `?${qs}` : '') + window.location.hash);
    }
    return void renderLogin(mode);
  }
  if (routePath === '/add-sale') return void renderAddSale();
  if (routePath === '/pos') return void renderPOS();
  if (routePath === '/daily-close') return void renderDailyClose();
  if (routePath === '/overdue') return void renderOverdue();
  if (routePath === '/review') return void renderReview();
  if (routePath === '/inventory') {
    if (!api.isInventoryEnabled()) {
      showError('Inventory management is not enabled.', renderToday, t().today);
      return;
    }
    return void renderInventory();
  }
  return void renderToday();
}

// 401 from any API call → back to login
window.addEventListener('dc:unauthorized', () => {
  state.user = null;
  render();
});

// Module 008: Show offline-safe SW reload prompt when a newer PWA version activates
window.addEventListener('dc:sw-update', (event) => {
  if (document.querySelector('#sw-update-toast')) return;
  const detail = (event as CustomEvent<{ applyUpdate?: () => void }>).detail;
  const toast = document.createElement('div');
  toast.id = 'sw-update-toast';
  toast.className = 'sw-update-toast';
  toast.setAttribute('role', 'status');
  toast.innerHTML = `
    <span>🔄 Update Available / አዲስ ስሪት አለ</span>
    <div class="sw-update-actions">
      <button type="button" class="sw-update-reload" id="sw-update-reload-btn">${state.lang === 'am' ? 'አድስ' : 'Reload'}</button>
      <button type="button" class="sw-update-dismiss" id="sw-update-dismiss-btn" aria-label="Dismiss">✕</button>
    </div>
  `;
  document.body.appendChild(toast);
  document.querySelector<HTMLButtonElement>('#sw-update-reload-btn')?.addEventListener('click', () => {
    if (detail?.applyUpdate) {
      detail.applyUpdate();
    } else {
      window.location.reload();
    }
  });
  document.querySelector<HTMLButtonElement>('#sw-update-dismiss-btn')?.addEventListener('click', () => {
    toast.remove();
  });
});

window.addEventListener('hashchange', () => { state.route = currentRoute(); render(); });
render();

// Android Web Share Target (?share_text=... from Messages app -> Daily Close)
const startupParams = new URLSearchParams(window.location.search);
const sharedSmsText = [
  startupParams.get('share_title'),
  startupParams.get('share_text'),
  startupParams.get('share_url'),
].filter(Boolean).join(' ').trim();
if (sharedSmsText && api.isAuthenticated()) {
  window.history.replaceState({}, '', window.location.pathname + window.location.hash);
  window.setTimeout(() => openDualPaymentSyncDrawer('sms', undefined, undefined, sharedSmsText), 250);
}

// Background startup initialization: migrate legacy localStorage, sync catalog & outbox
void (async () => {
  await runStoragePersistenceCheck();
  await migrateLegacyLocalStorage();
  await syncCatalog();
  await syncOutboxQueue();
  await updateSyncPillUI();
})();

const STOCK_RECEIVE_ALLOWED_ROLES = new Set(['owner', 'manager', 'admin', 'warehouse_manager', 'storekeeper']);

function canUserReceiveStock(): boolean {
  const role = (state.user?.role || '').trim().toLowerCase();
  return STOCK_RECEIVE_ALLOWED_ROLES.has(role);
}

async function renderInventory() {
  loading(t().inventory, t().inventorySub);
  try {
    let kpis: InventoryKPIs;
    let reorders: ReplenishmentItem[] = [];
    let prods: ProductItem[] = [];
    let marginHealth: MarginHealthReport | null = null;
    let isOfflineCached = false;

    try {
      const [dashRes, repRes, prodRes, mhRes] = await Promise.all([
        api.getInventoryDashboard(),
        api.getReplenishment(),
        api.getInventoryProducts(),
        api.getMarginHealth().catch(() => null),
      ]);
      kpis = dashRes.kpis;
      reorders = repRes.recommendations;
      prods = prodRes.products;
      marginHealth = mhRes;

      // Sync products to IndexedDB for offline receiving & scanning
      await saveProducts(
        prods.map((p) => ({
          id: p.id,
          sku: p.sku,
          barcode: p.barcode,
          name: p.name,
          retailPriceSantim: p.selling_price_santim,
          retailPriceEtb: p.selling_price_santim / 100,
          costPriceSantim: p.cost_price_santim,
          quantityOnHand: p.total_on_hand,
          minStockLevel: p.min_stock_level,
          updatedAt: new Date().toISOString(),
        }))
      );
    } catch (netErr) {
      const cachedProds = await searchProducts('', 200);
      if (!cachedProds.length && navigator.onLine) {
        throw netErr;
      }
      isOfflineCached = true;
      let totalCostSantim = 0;
      let totalRetailSantim = 0;
      let totalUnits = 0;
      let lowStockCount = 0;

      prods = cachedProds.map((cp) => {
        totalCostSantim += cp.quantityOnHand * cp.costPriceSantim;
        totalRetailSantim += cp.quantityOnHand * cp.retailPriceSantim;
        totalUnits += cp.quantityOnHand;
        if (cp.quantityOnHand <= cp.minStockLevel && cp.minStockLevel > 0) lowStockCount++;
        const gp = cp.retailPriceSantim - cp.costPriceSantim;
        const mPct = cp.retailPriceSantim > 0 ? Math.round((gp / cp.retailPriceSantim) * 10000) / 100 : 0;
        return {
          id: cp.id,
          sku: cp.sku,
          barcode: cp.barcode,
          name: cp.name,
          base_uom: 'unit',
          selling_price_santim: cp.retailPriceSantim,
          cost_price_santim: cp.costPriceSantim,
          gross_margin_percentage: mPct,
          total_on_hand: cp.quantityOnHand,
          min_stock_level: cp.minStockLevel,
        };
      });

      kpis = {
        active_skus_count: prods.length,
        total_units_on_hand: totalUnits,
        total_stock_value_cost_santim: totalCostSantim,
        total_stock_value_retail_santim: totalRetailSantim,
        potential_retail_margin_santim: totalRetailSantim - totalCostSantim,
        period_units_sold: 0,
        period_revenue_santim: 0,
        period_cogs_santim: 0,
        period_gross_profit_santim: 0,
        period_gross_margin_percentage: 0,
        period_loss_cost_santim: 0,
        period_loss_units: 0,
        low_stock_sku_count: lowStockCount,
        near_expiry_batches_count: 0,
      };
    }

    const valCostETB = kpis.total_stock_value_cost_santim / 100;
    const valRetailETB = kpis.total_stock_value_retail_santim / 100;
    const gpETB = kpis.period_gross_profit_santim / 100;
    const marginPct = kpis.period_gross_margin_percentage;

    const newProdLbl = state.lang === 'am' ? '+ አዲስ ዕቃ' : '+ New Product';
    const csvImportLbl = state.lang === 'am' ? '📥 CSV' : '📥 Import CSV';
    const isOwner = ['owner', 'admin'].includes((state.user?.role || '').toLowerCase());
    const receiveCtaHtml = canUserReceiveStock()
      ? `
        <div class="inv-receive-cta">
          <div>
            <h3>📦 ${esc(t().receiveStock)}</h3>
            <p>${esc(t().receiveStockSub)}</p>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button id="inv-new-product-btn" class="inv-receive-btn" style="background:#fff;color:var(--green-dark);border:1px solid #9ecbb0;" type="button">${newProdLbl}</button>
            <button id="inv-import-csv-btn" class="inv-receive-btn" style="background:#fff;color:var(--green-dark);border:1px solid #9ecbb0;" type="button">${csvImportLbl}</button>
            <button id="inv-receive-stock-btn" class="inv-receive-btn" type="button">+ ${esc(t().receiveStock)}</button>
          </div>
        </div>
      `
      : '';

    const offlineNoticeHtml = isOfflineCached
      ? `<div style="margin:0 16px 12px;padding:8px 12px;border-radius:10px;background:#fffbeb;border:1px solid #fde68a;font-size:11px;font-weight:700;color:#92400e;">📶 Offline Storeroom Mode — showing cached catalog &amp; queuing receipts in IndexedDB.</div>`
      : '';

    const marginAlertsList = marginHealth?.marginCompressionAlerts || [];
    const batchAlertsList = [...(marginHealth?.nearExpiryAlerts || []), ...(marginHealth?.overstockAlerts || [])];

    const marginHealthSection = (marginAlertsList.length || batchAlertsList.length)
      ? `
        <div class="section-heading" style="margin-top:14px;">
          <div>
            <p class="eyebrow">BI MARGIN INTELLIGENCE</p>
            <h2>${esc(t().marginHealthTitle)}</h2>
          </div>
        </div>
        <div style="padding:0 16px;">
          ${marginAlertsList.map((a) => `
            <div class="margin-alert-card ${a.severity === 'CRITICAL' ? 'critical' : ''}">
              <h4>⚠️ ${esc(a.name)} (${esc(a.sku)}) · Margin ${a.marginPct}%</h4>
              <p>${esc(a.recommendedAction)}</p>
            </div>
          `).join('')}
          ${batchAlertsList.map((b) => `
            <div class="margin-alert-card ${b.alertType === 'EXPIRED' ? 'critical' : ''}">
              <h4>⏳ ${esc(b.alertType)}: ${esc(b.name)}${b.batchNumber ? ` (${esc(b.batchNumber)})` : ''}</h4>
              <p>${esc(b.recommendedAction)}</p>
            </div>
          `).join('')}
        </div>
      `
      : '';

    const reorderRows = reorders.length
      ? reorders.map((r: ReplenishmentItem) => `
        <div class="reorder-card">
          <div class="reorder-header">
            <div>
              <span class="reorder-title">${esc(r.name)}</span>
              <p style="margin:2px 0 0;font-size:10px;color:#728078;">${esc(r.sku)} · ${esc(r.supplier_name)}</p>
            </div>
            <span class="reorder-urgency ${esc(r.urgency)}">${esc(r.urgency)}</span>
          </div>
          <div class="reorder-details">
            <div>${state.lang === 'am' ? 'ያለ ክምችት' : 'On Hand'}: <strong>${r.on_hand} ${esc(r.base_uom)}</strong></div>
            <div>${state.lang === 'am' ? 'የሚታዘዝ' : 'Order'}: <strong>${esc(r.packaging_suggestion)}</strong></div>
          </div>
          <p style="margin:6px 0 0;font-size:10px;color:var(--green-dark);font-weight:800;">
            ${state.lang === 'am' ? 'የሚገመት ወጪ' : 'Est. Cost'}: ${money(r.estimated_cost_santim / 100)}
          </p>
        </div>
      `).join('')
      : `<div class="empty-inline">${esc(t().noReorders)}</div>`;

    const productRows = prods.length
      ? prods.map((p: ProductItem) => `
        <div class="inv-product-row">
          <div class="inv-prod-info">
            <h4>${esc(p.name)}</h4>
            <p>${esc(p.sku)} · ${state.lang === 'am' ? 'ወጪ' : 'Cost'}: ${money(p.cost_price_santim / 100)}</p>
          </div>
          <div class="inv-prod-numbers">
            <strong>${money(p.selling_price_santim / 100)}</strong>
            <span>${p.total_on_hand} ${esc(p.base_uom)} · <b style="color:${p.gross_margin_percentage < 10 ? '#dc2626' : 'var(--green)'};">${p.gross_margin_percentage}%</b></span>
          </div>
        </div>
      `).join('')
      : isOwner
        ? `
          <div class="starter-empty-card" id="inv-starter-pack-card">
            <h3>📦 ${state.lang === 'am' ? 'ዕቃ ገና አልተመዘገበም' : 'No Products Yet'}</h3>
            <p>${state.lang === 'am' ? '5 የተለመዱ የኢትዮጵያ ሱቅ ዕቃዎችን (ከባርኮድ ጋር) እና 2 የብድር ደንበኞችን በ1 ንካ ይጫኑ ወይም CSV ይጠቀሙ።' : 'Load 5 realistic Ethiopian retail SKUs (barcodes, ETB prices & initial stock) + 2 sample credit customers in 1 tap, or upload CSV.'}</p>
            <div style="display:flex;gap:8px;justify-content:center;flex-wrap:wrap;">
              <button id="inv-seed-starter-btn" class="button primary" type="button">✨ Load Sample Shop Pack / የሙከራ ዕቃዎችን ጫን</button>
              <button id="inv-empty-csv-btn" class="button outline" type="button">${csvImportLbl}</button>
            </div>
            <p class="form-feedback" id="inv-starter-feedback" role="status" aria-live="polite" style="margin-top:8px;"></p>
          </div>
        `
        : `<div class="empty-inline">${state.lang === 'am' ? 'ምንም እቃ አልተገኘም' : 'No products found.'}</div>`;

    const content = `
      <section class="section-block" style="padding-top:0;">
        ${offlineNoticeHtml}
        ${receiveCtaHtml}
        <div class="inv-grid">
          <div class="inv-stat-card">
            <span>${esc(t().stockValuation)}</span>
            <strong>${money(valCostETB)}</strong>
          </div>
          <div class="inv-stat-card">
            <span>${esc(t().grossProfit)}</span>
            <strong style="color:var(--green);">${money(gpETB)}</strong>
            <small style="display:block;font-size:9px;color:#728078;">${marginPct}% margin</small>
          </div>
          <div class="inv-stat-card">
            <span>${esc(t().potentialMargin)}</span>
            <strong>${money(valRetailETB)}</strong>
          </div>
        </div>

        <div class="inv-alert-strip">
          <span class="inv-pill ${kpis.low_stock_sku_count > 0 ? 'crit' : 'info'}">
            ${kpis.low_stock_sku_count} ${state.lang === 'am' ? 'ዝቅተኛ ክምችት' : 'Low Stock'}
          </span>
          <span class="inv-pill ${kpis.near_expiry_batches_count > 0 ? 'warn' : 'info'}">
            ${kpis.near_expiry_batches_count} ${state.lang === 'am' ? 'ሊያልቅ የደረሰ' : 'Near Expiry'}
          </span>
          <span class="inv-pill info">
            ${kpis.active_skus_count} ${state.lang === 'am' ? 'አክቲቭ እቃዎች' : 'Active SKUs'}
          </span>
        </div>

        ${marginHealthSection}

        <div class="section-heading" style="margin-top:14px;">
          <div>
            <p class="eyebrow">${esc(t().inventoryKicker)}</p>
            <h2>${esc(t().reorderTitle)}</h2>
          </div>
        </div>
        <div style="padding:0 16px;">
          ${reorderRows}
        </div>

        <div class="section-heading" style="margin-top:20px;">
          <div>
            <p class="eyebrow">${state.lang === 'am' ? 'የእቃ ዝርዝር' : 'CATALOG'}</p>
            <h2>${esc(t().productListTitle)}</h2>
          </div>
        </div>
        <div style="padding:0 16px 20px;">
          ${productRows}
        </div>
      </section>
    `;

    shell(content, t().inventory, t().inventorySub);

    document.querySelector<HTMLButtonElement>('#inv-new-product-btn')?.addEventListener('click', () => {
      openCreateProductDrawer();
    });
    document.querySelector<HTMLButtonElement>('#inv-import-csv-btn')?.addEventListener('click', () => {
      openCsvImportDrawer(() => renderInventory());
    });
    document.querySelector<HTMLButtonElement>('#inv-empty-csv-btn')?.addEventListener('click', () => {
      openCsvImportDrawer(() => renderInventory());
    });
    document.querySelector<HTMLButtonElement>('#inv-seed-starter-btn')?.addEventListener('click', (ev) => {
      void seedStarterPackAndRefresh(
        ev.currentTarget as HTMLButtonElement,
        document.querySelector<HTMLElement>('#inv-starter-feedback'),
        () => renderInventory(),
      );
    });
    document.querySelector<HTMLButtonElement>('#inv-receive-stock-btn')?.addEventListener('click', () => {
      void openReceiveStockDrawer();
    });
  } catch (error) {
    showError(message(error), renderInventory, t().inventory);
  }
}

type ReceiveCartLine = {
  product: OfflineProduct;
  quantity: number;
  unitCostEtb: number;
  batchNumber: string;
  expiryDate: string;
};

async function openReceiveStockDrawer() {
  if (!canUserReceiveStock()) {
    return;
  }

  const existing = document.querySelector('#receive-stock-backdrop');
  if (existing) existing.remove();

  // Load suppliers & warehouses (with IndexedDB offline fallback)
  let suppliers: SupplierItem[] = [];
  let warehouses: { id: string; code: string; name: string }[] = [];
  const cachedProducts = await searchProducts('', 200);

  if (navigator.onLine) {
    try {
      const [supRes, whRes] = await Promise.all([api.getSuppliers(), api.getWarehouses()]);
      suppliers = supRes.suppliers || [];
      warehouses = whRes.warehouses || [];
      if (suppliers.length) await saveSuppliers(suppliers);
    } catch {
      suppliers = await getAllSuppliers();
    }
  } else {
    suppliers = await getAllSuppliers();
  }

  const receiveLines: ReceiveCartLine[] = [];
  let paymentStatus: 'paid_cash' | 'paid_transfer' | 'supplier_credit' = 'paid_cash';
  const idempotencyKey = (typeof crypto !== 'undefined' && crypto.randomUUID)
    ? crypto.randomUUID()
    : 'rcv-' + Date.now() + '-' + Math.random().toString(36).slice(2, 9);

  const supplierOptions = suppliers.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');
  const warehouseOptions = warehouses.length
    ? warehouses.map((w) => `<option value="${esc(w.id)}">${esc(w.name)} (${esc(w.code)})</option>`).join('')
    : '<option value="">Primary Warehouse (Default)</option>';
  const productQuickOptions = cachedProducts
    .map((p) => `<option value="${esc(p.id)}">${esc(p.name)} (${esc(p.sku)} · ${p.quantityOnHand} in stock)</option>`)
    .join('');

  const drawerHtml = `
    <div class="drawer-backdrop" id="receive-stock-backdrop">
      <div class="drawer" role="dialog" aria-modal="true" aria-labelledby="rcv-drawer-title" style="max-height:92vh;overflow-y:auto;">
        <div class="drawer-header">
          <div>
            <span class="eyebrow">${esc(t().brand)} · ${esc(t().inventory)}</span>
            <h3 id="rcv-drawer-title">📦 ${esc(t().receiveStock)}</h3>
            <p>${esc(t().receiveStockSub)}</p>
          </div>
          <button class="drawer-close" id="rcv-drawer-close" type="button" aria-label="Close">✕</button>
        </div>

        <form id="receive-stock-form" novalidate>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:10px;">
            <div>
              <label for="rcv-supplier-select" style="display:block;font-size:11px;font-weight:800;color:#2c493b;margin-bottom:4px;">${esc(t().supplierLabel)}</label>
              <select id="rcv-supplier-select" style="width:100%;height:40px;border:1px solid #cbd8ce;border-radius:10px;padding:0 8px;font-size:12px;background:#fff;">
                <option value="">-- Direct Delivery --</option>
                ${supplierOptions}
              </select>
            </div>
            <div>
              <label for="rcv-warehouse-select" style="display:block;font-size:11px;font-weight:800;color:#2c493b;margin-bottom:4px;">${esc(t().warehouseLabel)}</label>
              <select id="rcv-warehouse-select" style="width:100%;height:40px;border:1px solid #cbd8ce;border-radius:10px;padding:0 8px;font-size:12px;background:#fff;">
                ${warehouseOptions}
              </select>
            </div>
          </div>

          <div class="pos-scan-box" style="margin:0 0 8px;padding:0;">
            <input id="rcv-barcode-input" class="pos-scan-input" placeholder="${esc(t().scanOrSearch)}" autocomplete="off">
            <button id="rcv-scan-add-btn" class="pos-scan-btn" type="button" title="Add Item">+</button>
            <button id="rcv-scan-camera-btn" class="btn-scan-cam" type="button">📷</button>
          </div>

          <div style="margin-bottom:12px;">
            <select id="rcv-quick-pick" style="width:100%;height:38px;border:1px solid #d5e2d9;border-radius:9px;padding:0 8px;font-size:12px;background:#f8fbf9;">
              <option value="">-- Or quick pick item from catalog --</option>
              ${productQuickOptions}
            </select>
          </div>

          <div id="rcv-lines-list" style="margin-bottom:12px;">
            <div class="empty-inline" style="margin:0;">Scan a box barcode or pick an SKU above to add items.</div>
          </div>

          <div style="background:#eaf5ee;padding:10px 12px;border-radius:11px;margin-bottom:12px;display:flex;justify-content:space-between;align-items:center;">
            <span style="font-size:12px;font-weight:800;color:#1e4c36;">Total Delivery Cost</span>
            <strong id="rcv-total-cost-display" style="font-size:17px;color:var(--green-dark);">0 ETB</strong>
          </div>

          <label style="display:block;margin:8px 0 6px;font-size:11px;font-weight:800;color:#2c493b;">${esc(t().payMethod)}</label>
          <div class="method-grid" style="margin-bottom:10px;">
            <button class="method-card rcv-pay-btn active" type="button" data-pay-status="paid_cash">💵 ${esc(t().paidCash)}</button>
            <button class="method-card rcv-pay-btn" type="button" data-pay-status="paid_transfer">📱 ${esc(t().paidTransfer)}</button>
            <button class="method-card rcv-pay-btn" type="button" data-pay-status="supplier_credit">📋 ${esc(t().supplierCredit)}</button>
          </div>

          <div id="rcv-transfer-ref-row" style="display:none;margin-bottom:10px;">
            <label for="rcv-payment-ref" style="display:block;font-size:11px;font-weight:800;color:#2c493b;margin-bottom:4px;">L2 Bank / Telebirr Reference #</label>
            <input id="rcv-payment-ref" type="text" placeholder="e.g. FT2611259988 or TB10A8BC99" style="width:100%;height:42px;border:1px solid #cbd8ce;border-radius:10px;padding:0 12px;font-size:13px;">
          </div>

          <input id="rcv-supplier-inv" type="text" placeholder="Supplier Invoice / Delivery Note # (optional)" style="width:100%;height:40px;border:1px solid #cbd8ce;border-radius:10px;padding:0 12px;font-size:12px;margin-bottom:10px;">

          <p class="form-feedback" id="rcv-feedback" role="status" aria-live="polite"></p>

          <button id="rcv-submit-btn" class="button primary full" type="submit" style="margin-top:8px;">
            ${icon('check')} ${esc(t().receiveConfirm)}
          </button>
        </form>
      </div>
    </div>
  `;

  document.body.insertAdjacentHTML('beforeend', drawerHtml);

  const backdrop = document.querySelector<HTMLElement>('#receive-stock-backdrop');
  const closeBtn = document.querySelector<HTMLButtonElement>('#rcv-drawer-close');
  const barcodeInput = document.querySelector<HTMLInputElement>('#rcv-barcode-input');
  const addBtn = document.querySelector<HTMLButtonElement>('#rcv-scan-add-btn');
  const cameraBtn = document.querySelector<HTMLButtonElement>('#rcv-scan-camera-btn');
  const quickPick = document.querySelector<HTMLSelectElement>('#rcv-quick-pick');
  const linesContainer = document.querySelector<HTMLElement>('#rcv-lines-list');
  const totalDisplay = document.querySelector<HTMLElement>('#rcv-total-cost-display');
  const transferRow = document.querySelector<HTMLElement>('#rcv-transfer-ref-row');
  const transferRefInput = document.querySelector<HTMLInputElement>('#rcv-payment-ref');
  const feedback = document.querySelector<HTMLElement>('#rcv-feedback');
  const submitBtn = document.querySelector<HTMLButtonElement>('#rcv-submit-btn');

  const closeDrawer = () => backdrop?.remove();
  closeBtn?.addEventListener('click', closeDrawer);
  backdrop?.addEventListener('click', (e) => {
    if (e.target === backdrop) closeDrawer();
  });

  const updateTotals = () => {
    const total = receiveLines.reduce((sum, l) => sum + l.quantity * l.unitCostEtb, 0);
    if (totalDisplay) totalDisplay.textContent = money(total);
  };

  const renderLines = () => {
    if (!linesContainer) return;
    if (!receiveLines.length) {
      linesContainer.innerHTML = `<div class="empty-inline" style="margin:0;">Scan a box barcode or pick an SKU above to add items.</div>`;
      updateTotals();
      return;
    }

    linesContainer.innerHTML = receiveLines.map((line, idx) => {
      const retailEtb = line.product.retailPriceSantim / 100;
      const newCost = line.unitCostEtb;
      const marginPct = retailEtb > 0 ? Math.round(((retailEtb - newCost) / retailEtb) * 10000) / 100 : 0;
      const marginStatus = retailEtb > 0 && newCost > 0
        ? (marginPct < 10
          ? `<div class="rcv-margin-warn">⚠️ Compressed margin ${marginPct}% (&lt;10%). Retail is ${money(retailEtb)}.</div>`
          : `<div class="rcv-margin-ok">Projected margin: ${marginPct}% (Retail: ${money(retailEtb)})</div>`)
        : '';

      return `
        <div class="rcv-line-card" data-line-idx="${idx}">
          <div class="rcv-line-top">
            <div>
              <h4>${esc(line.product.name)}</h4>
              <small>${esc(line.product.sku)} · In stock: ${line.product.quantityOnHand}</small>
            </div>
            <button type="button" class="rcv-line-remove" data-rm-line="${idx}" title="Remove">✕</button>
          </div>
          <div class="rcv-line-grid">
            <div class="rcv-field-group">
              <label>Qty Received</label>
              <input type="number" min="1" step="1" value="${line.quantity}" data-rcv-qty="${idx}">
            </div>
            <div class="rcv-field-group">
              <label>Unit Cost (ETB)</label>
              <input type="number" min="0" step="0.01" value="${line.unitCostEtb}" data-rcv-cost="${idx}">
            </div>
            <div class="rcv-field-group">
              <label>Batch # (opt)</label>
              <input type="text" placeholder="BATCH-01" value="${esc(line.batchNumber)}" data-rcv-batch="${idx}">
            </div>
            <div class="rcv-field-group">
              <label>Expiry Date (opt)</label>
              <input type="date" value="${esc(line.expiryDate)}" data-rcv-exp="${idx}">
            </div>
          </div>
          <div data-rcv-margin-box="${idx}">${marginStatus}</div>
        </div>
      `;
    }).join('');

    linesContainer.querySelectorAll<HTMLButtonElement>('[data-rm-line]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.rmLine);
        receiveLines.splice(idx, 1);
        renderLines();
      });
    });

    linesContainer.querySelectorAll<HTMLInputElement>('[data-rcv-qty]').forEach((inp) => {
      inp.addEventListener('input', () => {
        const idx = Number(inp.dataset.rcvQty);
        receiveLines[idx].quantity = Math.max(1, Math.floor(Number(inp.value) || 1));
        updateTotals();
      });
    });

    linesContainer.querySelectorAll<HTMLInputElement>('[data-rcv-cost]').forEach((inp) => {
      inp.addEventListener('input', () => {
        const idx = Number(inp.dataset.rcvCost);
        const costVal = Math.max(0, Number(inp.value) || 0);
        receiveLines[idx].unitCostEtb = costVal;
        updateTotals();
        const mBox = linesContainer.querySelector<HTMLElement>(`[data-rcv-margin-box="${idx}"]`);
        const retailEtb = receiveLines[idx].product.retailPriceSantim / 100;
        if (mBox && retailEtb > 0 && costVal > 0) {
          const marginPct = Math.round(((retailEtb - costVal) / retailEtb) * 10000) / 100;
          mBox.innerHTML = marginPct < 10
            ? `<div class="rcv-margin-warn">⚠️ Compressed margin ${marginPct}% (&lt;10%). Retail is ${money(retailEtb)}.</div>`
            : `<div class="rcv-margin-ok">Projected margin: ${marginPct}% (Retail: ${money(retailEtb)})</div>`;
        }
      });
    });

    linesContainer.querySelectorAll<HTMLInputElement>('[data-rcv-batch]').forEach((inp) => {
      inp.addEventListener('input', () => {
        receiveLines[Number(inp.dataset.rcvBatch)].batchNumber = inp.value;
      });
    });

    linesContainer.querySelectorAll<HTMLInputElement>('[data-rcv-exp]').forEach((inp) => {
      inp.addEventListener('input', () => {
        receiveLines[Number(inp.dataset.rcvExp)].expiryDate = inp.value;
      });
    });

    updateTotals();
  };

  const addProductToReceipt = (prod: OfflineProduct) => {
    const existingLine = receiveLines.find((l) => l.product.id === prod.id);
    if (existingLine) {
      existingLine.quantity += 1;
    } else {
      receiveLines.push({
        product: prod,
        quantity: 1,
        unitCostEtb: Math.round(prod.costPriceSantim / 100 * 100) / 100,
        batchNumber: '',
        expiryDate: '',
      });
    }
    renderLines();
  };

  const handleLookupAndAdd = async (codeOverride?: string) => {
    const code = (codeOverride || barcodeInput?.value || '').trim();
    if (!code) return;
    if (feedback) feedback.textContent = '';

    const localProd = await findProductByCode(code);
    if (localProd) {
      addProductToReceipt(localProd);
      if (barcodeInput) {
        barcodeInput.value = '';
        barcodeInput.focus();
      }
      return;
    }

    if (navigator.onLine) {
      try {
        const apiProd = await api.posProductLookup(code);
        const mapped: OfflineProduct = {
          id: apiProd.id,
          sku: apiProd.sku,
          barcode: apiProd.barcode || '',
          name: apiProd.name,
          retailPriceSantim: Math.round(apiProd.sellingPriceEtb * 100),
          retailPriceEtb: apiProd.sellingPriceEtb,
          costPriceSantim: Math.round(apiProd.costPriceEtb * 100),
          quantityOnHand: apiProd.onHand,
          minStockLevel: 0,
          updatedAt: new Date().toISOString(),
        };
        await saveProducts([mapped]);
        addProductToReceipt(mapped);
        if (barcodeInput) {
          barcodeInput.value = '';
          barcodeInput.focus();
        }
      } catch (err) {
        if (feedback) feedback.textContent = message(err);
      }
    } else {
      if (feedback) feedback.textContent = `Product '${code}' not found in offline catalog.`;
    }
  };

  addBtn?.addEventListener('click', () => void handleLookupAndAdd());
  barcodeInput?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      void handleLookupAndAdd();
    }
  });
  cameraBtn?.addEventListener('click', () => {
    openCameraBarcodeScanner((scannedCode) => {
      void handleLookupAndAdd(scannedCode);
    });
  });
  quickPick?.addEventListener('change', () => {
    const selectedId = quickPick.value;
    if (!selectedId) return;
    const found = cachedProducts.find((p) => p.id === selectedId);
    if (found) addProductToReceipt(found);
    quickPick.value = '';
  });

  document.querySelectorAll<HTMLButtonElement>('.rcv-pay-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.rcv-pay-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      paymentStatus = (btn.dataset.payStatus as 'paid_cash' | 'paid_transfer' | 'supplier_credit') || 'paid_cash';
      if (transferRow) {
        transferRow.style.display = paymentStatus === 'paid_transfer' ? 'block' : 'none';
      }
    });
  });

  document.querySelector<HTMLFormElement>('#receive-stock-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!receiveLines.length) {
      if (feedback) feedback.textContent = 'Add at least one item to receive.';
      return;
    }

    const refCode = (transferRefInput?.value || '').trim();
    if (paymentStatus === 'paid_transfer' && !refCode) {
      if (feedback) feedback.textContent = t().transferRefRequired;
      return;
    }

    const supplierId = (document.querySelector<HTMLSelectElement>('#rcv-supplier-select')?.value || '').trim() || undefined;
    const warehouseId = (document.querySelector<HTMLSelectElement>('#rcv-warehouse-select')?.value || '').trim() || undefined;
    const supplierInvoice = (document.querySelector<HTMLInputElement>('#rcv-supplier-inv')?.value || '').trim() || undefined;

    const payload: ReceiveBatchInput = {
      idempotencyKey,
      warehouseId,
      supplierId,
      paymentStatus,
      paymentReference: paymentStatus === 'paid_transfer' ? refCode : undefined,
      supplierInvoiceNumber: supplierInvoice,
      items: receiveLines.map((l) => ({
        productId: l.product.id,
        quantity: l.quantity,
        unitCostEtb: Math.round(l.unitCostEtb * 100) / 100,
        batchNumber: l.batchNumber.trim() || undefined,
        expiryDate: l.expiryDate.trim() || undefined,
      })),
    };

    if (submitBtn) submitBtn.disabled = true;
    if (feedback) feedback.textContent = '';

    try {
      if (!navigator.onLine) {
        await addOutboxItem({
          actionType: 'inventory.receive_batch',
          endpoint: '/api/v1/inventory/receive-batch',
          payload,
          idempotencyKey,
          description: `Receive Stock (${receiveLines.length} lines)`,
        });
        for (const l of receiveLines) {
          await receiveLocalStock(l.product.id, l.quantity, Math.round(l.unitCostEtb * 100));
        }
        await updateSyncPillUI();
        if (feedback) {
          feedback.style.color = 'var(--green-dark)';
          feedback.textContent = t().offlineSaved;
        }
        window.setTimeout(() => {
          closeDrawer();
          renderInventory();
        }, 1100);
        return;
      }

      const res = await api.receiveStockBatch(payload);
      for (const l of receiveLines) {
        await receiveLocalStock(l.product.id, l.quantity, Math.round(l.unitCostEtb * 100));
      }
      await syncCatalog();

      if (feedback) {
        feedback.style.color = 'var(--green-dark)';
        const alertNote = res.marginAlertsTriggered.length
          ? ` ⚠️ ${res.marginAlertsTriggered.length} margin compression alert(s)!`
          : '';
        feedback.textContent = `${t().receiveSuccess}${alertNote}`;
      }
      window.setTimeout(() => {
        closeDrawer();
        renderInventory();
      }, 1000);
    } catch (err) {
      if (feedback) {
        feedback.style.color = '#9b3d32';
        feedback.textContent = message(err);
      }
      if (submitBtn) submitBtn.disabled = false;
    }
  });
}

// ---------------------------------------------------------------------------
// Point of Sale (POS) & Barcode Scanning Checkout
// ---------------------------------------------------------------------------
type POSCartLine = { product: POSProductLookup; quantity: number };
let posCart: POSCartLine[] = [];
let cartDraftRestored = false;

async function persistCartDraft(): Promise<void> {
  try {
    if (posCart.length === 0) {
      await clearDraftState('pos_active_draft');
    } else {
      await saveDraftState({
        key: 'pos_active_draft',
        cart: posCart.map((item) => ({
          product: {
            id: item.product.id,
            sku: item.product.sku,
            barcode: item.product.barcode || null,
            name: item.product.name,
            baseUom: item.product.baseUom,
            sellingPriceEtb: item.product.sellingPriceEtb,
            costPriceEtb: item.product.costPriceEtb,
            onHand: item.product.onHand,
          },
          quantity: item.quantity,
        })),
        isCreditSale: posDefaultToCredit,
        updatedAt: new Date().toISOString(),
      });
    }
  } catch (err) {
    console.warn('Failed to persist cart draft:', err);
  }
}

// ---------------------------------------------------------------------------
// Daily Close View
// ---------------------------------------------------------------------------
async function renderDailyClose() {
  loading(t().dailyClose, t().dailyCloseSub);
  try {
    const [preview, briefing] = await Promise.all([
      api.getDailyClosePreview(),
      api.getDailyBriefing(),
    ]);

    const digitalTotal = preview.expectedTelebirrEtb + preview.expectedCbeEtb;
    const cashInflows = preview.cashInflowsEtb ?? (preview.expectedCashEtb + (preview.totalExpensesEtb || 0) + (preview.voidedCashRefundsEtb || 0));
    const totalExpenses = preview.totalExpensesEtb || 0;
    const voidRefunds = preview.voidedCashRefundsEtb || 0;

    // 1. Top Summary Cards
    const summaryCards = `
      <section class="close-grid">
        <div class="close-stat-card">
          <span>💵 ${esc(t().expectedCash)}</span>
          <strong>${money(preview.expectedCashEtb)}</strong>
        </div>
        <div class="close-stat-card">
          <span>📱 ${esc(t().digitalTransfers)}</span>
          <strong>${money(digitalTotal)}</strong>
        </div>
        <div class="close-stat-card">
          <span>📋 ${esc(t().netCreditDelta)}</span>
          <strong style="color:${preview.netReceivablesDeltaEtb > 0 ? '#b91c1c' : 'var(--green-dark)'};">
            ${preview.netReceivablesDeltaEtb > 0 ? '+' : ''}${money(preview.netReceivablesDeltaEtb)}
          </strong>
        </div>
      </section>
      <section class="cash-flow-breakdown">
        <div class="cash-flow-formula">
          <span>Cash In: <strong>${money(cashInflows)}</strong></span>
          <span>− Expenses: <strong style="color:#b91c1c;">${money(totalExpenses)}</strong></span>
          ${voidRefunds > 0 ? `<span>− Prior Voids: <strong style="color:#b91c1c;">${money(voidRefunds)}</strong></span>` : ''}
          <span>= Expected Cash: <strong style="color:var(--green-dark);">${money(preview.expectedCashEtb)}</strong></span>
        </div>
        <button class="quick-action-btn warn" id="close-record-expense-btn" type="button" style="width:100%;margin-top:8px;">
          ${state.lang === 'am' ? '💸 - ወጪ መዝግብ (Record Expense)' : '💸 - Record Expense / ወጪ መዝግብ'}
        </button>
      </section>
    `;

    // 2. Lock Banner or Close Form
    let reconciliationSection = '';
    if (preview.isAlreadyClosed) {
      const varEtb = preview.existingVarianceEtb || 0;
      const varClass = Math.abs(varEtb) < 0.01 ? 'balanced' : varEtb < 0 ? 'short' : 'over';
      const varText = Math.abs(varEtb) < 0.01 ? t().balancedBadge : varEtb < 0 ? `${t().shortBadge} (${money(Math.abs(varEtb))})` : `${t().overBadge} (+${money(varEtb)})`;
      reconciliationSection = `
        <div class="close-locked-banner">
          <span style="font-size:24px;">🔒</span>
          <div>
            <strong>${esc(t().closedToday)}</strong>
            <p>${esc(preview.shiftDate)} · ${esc(preview.closedAt || '')} · <span class="variance-badge ${varClass}" style="display:inline-flex;padding:2px 8px;margin:0;font-size:11px;">${esc(varText)}</span></p>
          </div>
        </div>
      `;
    } else {
      reconciliationSection = `
        <section class="close-reconciliation-card">
          <form id="daily-close-form" novalidate>
            <div class="close-input-row">
              <label for="counted-cash-input">${esc(t().countedCash)}</label>
              <input id="counted-cash-input" type="number" step="0.01" min="0" value="${preview.expectedCashEtb}" class="close-input-large" required>
            </div>

            <div id="close-variance-badge" class="variance-badge balanced">
              <span>${esc(t().balancedBadge)}</span>
              <strong>0.00 ETB</strong>
            </div>

            <div class="close-input-row" id="variance-reason-row" style="display:none;">
              <label for="variance-reason-note">${esc(t().varianceReason)}</label>
              <input id="variance-reason-note" type="text" placeholder="${esc(t().varianceNoteRequired)}" style="width:100%;height:44px;border:1px solid #cbd8ce;border-radius:10px;padding:0 12px;font-size:13px;background:#fff;">
              <p id="variance-rbac-warning" style="display:none;color:#b91c1c;font-size:11px;margin:4px 0 0;font-weight:700;">
                ⚠️ Variance exceeds 50.00 ETB. Manager or Owner authorization required.
              </p>
            </div>

            <p class="form-feedback" id="daily-close-feedback" role="status" aria-live="polite"></p>

            <button id="submit-daily-close-btn" class="button primary full" type="submit" style="margin-top:12px;">
              ${icon('check')} ${esc(t().submitClose)}
            </button>
          </form>
        </section>
      `;
    }

    // 3. AI Decision Briefing
    const topSKUsHtml = briefing.whyItHappened.topRevenueSkus.length
      ? briefing.whyItHappened.topRevenueSkus.map((s) => `
        <div style="display:flex;justify-content:space-between;align-items:center;padding:6px 0;font-size:12px;border-bottom:1px solid #f2f5f3;">
          <div><strong>${esc(s.name)}</strong> <span style="color:#728078;">(${esc(s.sku)})</span></div>
          <div>${s.unitsSold} sold · <strong style="color:var(--green-dark);">${money(s.revenueEtb)}</strong></div>
        </div>
      `).join('')
      : `<p style="font-size:12px;color:#728078;">No SKU transactions recorded today.</p>`;

    const actionItemsHtml = briefing.whatToDoTomorrow.prioritizedActions.map((a) => `
      <div class="briefing-action-item ${esc(a.urgency)}">
        <div class="action-prio-badge">${a.priority}</div>
        <div class="action-content">
          <h4>${esc(a.title)}</h4>
          <p>${esc(a.description)}</p>
        </div>
      </div>
    `).join('');

    const marginPillsHtml = (briefing.whatHappened.totalCogsEtb !== undefined && briefing.whatHappened.grossProfitEtb !== undefined)
      ? `<span class="inv-pill info">${esc(t().realCogsLabel)}: ${money(briefing.whatHappened.totalCogsEtb)}</span>
         <span class="inv-pill ${(briefing.whatHappened.grossMarginPct || 0) < 10 ? 'warn' : 'info'}">${esc(t().grossProfit)}: ${money(briefing.whatHappened.grossProfitEtb)} (${briefing.whatHappened.grossMarginPct || 0}%)</span>`
      : '';

    const briefingMarginAlertsHtml = ((briefing.whatToDoTomorrow.marginCompressionAlerts || []) as MarginCompressionAlert[])
      .map((a) => `
        <div class="margin-alert-card ${a.severity === 'CRITICAL' ? 'critical' : ''}" style="margin-top:8px;">
          <h4>⚠️ ${esc(a.name)} (${a.marginPct}% margin)</h4>
          <p>${esc(a.recommendedAction)}</p>
        </div>
      `).join('');

    const briefingBatchAlertsHtml = ((briefing.whatToDoTomorrow.batchHealthAlerts || []) as BatchHealthAlert[])
      .map((b) => `
        <div class="margin-alert-card ${b.alertType === 'EXPIRED' ? 'critical' : ''}" style="margin-top:8px;">
          <h4>⏳ ${esc(b.alertType)}: ${esc(b.name)}${b.batchNumber ? ` (${esc(b.batchNumber)})` : ''}</h4>
          <p>${esc(b.recommendedAction)}</p>
        </div>
      `).join('');

    const briefingSection = `
      <section class="briefing-card">
        <div style="display:flex;align-items:center;gap:8px;margin-bottom:14px;">
          <span style="font-size:18px;">✨</span>
          <h2 style="font-size:15px;font-weight:900;color:#1c362a;margin:0;">${esc(t().aiBriefingTitle)}</h2>
        </div>

        <div class="briefing-part">
          <h3>${esc(t().whatHappenedTitle)}</h3>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;">
            <span class="inv-pill info">Gross Sales: ${money(briefing.whatHappened.grossSalesEtb)}</span>
            ${(briefing.whatHappened.cashExpensesEtb || 0) > 0 ? `<span class="inv-pill warn">Expenses: -${money(briefing.whatHappened.cashExpensesEtb || 0)}</span>` : ''}
            ${(briefing.whatHappened.voidedSalesCount || 0) > 0 ? `<span class="inv-pill crit">Voids: ${briefing.whatHappened.voidedSalesCount}</span>` : ''}
            ${marginPillsHtml}
            <span class="inv-pill info">Growth vs 7-Day: ${briefing.whatHappened.salesGrowthVs7dayAvgPct > 0 ? '+' : ''}${briefing.whatHappened.salesGrowthVs7dayAvgPct}%</span>
            <span class="inv-pill ${briefing.whatHappened.varianceStatus === 'BALANCED' ? 'info' : 'crit'}">Status: ${esc(briefing.whatHappened.varianceStatus)}</span>
          </div>
          <div class="briefing-narrative">${esc(briefing.whyItHappened.tenderMixNarrative)}</div>
        </div>

        <div class="briefing-part">
          <h3>${esc(t().whyItHappenedTitle)}</h3>
          <div class="briefing-narrative">${esc(briefing.whyItHappened.cashVarianceNarrative)}</div>
          ${briefing.whyItHappened.expenseInsightNarrative ? `<div class="briefing-narrative">${esc(briefing.whyItHappened.expenseInsightNarrative)}</div>` : ''}
          ${briefing.whyItHappened.grossMarginNarrative ? `<div class="briefing-narrative">${esc(briefing.whyItHappened.grossMarginNarrative)}</div>` : ''}
          <div class="briefing-narrative">${esc(briefing.whyItHappened.creditExpansionNarrative)}</div>
          <div style="margin-top:10px;">
            <p style="font-size:11px;font-weight:800;color:#3d5246;margin-bottom:6px;">TOP REVENUE SKUs TODAY:</p>
            ${topSKUsHtml}
          </div>
        </div>

        <div class="briefing-part">
          <h3>${esc(t().whatToDoTomorrowTitle)}</h3>
          <div style="margin-top:8px;">${actionItemsHtml}</div>
          ${briefingMarginAlertsHtml}
          ${briefingBatchAlertsHtml}
        </div>
      </section>
    `;

    const ethCloseDate = formatBilingualDate(new Date(preview.shiftDate || Date.now()));
    shell(`
      <section class="intro-card">
        <span class="eyebrow">${esc(t().closeKicker)} · 📅 ${esc(ethCloseDate)}</span>
        <h2>${esc(t().dailyClose)}</h2>
        <p>${esc(t().dailyCloseSub)}</p>
      </section>
      ${summaryCards}
      ${reconciliationSection}
      ${briefingSection}
    `, t().dailyClose, `${t().dailyCloseSub} · ${ethCloseDate}`);

    document.querySelector('#close-record-expense-btn')?.addEventListener('click', () => {
      openRecordExpenseDrawer(() => { renderDailyClose(); });
    });

    // Event listeners if form is present
    if (!preview.isAlreadyClosed) {
      const countedInput = document.querySelector<HTMLInputElement>('#counted-cash-input');
      const varBadge = document.querySelector<HTMLElement>('#close-variance-badge');
      const reasonRow = document.querySelector<HTMLElement>('#variance-reason-row');
      const reasonInput = document.querySelector<HTMLInputElement>('#variance-reason-note');
      const rbacWarning = document.querySelector<HTMLElement>('#variance-rbac-warning');
      const submitBtn = document.querySelector<HTMLButtonElement>('#submit-daily-close-btn');
      const feedback = document.querySelector<HTMLElement>('#daily-close-feedback');

      const recalcVariance = () => {
        const counted = Number(countedInput?.value || 0);
        const expected = preview.expectedCashEtb;
        const diff = Math.round((counted - expected) * 100) / 100;

        if (varBadge) {
          if (Math.abs(diff) < 0.01) {
            varBadge.className = 'variance-badge balanced';
            varBadge.innerHTML = `<span>${esc(t().balancedBadge)}</span><strong>0.00 ETB</strong>`;
            if (reasonRow) reasonRow.style.display = 'none';
          } else if (diff < 0) {
            varBadge.className = 'variance-badge short';
            varBadge.innerHTML = `<span>${esc(t().shortBadge)}</span><strong>-${money(Math.abs(diff))}</strong>`;
            if (reasonRow) reasonRow.style.display = 'block';
          } else {
            varBadge.className = 'variance-badge over';
            varBadge.innerHTML = `<span>${esc(t().overBadge)}</span><strong>+${money(diff)}</strong>`;
            if (reasonRow) reasonRow.style.display = 'block';
          }
        }

        if (rbacWarning) {
          rbacWarning.style.display = Math.abs(diff) > 50.00 ? 'block' : 'none';
        }
      };

      countedInput?.addEventListener('input', recalcVariance);

      document.querySelector<HTMLFormElement>('#daily-close-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const counted = Number(countedInput?.value || 0);
        const diff = Math.round((counted - preview.expectedCashEtb) * 100) / 100;
        const note = (reasonInput?.value || '').trim();

        if (Math.abs(diff) > 50.00 && !note) {
          if (feedback) feedback.textContent = t().varianceNoteRequired;
          return;
        }

        if (submitBtn) submitBtn.disabled = true;
        if (feedback) feedback.textContent = '';

        const idempotencyKey = (typeof crypto !== 'undefined' && crypto.randomUUID) ? crypto.randomUUID() : 'close-' + Date.now() + '-' + Math.random().toString(36).slice(2, 9);

        const payload: DailyCloseSubmitInput = {
          idempotencyKey,
          shiftDate: preview.shiftDate,
          countedCashEtb: counted,
          varianceReasonNote: note || undefined,
        };

        try {
          if (!navigator.onLine) {
            await addOutboxItem({
              actionType: 'daily_close.submit',
              endpoint: '/api/v1/daily-close/submit',
              method: 'POST',
              payload,
              idempotencyKey,
              description: `Daily Close: ${preview.shiftDate} (${counted} ETB)`,
            });
            await updateSyncPillUI();
            if (feedback) feedback.textContent = t().offlineSaved;
            window.setTimeout(() => renderDailyClose(), 1200);
            return;
          }

          await api.submitDailyClose(payload);
          renderDailyClose();
        } catch (err) {
          if (feedback) {
            feedback.style.color = '#9b3d32';
            feedback.textContent = message(err);
          }
          if (submitBtn) submitBtn.disabled = false;
        }
      });
    }
  } catch (error) {
    showError(message(error), renderDailyClose, t().dailyClose);
  }
}


async function renderPOS() {
  if (posCart.length === 0 && !cartDraftRestored) {
    cartDraftRestored = true;
    try {
      const draft = await getDraftState('pos_active_draft');
      if (draft && draft.cart && draft.cart.length > 0) {
        posCart = draft.cart.map((c) => ({
          product: {
            id: c.product.id,
            sku: c.product.sku,
            barcode: c.product.barcode || null,
            name: c.product.name,
            baseUom: c.product.baseUom || 'unit',
            sellingPriceEtb: c.product.sellingPriceEtb,
            costPriceEtb: c.product.costPriceEtb || 0,
            onHand: c.product.onHand || 0,
          },
          quantity: c.quantity,
        }));
        if (draft.isCreditSale) posDefaultToCredit = true;
      }
    } catch (err) {
      console.warn('Failed to restore draft cart:', err);
    }
  }

  const cartTotalETB = posCart.reduce((sum, item) => sum + (item.product.sellingPriceEtb * item.quantity), 0);
  const totalItems = posCart.reduce((sum, item) => sum + item.quantity, 0);
  const allRecent = await getRecentReceipts(8).catch(() => []);
  const posRecent = allRecent.filter((r) => r.receiptType === 'pos').slice(0, 5);

  const cartRows = posCart.length
    ? posCart.map((item) => `
      <div class="pos-cart-row">
        <div class="pos-item-details">
          <h4>${esc(item.product.name)}</h4>
          <p>${esc(item.product.sku)}${item.product.barcode ? ` · ${esc(item.product.barcode)}` : ''} · ${money(item.product.sellingPriceEtb)}</p>
        </div>
        <div class="pos-qty-stepper">
          <button type="button" data-pos-dec="${esc(item.product.id)}">-</button>
          <span>${item.quantity}</span>
          <button type="button" data-pos-inc="${esc(item.product.id)}">+</button>
        </div>
        <strong style="margin-left:12px;font-size:13px;color:var(--green-dark);">${money(item.product.sellingPriceEtb * item.quantity)}</strong>
      </div>
    `).join('')
    : `<div class="empty-state" style="margin:20px 16px;">
        <span class="state-icon">🛒</span>
        <h2>${esc(t().pos)}</h2>
        <p>${esc(t().cartEmpty)}</p>
       </div>`;

  const stickyBar = posCart.length ? `
    <div class="pos-sticky-bar">
      <div class="pos-bar-total">
        <small>${totalItems} ${state.lang === 'am' ? 'እቃዎች' : 'items'}</small>
        <strong>${money(cartTotalETB)}</strong>
      </div>
      <div style="display:flex;gap:8px;">
        <button id="pos-clear-btn" class="button quiet" type="button" style="height:44px;padding:0 14px;">${esc(t().clearCart)}</button>
        <button id="pos-checkout-btn" class="pos-checkout-btn" type="button">${esc(t().checkout)} ${icon('arrow')}</button>
      </div>
    </div>
  ` : '';

  const verifyPosLabel = state.lang === 'am' ? '📲 SMS ሽያጭ / 💳 QR' : '📲 SMS Sale / 💳 Verify QR';
  const creditPosLabel = state.lang === 'am' ? '➕ የብድር ሽያጭ' : '➕ Credit Sale';
  const content = `
    <section class="section-block" style="padding-top:0;">
      <div class="quick-actions-bar" style="margin-bottom:10px;">
        <button class="quick-action-btn" id="pos-verify-btn" type="button">${verifyPosLabel}</button>
        <button class="quick-action-btn" id="pos-credit-sale-btn" type="button">${creditPosLabel}</button>
      </div>
      <div class="pos-scan-box">
        <input id="pos-barcode-input" class="pos-scan-input" placeholder="${esc(t().scanOrSearch)}" autocomplete="off" autofocus>
        <button id="pos-scan-submit" class="pos-scan-btn" type="button" title="Lookup">🔍</button>
        <button id="pos-scan-camera-btn" class="btn-scan-cam" type="button">📷 ${esc(t().scanCamera)}</button>
      </div>
      <p id="pos-scan-feedback" class="form-feedback" style="margin:0 16px 12px;"></p>

      <div class="pos-cart-list">
        ${cartRows}
        ${renderRecentReceiptsSection(posRecent)}
      </div>
      ${stickyBar}
    </section>
  `;

  shell(content, t().pos, t().posSub);
  attachRecentReceiptListeners();
  document.querySelector('#pos-verify-btn')?.addEventListener('click', () => openDualPaymentSyncDrawer('sms'));
  document.querySelector('#pos-credit-sale-btn')?.addEventListener('click', () => {
    if (posCart.length > 0) {
      void openSplitPaymentDrawer(cartTotalETB, true);
    } else {
      posDefaultToCredit = true;
      const fb = document.querySelector<HTMLElement>('#pos-scan-feedback');
      if (fb) {
        fb.style.color = 'var(--green-dark)';
        fb.textContent = state.lang === 'am' ? 'ዕቃዎችን ይጨምሩ — ክፍያ በብድር ይከፈታል።' : 'Scan or add items — Checkout will default to Customer Credit.';
      }
      document.querySelector<HTMLInputElement>('#pos-barcode-input')?.focus();
    }
  });

  const barcodeInput = document.querySelector<HTMLInputElement>('#pos-barcode-input');
  const scanSubmit = document.querySelector<HTMLButtonElement>('#pos-scan-submit');
  const scanCameraBtn = document.querySelector<HTMLButtonElement>('#pos-scan-camera-btn');
  const feedback = document.querySelector<HTMLElement>('#pos-scan-feedback');

  const handleLookup = async (codeToLookup?: string) => {
    const code = (codeToLookup || barcodeInput?.value || '').trim();
    if (!code) return;
    if (feedback) feedback.textContent = '';
    try {
      // 1. Fast local IndexedDB lookup (<50ms)
      const localProd = await findProductByCode(code);
      let prod: POSProductLookup;
      if (localProd) {
        prod = {
          id: localProd.id,
          sku: localProd.sku,
          barcode: localProd.barcode,
          name: localProd.name,
          baseUom: 'unit',
          sellingPriceEtb: localProd.retailPriceSantim / 100,
          costPriceEtb: localProd.costPriceSantim / 100,
          onHand: localProd.quantityOnHand,
        };
      } else {
        // 2. Fallback to API if online
        prod = await api.posProductLookup(code);
        await saveProducts([{
          id: prod.id,
          sku: prod.sku,
          barcode: prod.barcode || '',
          name: prod.name,
          retailPriceSantim: Math.round(prod.sellingPriceEtb * 100),
          retailPriceEtb: prod.sellingPriceEtb,
          costPriceSantim: Math.round(prod.costPriceEtb * 100),
          quantityOnHand: prod.onHand,
          minStockLevel: 0,
          updatedAt: new Date().toISOString(),
        }]);
      }

      const existing = posCart.find((p) => p.product.id === prod.id);
      if (existing) {
        existing.quantity += 1;
      } else {
        posCart.push({ product: prod, quantity: 1 });
      }
      void persistCartDraft();
      if (barcodeInput) {
        barcodeInput.value = '';
        barcodeInput.focus();
      }
      renderPOS();
    } catch (err) {
      if (feedback) feedback.textContent = message(err);
    }
  };

  scanSubmit?.addEventListener('click', () => void handleLookup());
  scanCameraBtn?.addEventListener('click', () => {
    openCameraBarcodeScanner((scannedCode) => {
      void handleLookup(scannedCode);
    });
  });
  barcodeInput?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      void handleLookup();
    }
  });

  document.querySelectorAll<HTMLButtonElement>('[data-pos-inc]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const pid = btn.dataset.posInc;
      const item = posCart.find((p) => p.product.id === pid);
      if (item) {
        item.quantity += 1;
        void persistCartDraft();
        renderPOS();
      }
    });
  });

  document.querySelectorAll<HTMLButtonElement>('[data-pos-dec]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const pid = btn.dataset.posDec;
      const item = posCart.find((p) => p.product.id === pid);
      if (item) {
        item.quantity -= 1;
        if (item.quantity <= 0) {
          posCart = posCart.filter((p) => p.product.id !== pid);
        }
        void persistCartDraft();
        renderPOS();
      }
    });
  });

  document.querySelector<HTMLButtonElement>('#pos-clear-btn')?.addEventListener('click', () => {
    posCart = [];
    void clearDraftState('pos_active_draft');
    renderPOS();
  });

  document.querySelector<HTMLButtonElement>('#pos-checkout-btn')?.addEventListener('click', () => {
    openSplitPaymentDrawer(cartTotalETB);
  });
}

async function openSplitPaymentDrawer(cartTotalETB: number, defaultToCredit = false) {
  const useCreditDefault = defaultToCredit || posDefaultToCredit;
  posDefaultToCredit = false;
  if (!state.shops.length) {
    try {
      state.shops = await api.getOverdueShops();
    } catch {
      const cached = await getAllCustomers();
      state.shops = cached.map((c) => ({
        id: c.id,
        name: c.name,
        owed: c.openBalanceSantim / 100,
        overdue: c.openBalanceSantim / 100,
        overdueDays: 0,
        daysOverdue: 0,
        phone: c.phone || '',
        telegram: '',
        riskTier: 'low',
        lastSale: '',
        creditLimit: 0,
      }));
    }
  }

  const existing = document.querySelector('#split-payment-backdrop');
  if (existing) existing.remove();

  const shopOptions = state.shops.map((s) => `<option value="${esc(s.id)}">${esc(s.name)} (${money(s.owed)} owed)</option>`).join('');

  const drawerHtml = `
    <div class="drawer-backdrop" id="split-payment-backdrop">
      <div class="drawer" role="dialog" aria-modal="true">
        <div class="drawer-header">
          <div>
            <span class="eyebrow">${esc(t().brand)} · ${esc(t().pos)}</span>
            <h3>${esc(t().splitTitle)}</h3>
            <p>${esc(t().splitSub)}</p>
          </div>
          <button class="drawer-close" id="split-close" type="button">✕</button>
        </div>

        <div style="background:#eaf5ee;padding:12px 14px;border-radius:12px;margin-bottom:14px;display:flex;justify-content:space-between;align-items:center;">
          <span style="font-size:12px;font-weight:800;color:#1e4c36;">${esc(t().totalOwed)}</span>
          <strong style="font-size:18px;color:var(--green-dark);">${money(cartTotalETB)}</strong>
        </div>

        <form id="split-form" novalidate>
          <div class="split-tender-row">
            <label>💵 ${esc(t().cash)}</label>
            <input id="split-cash" type="number" step="0.01" min="0" value="${useCreditDefault ? 0 : cartTotalETB}" placeholder="0.00">
          </div>

          <div class="split-tender-row">
            <label>📱 ${esc(t().telebirr)}</label>
            <input id="split-tb" type="number" step="0.01" min="0" value="0" placeholder="0.00">
          </div>
          <div style="margin:-4px 0 10px 95px;">
            <input id="split-tb-ref" type="text" placeholder="Telebirr Tx #" style="width:100%;height:38px;border:1px solid #cbd8ce;border-radius:8px;padding:0 10px;font-size:12px;">
          </div>

          <div class="split-tender-row">
            <label>🏦 ${esc(t().cbe)}</label>
            <input id="split-cbe" type="number" step="0.01" min="0" value="0" placeholder="0.00">
          </div>
          <div style="margin:-4px 0 10px 95px;">
            <input id="split-cbe-ref" type="text" placeholder="CBE Birr Tx #" style="width:100%;height:38px;border:1px solid #cbd8ce;border-radius:8px;padding:0 10px;font-size:12px;">
          </div>

          <div class="split-tender-row">
            <label>📋 Credit Tab</label>
            <input id="split-credit" type="number" step="0.01" min="0" value="${useCreditDefault ? cartTotalETB : 0}" placeholder="0.00">
          </div>
          <div id="split-credit-shop-container" style="margin:-4px 0 12px 95px;display:flex;gap:6px;align-items:center;">
            <select id="split-shop-id" style="flex:1;min-width:0;height:40px;border:1px solid #cbd8ce;border-radius:8px;padding:0 10px;font-size:12px;background:#fff;">
              <option value="">-- Walk-in Customer (Optional) --</option>
              ${shopOptions}
            </select>
            <button id="split-new-customer-btn" type="button" class="quick-action-btn" style="min-height:40px;padding:0 10px;font-size:11px;">+ New</button>
          </div>
          <div id="split-credit-limit-info" class="credit-limit-info" style="display:none;"></div>

          <div id="tender-diff-display" class="tender-diff-badge balanced">
            <span>${esc(t().tenderBalanced)}</span>
            <strong>0.00 ETB</strong>
          </div>

          <p class="form-feedback" id="split-feedback" role="status" aria-live="polite"></p>

          <button id="split-submit" class="button primary full" type="submit" style="margin-top:12px;">
            ${icon('check')} ${esc(t().completePOSSale)}
          </button>
        </form>
      </div>
    </div>
  `;

  document.body.insertAdjacentHTML('beforeend', drawerHtml);

  const backdrop = document.querySelector<HTMLElement>('#split-payment-backdrop');
  const closeBtn = document.querySelector<HTMLButtonElement>('#split-close');
  const cashInput = document.querySelector<HTMLInputElement>('#split-cash');
  const tbInput = document.querySelector<HTMLInputElement>('#split-tb');
  const tbRefInput = document.querySelector<HTMLInputElement>('#split-tb-ref');
  const cbeInput = document.querySelector<HTMLInputElement>('#split-cbe');
  const cbeRefInput = document.querySelector<HTMLInputElement>('#split-cbe-ref');
  const creditInput = document.querySelector<HTMLInputElement>('#split-credit');
  const creditShopContainer = document.querySelector<HTMLElement>('#split-credit-shop-container');
  const shopSelect = document.querySelector<HTMLSelectElement>('#split-shop-id');
  const limitInfoEl = document.querySelector<HTMLElement>('#split-credit-limit-info');
  const splitNewCustBtn = document.querySelector<HTMLButtonElement>('#split-new-customer-btn');
  const updateCreditLimitBanner = () => {
    if (!limitInfoEl || !shopSelect) return;
    const selected = state.shops.find((s) => s.id === shopSelect.value);
    if (!selected) {
      limitInfoEl.style.display = 'none';
      return;
    }
    const creditVal = Number(creditInput?.value || 0);
    const hasLimit = selected.creditLimitEtb != null;
    const avail = hasLimit ? Math.max(0, (selected.creditLimitEtb as number) - selected.owed) : null;
    const exceeded = hasLimit && creditVal > (avail as number) + 0.01;
    limitInfoEl.style.display = 'block';
    limitInfoEl.className = `credit-limit-info${exceeded ? ' exceeded' : ''}`;
    limitInfoEl.innerHTML = hasLimit
      ? `Owed: <strong>${money(selected.owed)}</strong> · Limit: <strong>${money(selected.creditLimitEtb as number)}</strong> · Available: <strong>${money(avail as number)}</strong>${exceeded ? '<br>⚠️ Exceeds credit limit (Owner/Manager override required)' : ''}`
      : `Owed: <strong>${money(selected.owed)}</strong> · Limit: <strong>Unlimited</strong>`;
  };
  shopSelect?.addEventListener('change', updateCreditLimitBanner);
  creditInput?.addEventListener('input', updateCreditLimitBanner);
  if (useCreditDefault) {
    shopSelect?.focus();
  }
  splitNewCustBtn?.addEventListener('click', () => {
    openCreateCustomerDrawer((createdShop) => {
      if (shopSelect) {
        const opt = document.createElement('option');
        opt.value = createdShop.id;
        opt.textContent = `${createdShop.name} (0.00 ETB owed)`;
        shopSelect.appendChild(opt);
        shopSelect.value = createdShop.id;
        updateCreditLimitBanner();
      }
    });
  });
  const diffBadge = document.querySelector<HTMLElement>('#tender-diff-display');
  const submitBtn = document.querySelector<HTMLButtonElement>('#split-submit');
  const feedback = document.querySelector<HTMLElement>('#split-feedback');

  const closeDrawer = () => backdrop?.remove();
  closeBtn?.addEventListener('click', closeDrawer);
  backdrop?.addEventListener('click', (e) => {
    if (e.target === backdrop) closeDrawer();
  });

  const recalcDiff = () => {
    const cash = Number(cashInput?.value || 0);
    const tb = Number(tbInput?.value || 0);
    const cbe = Number(cbeInput?.value || 0);
    const credit = Number(creditInput?.value || 0);

    const tenderSum = cash + tb + cbe + credit;
    const diff = Math.round((cartTotalETB - tenderSum) * 100) / 100;

    if (diffBadge) {
      if (Math.abs(diff) < 0.01) {
        diffBadge.className = 'tender-diff-badge balanced';
        diffBadge.innerHTML = `<span>${esc(t().tenderBalanced)}</span><strong>${money(tenderSum)}</strong>`;
        if (submitBtn) submitBtn.disabled = false;
      } else if (diff > 0) {
        diffBadge.className = 'tender-diff-badge';
        diffBadge.innerHTML = `<span>${esc(t().tenderRemaining)}</span><strong>${money(diff)}</strong>`;
        if (submitBtn) submitBtn.disabled = true;
      } else {
        diffBadge.className = 'tender-diff-badge';
        diffBadge.innerHTML = `<span>Over-allocated</span><strong>${money(Math.abs(diff))}</strong>`;
        if (submitBtn) submitBtn.disabled = true;
      }
    }
  };

  [cashInput, tbInput, cbeInput, creditInput].forEach((inp) => {
    inp?.addEventListener('input', recalcDiff);
  });

  document.querySelector<HTMLFormElement>('#split-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const cash = Number(cashInput?.value || 0);
    const tb = Number(tbInput?.value || 0);
    const cbe = Number(cbeInput?.value || 0);
    const credit = Number(creditInput?.value || 0);

    const tenders = [];
    if (cash > 0) tenders.push({ paymentMethod: 'cash', amount: cash });
    if (tb > 0) tenders.push({ paymentMethod: 'telebirr', amount: tb, reference: (tbRefInput?.value || '').trim() || undefined });
    if (cbe > 0) tenders.push({ paymentMethod: 'cbe', amount: cbe, reference: (cbeRefInput?.value || '').trim() || undefined });
    if (credit > 0) tenders.push({ paymentMethod: 'credit', amount: credit });

    const selectedShopId = shopSelect?.value || undefined;
    if (credit > 0 && !selectedShopId) {
      if (feedback) feedback.textContent = state.lang === 'am' ? 'እባክዎ ለብድር ሱቅ ይምረጡ።' : 'Please select a customer shop for the credit tab.';
      return;
    }

    if (submitBtn) submitBtn.disabled = true;
    if (feedback) feedback.textContent = '';

    const idempotencyKey = (typeof crypto !== 'undefined' && crypto.randomUUID) ? crypto.randomUUID() : 'pos-' + Date.now() + '-' + Math.random().toString(36).slice(2, 9);

    const cartSnapshot = posCart.map((item) => ({ ...item }));
    const payload: POSCheckoutInput = {
      idempotencyKey,
      items: cartSnapshot.map((item) => ({
        productId: item.product.id,
        quantity: item.quantity,
        unitPrice: item.product.sellingPriceEtb,
      })),
      tenders,
      shopId: selectedShopId,
    };

    try {
      const customers = await getAllCustomers();
      const matchedCustomer = selectedShopId ? customers.find((c) => c.id === selectedShopId) : undefined;
      const matchedShop = selectedShopId ? state.shops.find((s) => s.id === selectedShopId) : undefined;
      const customerName = matchedCustomer?.name || matchedShop?.name || 'Walk-in Retail Customer';
      const customerPhone = matchedCustomer?.phone || matchedShop?.phone || null;
      const shopNameDisplay = state.user?.tenantName || t().brand;
      const priorCustSantim = matchedCustomer ? matchedCustomer.openBalanceSantim : etbToSantimExact(matchedShop?.owed || 0);
      const creditSantim = etbToSantimExact(credit);
      const afterCustSantim = priorCustSantim + creditSantim;

      if (!navigator.onLine) {
        await addOutboxItem({
          actionType: 'pos.checkout',
          endpoint: '/api/v1/pos/checkout',
          method: 'POST',
          payload,
          idempotencyKey,
          description: `POS Sale: ${cartSnapshot.reduce((sum, item) => sum + item.quantity, 0)} items (${money(cartTotalETB)})`,
        });
        // Optimistically deduct local stock in IndexedDB
        for (const item of cartSnapshot) {
          await deductLocalStock(item.product.id, item.quantity);
        }
        // Optimistically update customer balance if credit was used
        if (credit > 0 && selectedShopId) {
          await updateLocalCustomerBalance(selectedShopId, creditSantim);
        }
        await updateSyncPillUI();

        const offlineRcp = buildPosReceiptOffline({
          idempotencyKey,
          shopName: shopNameDisplay,
          customerId: selectedShopId || null,
          customerName,
          customerPhone,
          items: cartSnapshot.map((it) => ({
            productId: it.product.id,
            sku: it.product.sku,
            name: it.product.name,
            quantity: it.quantity,
            uom: it.product.baseUom,
            unitPriceSantim: etbToSantimExact(it.product.sellingPriceEtb),
          })),
          tenders: tenders.map((td) => ({
            paymentMethod: td.paymentMethod,
            amountSantim: etbToSantimExact(td.amount),
            reference: td.reference || null,
          })),
          customerOpenBalanceAfterSantim: afterCustSantim,
          isOfflineGenerated: true,
        });
        await saveRecentReceipt(offlineRcp);

        if (feedback) feedback.textContent = t().offlineSaved;
        window.setTimeout(async () => {
          posCart = [];
          void clearDraftState('pos_active_draft');
          closeDrawer();
          await renderPOS();
          openReceiptModal(offlineRcp);
        }, 450);
        return;
      }

      const res = await api.posCheckout(payload);
      let finalReceipt: BilingualReceipt;
      try {
        const dto = await api.getPosReceipt(res.invoiceId);
        finalReceipt = posReceiptFromApi(dto, idempotencyKey);
      } catch {
        finalReceipt = buildPosReceiptOffline({
          idempotencyKey,
          invoiceId: res.invoiceId,
          receiptNumber: res.invoiceNumber,
          shopName: shopNameDisplay,
          customerId: selectedShopId || null,
          customerName,
          customerPhone,
          items: cartSnapshot.map((it) => ({
            productId: it.product.id,
            sku: it.product.sku,
            name: it.product.name,
            quantity: it.quantity,
            uom: it.product.baseUom,
            unitPriceSantim: etbToSantimExact(it.product.sellingPriceEtb),
          })),
          tenders: tenders.map((td) => ({
            paymentMethod: td.paymentMethod,
            amountSantim: etbToSantimExact(td.amount),
            reference: td.reference || null,
          })),
          customerOpenBalanceAfterSantim: afterCustSantim,
          isOfflineGenerated: false,
        });
      }
      await saveRecentReceipt(finalReceipt);

      if (feedback) {
        feedback.style.color = 'var(--green-dark)';
        feedback.textContent = `${t().posSuccess} (${res.invoiceNumber})`;
      }
      window.setTimeout(async () => {
        posCart = [];
        void clearDraftState('pos_active_draft');
        closeDrawer();
        await renderPOS();
        openReceiptModal(finalReceipt);
      }, 400);
    } catch (err) {
      if (feedback) {
        feedback.style.color = '#9b3d32';
        feedback.textContent = message(err);
      }
      if (submitBtn) submitBtn.disabled = false;
    }
  });
}



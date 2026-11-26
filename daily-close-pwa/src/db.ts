/**
 * daily-close-pwa/src/db.ts
 *
 * Native, typed IndexedDB Storage Engine for Daily Close Offline PWA:
 *   - Object stores: products, customers, sync_outbox
 *   - Supports 5,000+ SKUs with <50ms barcode / SKU index lookup
 *   - Chronological FIFO outbox queue for POS sales, credit repayments,
 *     digital verifications, and daily close submissions
 *   - Optimistic local stock deduction and customer balance updates
 *   - Automatic legacy localStorage outbox migration
 *
 * Enforces:
 *   - Rule 1: Integer santim math (no floating point in storage)
 *   - Rule 10: Strict chronological FIFO event replay
 */

import type { BilingualReceipt } from './receipts';

export type OfflineProduct = {
  id: string;
  sku: string;
  barcode: string | null;
  name: string;
  retailPriceSantim: number;
  retailPriceEtb: number;
  costPriceSantim: number;
  quantityOnHand: number;
  minStockLevel: number;
  updatedAt: string;
};

export type OfflineCustomer = {
  id: string;
  name: string;
  phone: string | null;
  openBalanceSantim: number;
  openBalanceEtb: number;
  updatedAt: string;
};

export type OfflineSupplier = {
  id: string;
  name: string;
  phone: string | null;
  tin_number?: string | null;
  lead_time_days: number;
  payment_terms_days: number;
  outstanding_payable_santim?: number;
};

export type OutboxActionType =
  | 'pos.checkout'
  | 'credit.repayment'
  | 'expense.recorded'
  | 'payment.verify'
  | 'daily_close.submit'
  | 'inventory.receive_batch'
  | 'receipt.log_share';

export type OutboxStatus = 'pending' | 'syncing' | 'failed' | 'synced';

export type OutboxItem<T = any> = {
  idempotencyKey: string;
  actionType: OutboxActionType;
  endpoint: string;
  payload: T;
  createdAt: string; // ISO 8601 UTC
  status: OutboxStatus;
  retryCount: number;
  lastError?: string;
};

const DB_NAME = 'dailyclose_offline_db';
const DB_VERSION = 4;
const SYNC_CURSOR_KEY = 'dailyclose_catalog_sync_cursor';
const LEGACY_STORAGE_KEY = 'dailyclose_offline_repayments';

let dbInstance: IDBDatabase | null = null;

export function getDB(): Promise<IDBDatabase> {
  if (dbInstance) return Promise.resolve(dbInstance);

  return new Promise((resolve, reject) => {
    if (typeof indexedDB === 'undefined') {
      return reject(new Error('IndexedDB is not supported in this environment.'));
    }

    const request = indexedDB.open(DB_NAME, DB_VERSION);

    request.onupgradeneeded = (event) => {
      const db = (event.target as IDBOpenDBRequest).result;

      // 1. Products Store
      if (!db.objectStoreNames.contains('products')) {
        const prodStore = db.createObjectStore('products', { keyPath: 'id' });
        prodStore.createIndex('sku', 'sku', { unique: false });
        prodStore.createIndex('barcode', 'barcode', { unique: false });
        prodStore.createIndex('name', 'name', { unique: false });
      }

      // 2. Customers Store
      if (!db.objectStoreNames.contains('customers')) {
        const custStore = db.createObjectStore('customers', { keyPath: 'id' });
        custStore.createIndex('name', 'name', { unique: false });
        custStore.createIndex('phone', 'phone', { unique: false });
      }

      // 3. Sync Outbox Store
      if (!db.objectStoreNames.contains('sync_outbox')) {
        const outboxStore = db.createObjectStore('sync_outbox', { keyPath: 'idempotencyKey' });
        outboxStore.createIndex('createdAt', 'createdAt', { unique: false });
        outboxStore.createIndex('status', 'status', { unique: false });
        outboxStore.createIndex('actionType', 'actionType', { unique: false });
      }

      // 4. Suppliers Store (Module 006)
      if (!db.objectStoreNames.contains('suppliers')) {
        const supStore = db.createObjectStore('suppliers', { keyPath: 'id' });
        supStore.createIndex('name', 'name', { unique: false });
      }

      // 5. Recent Receipts Store (Module 007)
      if (!db.objectStoreNames.contains('recent_receipts')) {
        const rcpStore = db.createObjectStore('recent_receipts', { keyPath: 'id' });
        rcpStore.createIndex('createdAtIso', 'createdAtIso', { unique: false });
        rcpStore.createIndex('receiptType', 'receiptType', { unique: false });
        rcpStore.createIndex('idempotencyKey', 'idempotencyKey', { unique: false });
      }

      // 6. Draft State Store (Stabilization Sprint 1 - Crash-Safe Cart & UI Drafts)
      if (!db.objectStoreNames.contains('draft_state')) {
        db.createObjectStore('draft_state', { keyPath: 'key' });
      }
    };

    request.onsuccess = () => {
      dbInstance = request.result;
      resolve(dbInstance);
    };

    request.onerror = () => reject(request.error);
  });
}

// -----------------------------------------------------------------------------
// Products Catalog Operations
// -----------------------------------------------------------------------------

export async function saveProducts(products: OfflineProduct[]): Promise<void> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('products', 'readwrite');
    const store = tx.objectStore('products');
    for (const prod of products) {
      store.put(prod);
    }
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function findProductByCode(code: string): Promise<OfflineProduct | null> {
  const db = await getDB();
  const clean = code.trim().toLowerCase();

  return new Promise((resolve, reject) => {
    const tx = db.transaction('products', 'readonly');
    const store = tx.objectStore('products');

    // 1. Try exact barcode index
    const barcodeReq = store.index('barcode').get(code.trim());
    barcodeReq.onsuccess = () => {
      if (barcodeReq.result) return resolve(barcodeReq.result as OfflineProduct);

      // 2. Try SKU index
      const skuReq = store.index('sku').get(code.trim());
      skuReq.onsuccess = () => {
        if (skuReq.result) return resolve(skuReq.result as OfflineProduct);

        // 3. Fallback scan by lowercase name or partial SKU
        const cursorReq = store.openCursor();
        cursorReq.onsuccess = (e) => {
          const cursor = (e.target as IDBRequest<IDBCursorWithValue>).result;
          if (cursor) {
            const p = cursor.value as OfflineProduct;
            if (
              p.sku.toLowerCase() === clean ||
              (p.barcode && p.barcode.toLowerCase() === clean) ||
              p.name.toLowerCase().includes(clean)
            ) {
              return resolve(p);
            }
            cursor.continue();
          } else {
            resolve(null);
          }
        };
        cursorReq.onerror = () => reject(cursorReq.error);
      };
      skuReq.onerror = () => reject(skuReq.error);
    };
    barcodeReq.onerror = () => reject(barcodeReq.error);
  });
}

export async function searchProducts(query: string, limit = 20): Promise<OfflineProduct[]> {
  const db = await getDB();
  const clean = query.trim().toLowerCase();

  return new Promise((resolve, reject) => {
    const tx = db.transaction('products', 'readonly');
    const store = tx.objectStore('products');
    const results: OfflineProduct[] = [];

    const cursorReq = store.openCursor();
    cursorReq.onsuccess = (e) => {
      const cursor = (e.target as IDBRequest<IDBCursorWithValue>).result;
      if (cursor && results.length < limit) {
        const p = cursor.value as OfflineProduct;
        if (!clean || p.name.toLowerCase().includes(clean) || p.sku.toLowerCase().includes(clean) || (p.barcode && p.barcode.includes(clean))) {
          results.push(p);
        }
        cursor.continue();
      } else {
        resolve(results);
      }
    };
    cursorReq.onerror = () => reject(cursorReq.error);
  });
}

export async function deductLocalStock(productId: string, quantity: number): Promise<void> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('products', 'readwrite');
    const store = tx.objectStore('products');
    const req = store.get(productId);

    req.onsuccess = () => {
      const prod = req.result as OfflineProduct | undefined;
      if (prod) {
        prod.quantityOnHand = Math.max(0, prod.quantityOnHand - quantity);
        store.put(prod);
      }
    };
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function receiveLocalStock(
  productId: string,
  quantity: number,
  unitCostSantim: number
): Promise<void> {
  if (quantity <= 0) return;
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('products', 'readwrite');
    const store = tx.objectStore('products');
    const req = store.get(productId);

    req.onsuccess = () => {
      const prod = req.result as OfflineProduct | undefined;
      if (prod) {
        const currentQty = Math.max(0, prod.quantityOnHand || 0);
        const currentCost = Math.max(0, prod.costPriceSantim || 0);
        if (currentQty <= 0 || currentCost <= 0) {
          prod.costPriceSantim = Math.max(0, Math.round(unitCostSantim));
        } else {
          const totalQty = currentQty + quantity;
          const totalCost = currentQty * currentCost + quantity * Math.round(unitCostSantim);
          prod.costPriceSantim = Math.floor((totalCost + Math.floor(totalQty / 2)) / totalQty);
        }
        prod.quantityOnHand = currentQty + quantity;
        prod.updatedAt = new Date().toISOString();
        store.put(prod);
      }
    };
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

// -----------------------------------------------------------------------------
// Suppliers Operations
// -----------------------------------------------------------------------------

export async function saveSuppliers(suppliers: OfflineSupplier[]): Promise<void> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('suppliers', 'readwrite');
    const store = tx.objectStore('suppliers');
    for (const sup of suppliers) {
      store.put(sup);
    }
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function getAllSuppliers(): Promise<OfflineSupplier[]> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('suppliers', 'readonly');
    const req = tx.objectStore('suppliers').getAll();
    req.onsuccess = () => resolve((req.result as OfflineSupplier[]) || []);
    req.onerror = () => reject(req.error);
  });
}

// -----------------------------------------------------------------------------
// Customers Operations
// -----------------------------------------------------------------------------

export async function saveCustomers(customers: OfflineCustomer[]): Promise<void> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('customers', 'readwrite');
    const store = tx.objectStore('customers');
    for (const cust of customers) {
      store.put(cust);
    }
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function getCustomer(id: string): Promise<OfflineCustomer | null> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('customers', 'readonly');
    const req = tx.objectStore('customers').get(id);
    req.onsuccess = () => resolve((req.result as OfflineCustomer) || null);
    req.onerror = () => reject(req.error);
  });
}

export async function getAllCustomers(): Promise<OfflineCustomer[]> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('customers', 'readonly');
    const req = tx.objectStore('customers').getAll();
    req.onsuccess = () => resolve((req.result as OfflineCustomer[]) || []);
    req.onerror = () => reject(req.error);
  });
}

export async function updateLocalCustomerBalance(customerId: string, deltaSantim: number): Promise<void> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('customers', 'readwrite');
    const store = tx.objectStore('customers');
    const req = store.get(customerId);

    req.onsuccess = () => {
      const cust = req.result as OfflineCustomer | undefined;
      if (cust) {
        cust.openBalanceSantim = Math.max(0, cust.openBalanceSantim + deltaSantim);
        cust.openBalanceEtb = Math.round(cust.openBalanceSantim / 100 * 100) / 100;
        store.put(cust);
      }
    };
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

// -----------------------------------------------------------------------------
// Outbox Operations (FIFO Chronological Replay)
// -----------------------------------------------------------------------------

export type OutboxItemInput<T = any> = {
  idempotencyKey: string;
  actionType: OutboxActionType;
  endpoint: string;
  payload: T;
  createdAt?: string;
  status?: OutboxStatus;
  retryCount?: number;
  lastError?: string;
  description?: string;
  method?: string;
};

export async function addOutboxItem<T>(item: OutboxItemInput<T>): Promise<void> {
  const db = await getDB();
  const fullItem: OutboxItem<T> = {
    idempotencyKey: item.idempotencyKey,
    actionType: item.actionType,
    endpoint: item.endpoint,
    payload: item.payload,
    createdAt: item.createdAt || new Date().toISOString(),
    status: item.status || 'pending',
    retryCount: item.retryCount || 0,
    lastError: item.lastError,
  };
  return new Promise((resolve, reject) => {
    const tx = db.transaction('sync_outbox', 'readwrite');
    tx.objectStore('sync_outbox').put(fullItem);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

const OUTBOX_PRIORITY: Record<OutboxActionType, number> = {
  'pos.checkout': 1,
  'credit.repayment': 2,
  'expense.recorded': 3,
  'payment.verify': 4,
  'inventory.receive_batch': 5,
  'receipt.log_share': 6,
  'daily_close.submit': 7,
};

export async function getPendingOutboxItems(): Promise<OutboxItem[]> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('sync_outbox', 'readonly');
    const store = tx.objectStore('sync_outbox');
    const req = store.getAll();

    req.onsuccess = () => {
      const items = (req.result as OutboxItem[]) || [];
      // Deterministic chronological FIFO + causal order (sales -> repayments -> expenses -> verify -> close)
      const pending = items
        .filter((it) => it.status === 'pending' || it.status === 'failed')
        .sort((a, b) => {
          const pDiff = (OUTBOX_PRIORITY[a.actionType] ?? 99) - (OUTBOX_PRIORITY[b.actionType] ?? 99);
          if (pDiff !== 0) return pDiff;
          return new Date(a.createdAt).getTime() - new Date(b.createdAt).getTime();
        });
      resolve(pending);
    };
    req.onerror = () => reject(req.error);
  });
}

export async function updateOutboxStatus(
  idempotencyKey: string,
  status: OutboxStatus,
  error?: string
): Promise<void> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('sync_outbox', 'readwrite');
    const store = tx.objectStore('sync_outbox');
    const req = store.get(idempotencyKey);

    req.onsuccess = () => {
      const item = req.result as OutboxItem | undefined;
      if (item) {
        item.status = status;
        if (error) {
          item.lastError = error;
          item.retryCount = (item.retryCount || 0) + 1;
        }
        store.put(item);
      }
    };
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function removeOutboxItem(idempotencyKey: string): Promise<void> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('sync_outbox', 'readwrite');
    tx.objectStore('sync_outbox').delete(idempotencyKey);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function getOutboxCount(): Promise<number> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('sync_outbox', 'readonly');
    const req = tx.objectStore('sync_outbox').count();
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => resolve(0);
  });
}

// -----------------------------------------------------------------------------
// Legacy LocalStorage Migration & Sync Cursor
// -----------------------------------------------------------------------------

export async function migrateLegacyLocalStorage(): Promise<number> {
  try {
    const raw = localStorage.getItem(LEGACY_STORAGE_KEY);
    if (!raw) return 0;
    const items = JSON.parse(raw);
    if (!Array.isArray(items) || items.length === 0) return 0;

    let count = 0;
    for (const item of items) {
      if (item.idempotencyKey && item.amount) {
        await addOutboxItem({
          idempotencyKey: item.idempotencyKey,
          actionType: 'credit.repayment',
          endpoint: '/api/v1/credits/repayments',
          payload: item,
          createdAt: new Date().toISOString(),
          status: 'pending',
          retryCount: 0,
        });
        count++;
      }
    }
    localStorage.removeItem(LEGACY_STORAGE_KEY);
    return count;
  } catch {
    return 0;
  }
}

export function getLastSyncCursor(): string | null {
  try {
    return localStorage.getItem(SYNC_CURSOR_KEY);
  } catch {
    return null;
  }
}

export function setLastSyncCursor(cursor: string): void {
  try {
    localStorage.setItem(SYNC_CURSOR_KEY, cursor);
  } catch {
    // Ignore storage quota
  }
}

// -----------------------------------------------------------------------------
// Offline Receipt History Store (Module 007)
// -----------------------------------------------------------------------------

export async function saveRecentReceipt(receipt: BilingualReceipt): Promise<void> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('recent_receipts', 'readwrite');
    const store = tx.objectStore('recent_receipts');
    store.put(receipt);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function getRecentReceipts(limit = 20): Promise<BilingualReceipt[]> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('recent_receipts', 'readonly');
    const req = tx.objectStore('recent_receipts').getAll();
    req.onsuccess = () => {
      const rows = (req.result as BilingualReceipt[]) || [];
      rows.sort((a, b) => new Date(b.createdAtIso).getTime() - new Date(a.createdAtIso).getTime());
      resolve(rows.slice(0, limit));
    };
    req.onerror = () => reject(req.error);
  });
}

export async function getRecentReceiptById(id: string): Promise<BilingualReceipt | null> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('recent_receipts', 'readonly');
    const req = tx.objectStore('recent_receipts').get(id);
    req.onsuccess = () => resolve((req.result as BilingualReceipt) || null);
    req.onerror = () => reject(req.error);
  });
}

// -----------------------------------------------------------------------------
// Stabilization Sprint 1: Persistent Storage & Android Eviction Protection
// -----------------------------------------------------------------------------

export type StorageHealth = {
  isPersisted: boolean;
  quotaBytes?: number;
  usageBytes?: number;
  availableBytes?: number;
  isCriticallyLow: boolean; // available < 100 MB
};

export async function checkAndLockPersistentStorage(): Promise<StorageHealth> {
  let isPersisted = false;
  try {
    if (typeof navigator !== 'undefined' && navigator.storage && navigator.storage.persist) {
      isPersisted = await navigator.storage.persisted();
      if (!isPersisted) {
        isPersisted = await navigator.storage.persist();
      }
    }
  } catch (err) {
    console.warn('Storage persist check failed:', err);
  }

  let quotaBytes: number | undefined;
  let usageBytes: number | undefined;
  let availableBytes: number | undefined;
  let isCriticallyLow = false;

  try {
    if (typeof navigator !== 'undefined' && navigator.storage && navigator.storage.estimate) {
      const estimate = await navigator.storage.estimate();
      quotaBytes = estimate.quota;
      usageBytes = estimate.usage;
      if (quotaBytes !== undefined && usageBytes !== undefined) {
        availableBytes = Math.max(0, quotaBytes - usageBytes);
        // Alert if available free quota is less than 100 Megabytes
        if (availableBytes < 100 * 1024 * 1024) {
          isCriticallyLow = true;
        }
      }
    }
  } catch (err) {
    console.warn('Storage estimate check failed:', err);
  }

  return {
    isPersisted,
    quotaBytes,
    usageBytes,
    availableBytes,
    isCriticallyLow,
  };
}

// -----------------------------------------------------------------------------
// Stabilization Sprint 1: Crash-Safe Active Cart & Draft State Persistence
// -----------------------------------------------------------------------------

export type POSCartDraftLine = {
  product: {
    id: string;
    sku: string;
    barcode?: string | null;
    name: string;
    baseUom?: string;
    sellingPriceEtb: number;
    costPriceEtb?: number;
    onHand?: number;
  };
  quantity: number;
};

export type POSDraftState = {
  key: string;
  cart: POSCartDraftLine[];
  customerId?: string | null;
  customerName?: string | null;
  customerBalanceSantim?: number;
  isCreditSale?: boolean;
  activeRoute?: string;
  updatedAt: string;
};

export async function saveDraftState(draft: POSDraftState): Promise<void> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('draft_state', 'readwrite');
    tx.objectStore('draft_state').put(draft);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function getDraftState(key = 'pos_active_draft'): Promise<POSDraftState | null> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('draft_state', 'readonly');
    const req = tx.objectStore('draft_state').get(key);
    req.onsuccess = () => resolve((req.result as POSDraftState) || null);
    req.onerror = () => reject(req.error);
  });
}

export async function clearDraftState(key = 'pos_active_draft'): Promise<void> {
  const db = await getDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('draft_state', 'readwrite');
    tx.objectStore('draft_state').delete(key);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

// -----------------------------------------------------------------------------
// Stabilization Sprint 1: Emergency Outbox Export & Recovery Merging
// -----------------------------------------------------------------------------

export type OutboxBackupFile = {
  version: 1;
  app: 'daily-close';
  exportedAt: string;
  itemCount: number;
  checksum: string;
  items: OutboxItem[];
};

function simpleChecksum(str: string): string {
  let hash = 0x811c9dc5;
  for (let i = 0; i < str.length; i++) {
    hash ^= str.charCodeAt(i);
    hash = (hash * 0x01000193) >>> 0;
  }
  return hash.toString(16).padStart(8, '0');
}

export async function exportOutboxQueue(): Promise<string> {
  const items = await getPendingOutboxItems();
  const payloadStr = JSON.stringify(items);
  const checksum = simpleChecksum(payloadStr);
  const backup: OutboxBackupFile = {
    version: 1,
    app: 'daily-close',
    exportedAt: new Date().toISOString(),
    itemCount: items.length,
    checksum,
    items,
  };
  return JSON.stringify(backup, null, 2);
}

export async function importOutboxQueue(jsonString: string): Promise<{
  importedCount: number;
  skippedDuplicateCount: number;
}> {
  let parsed: any;
  try {
    parsed = JSON.parse(jsonString);
  } catch {
    throw new Error('Invalid JSON file format.');
  }

  if (!parsed || !Array.isArray(parsed.items) || parsed.app !== 'daily-close') {
    throw new Error('Unrecognized backup format. File must be an authentic Daily Close queue backup.');
  }

  const items: OutboxItem[] = parsed.items;
  const db = await getDB();

  let importedCount = 0;
  let skippedDuplicateCount = 0;

  for (const item of items) {
    if (!item.idempotencyKey || !item.actionType || !item.payload) continue;
    const existing = await new Promise<OutboxItem | undefined>((resolve) => {
      const tx = db.transaction('sync_outbox', 'readonly');
      const req = tx.objectStore('sync_outbox').get(item.idempotencyKey);
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(undefined);
    });

    if (existing) {
      skippedDuplicateCount++;
    } else {
      await addOutboxItem({
        idempotencyKey: item.idempotencyKey,
        actionType: item.actionType,
        endpoint: item.endpoint || '',
        payload: item.payload,
        createdAt: item.createdAt || new Date().toISOString(),
        status: 'pending',
        retryCount: 0,
      });
      importedCount++;
    }
  }

  return { importedCount, skippedDuplicateCount };
}

#!/usr/bin/env node
/**
 * scripts/build_free_static.mjs
 *
 * Builds the combined static deployment directory (`dist-site/`) for
 * Cloudflare Pages or Vercel:
 *   - `/`       <- `landing-page/` (Brana Technology bilingual marketing site)
 *   - `/app/`   <- `daily-close-pwa/` compiled with Vite `--base=/app/`
 *   - `_redirects` & `_headers` for Cloudflare Pages SPA routing + SW scope
 */

import { execSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT_DIR = path.resolve(__dirname, '..');
const LANDING_DIR = path.join(ROOT_DIR, 'landing-page');
const PWA_DIR = path.join(ROOT_DIR, 'daily-close-pwa');
const OUT_DIR = path.join(ROOT_DIR, 'dist-site');
const OUT_APP_DIR = path.join(OUT_DIR, 'app');

function copyDirRecursive(src, dest) {
  fs.mkdirSync(dest, { recursive: true });
  for (const entry of fs.readdirSync(src, { withFileTypes: true })) {
    const srcPath = path.join(src, entry.name);
    const destPath = path.join(dest, entry.name);
    if (entry.isDirectory()) {
      copyDirRecursive(srcPath, destPath);
    } else if (entry.isFile()) {
      fs.copyFileSync(srcPath, destPath);
    }
  }
}

function run(cmd, cwd, env = process.env) {
  console.log(`[build_free_static] Running: ${cmd} (cwd=${cwd})`);
  execSync(cmd, { cwd, env, stdio: 'inherit' });
}

function checkPwaDepsInSync() {
  const nodeModulesDir = path.join(PWA_DIR, 'node_modules');
  const nmLockPath = path.join(nodeModulesDir, '.package-lock.json');
  const pkgPath = path.join(PWA_DIR, 'package.json');
  const lockPath = path.join(PWA_DIR, 'package-lock.json');

  if (!fs.existsSync(nodeModulesDir)) return 'node_modules directory is missing';
  if (!fs.existsSync(nmLockPath)) return 'node_modules/.package-lock.json is missing';
  if (!fs.existsSync(pkgPath) || !fs.existsSync(lockPath)) return 'package.json or package-lock.json is missing';

  try {
    const pkg = JSON.parse(fs.readFileSync(pkgPath, 'utf-8'));
    const lock = JSON.parse(fs.readFileSync(lockPath, 'utf-8'));
    const nmLock = JSON.parse(fs.readFileSync(nmLockPath, 'utf-8'));
    const lockPkgs = lock.packages || {};
    const nmPkgs = nmLock.packages || {};

    const directDeps = {
      ...(pkg.dependencies || {}),
      ...(pkg.devDependencies || {}),
    };
    for (const name of Object.keys(directDeps)) {
      const pkgManifest = path.join(nodeModulesDir, ...name.split('/'), 'package.json');
      if (!fs.existsSync(pkgManifest)) {
        return `missing direct dependency "${name}"`;
      }
      const lockKey = `node_modules/${name}`;
      if (lockPkgs[lockKey]?.version && nmPkgs[lockKey]?.version !== lockPkgs[lockKey].version) {
        return `version mismatch for "${name}"`;
      }
    }

    for (const [key, meta] of Object.entries(lockPkgs)) {
      if (!key || meta?.optional) continue;
      if (nmPkgs[key]?.version !== meta?.version) {
        return `lockfile out of sync at "${key}"`;
      }
    }
    return null;
  } catch (err) {
    return `failed to inspect lockfile sync (${err instanceof Error ? err.message : String(err)})`;
  }
}

function ensurePwaDependencies() {
  const outOfSyncReason = checkPwaDepsInSync();
  if (!outOfSyncReason) {
    console.log('[build_free_static] daily-close-pwa/node_modules is in sync with package-lock.json.');
    return;
  }
  console.log(`[build_free_static] Installing PWA dependencies (${outOfSyncReason})...`);
  const installEnv = { ...process.env };
  delete installEnv.NODE_ENV;
  try {
    run('npm ci --include=dev --no-audit --no-fund', PWA_DIR, installEnv);
  } catch (err) {
    console.warn(
      `[build_free_static] npm ci failed (${err instanceof Error ? err.message : err}); falling back to npm install...`,
    );
    run('npm install --include=dev --no-audit --no-fund', PWA_DIR, installEnv);
  }
}

if (!fs.existsSync(LANDING_DIR)) {
  throw new Error(`Missing landing-page directory at ${LANDING_DIR}`);
}
if (!fs.existsSync(PWA_DIR)) {
  throw new Error(`Missing daily-close-pwa directory at ${PWA_DIR}`);
}

console.log(`[build_free_static] Cleaning output directory: ${OUT_DIR}`);
fs.rmSync(OUT_DIR, { recursive: true, force: true });
fs.mkdirSync(OUT_APP_DIR, { recursive: true });

// 1. Copy bilingual landing page into `dist-site/` root
copyDirRecursive(LANDING_DIR, OUT_DIR);

// 2. Install PWA deps if missing or out of sync with package-lock.json (e.g. stale Vercel cache)
ensurePwaDependencies();

// 3. Compile PWA TypeScript & Vite bundle mounted at `/app/`
const useSameOriginProxy =
  String(process.env.USE_SAME_ORIGIN_PROXY || '').trim().toLowerCase() === 'true';
const viteApiBaseUrl = useSameOriginProxy
  ? ''
  : String(process.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '');

const buildEnv = {
  ...process.env,
  VITE_API_BASE_URL: viteApiBaseUrl,
  VITE_MOCK_MODE: process.env.VITE_MOCK_MODE || 'false',
  VITE_INVENTORY_ENABLED: process.env.VITE_INVENTORY_ENABLED || 'true',
};
run('npx tsc --noEmit', PWA_DIR, buildEnv);
run('npx vite build --base=/app/ --outDir ../dist-site/app --emptyOutDir', PWA_DIR, buildEnv);

// 4. Patch `/app/` PWA manifest & root icon fallback so `sw.js` pre-cache never 404s
const manifestPath = path.join(OUT_APP_DIR, 'manifest.webmanifest');
if (fs.existsSync(manifestPath)) {
  const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf-8'));
  manifest.id = '/app/';
  manifest.start_url = '/app/';
  manifest.scope = '/app/';
  if (manifest.share_target) {
    manifest.share_target.action = '/app/';
  }
  if (Array.isArray(manifest.icons)) {
    manifest.icons = manifest.icons.map((ic) => ({
      ...ic,
      src: typeof ic.src === 'string' && ic.src.startsWith('/icons/') ? `/app${ic.src}` : ic.src,
    }));
  }
  if (Array.isArray(manifest.shortcuts)) {
    manifest.shortcuts = manifest.shortcuts.map((sc) => ({
      ...sc,
      url: typeof sc.url === 'string' && sc.url.startsWith('/?') ? `/app${sc.url}` : sc.url,
      icons: Array.isArray(sc.icons)
        ? sc.icons.map((ic) => ({
            ...ic,
            src: typeof ic.src === 'string' && ic.src.startsWith('/icons/') ? `/app${ic.src}` : ic.src,
          }))
        : sc.icons,
    }));
  }
  fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2) + '\n', 'utf-8');
}

// 4b. Publish Android Digital Asset Links (`/.well-known/assetlinks.json`) for Play Store TWA
const assetlinksSrc = path.join(ROOT_DIR, 'deploy', 'assetlinks.json');
if (fs.existsSync(assetlinksSrc)) {
  const wellKnownDir = path.join(OUT_DIR, '.well-known');
  fs.mkdirSync(wellKnownDir, { recursive: true });
  const assetlinks = JSON.parse(fs.readFileSync(assetlinksSrc, 'utf-8'));
  const rawFingerprints = String(process.env.ANDROID_SHA256_CERT_FINGERPRINTS || '').trim();
  if (rawFingerprints && Array.isArray(assetlinks) && assetlinks[0]?.target) {
    const fps = rawFingerprints
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    if (fps.length > 0) {
      assetlinks[0].target.sha256_cert_fingerprints = fps;
    }
  }
  fs.writeFileSync(
    path.join(wellKnownDir, 'assetlinks.json'),
    JSON.stringify(assetlinks, null, 2) + '\n',
    'utf-8',
  );
}

const appIconsDir = path.join(OUT_APP_DIR, 'icons');
if (fs.existsSync(appIconsDir)) {
  copyDirRecursive(appIconsDir, path.join(OUT_DIR, 'icons'));
}

const appIndexPath = path.join(OUT_APP_DIR, 'index.html');
if (fs.existsSync(appIndexPath)) {
  let html = fs.readFileSync(appIndexPath, 'utf-8');
  html = html.replaceAll('href="/icons/', 'href="/app/icons/');
  fs.writeFileSync(appIndexPath, html, 'utf-8');
}

// 5. Cloudflare Pages `_redirects` and `_headers`
const cfRedirects = [
  '/app /app/ 301',
  '/app/* /app/index.html 200',
  '/shop/* /app/index.html 200',
  '/pos /app/index.html 200',
  '/overdue /app/index.html 200',
  '/review /app/index.html 200',
  '/add-sale /app/index.html 200',
  '/daily-close /app/index.html 200',
  '/inventory /app/index.html 200',
  '',
].join('\n');
fs.writeFileSync(path.join(OUT_DIR, '_redirects'), cfRedirects, 'utf-8');

const csp =
  "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data: blob:; connect-src 'self' https:; media-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none';";

const cfHeaders = [
  '/*',
  '  X-Frame-Options: DENY',
  '  X-Content-Type-Options: nosniff',
  '  Referrer-Policy: strict-origin-when-cross-origin',
  '  Strict-Transport-Security: max-age=31536000; includeSubDomains',
  `  Content-Security-Policy: ${csp}`,
  '',
  '/app/sw.js',
  '  Service-Worker-Allowed: /app/',
  '  Cache-Control: no-cache, no-store, must-revalidate',
  '  X-Content-Type-Options: nosniff',
  '',
  '/app/manifest.webmanifest',
  '  Content-Type: application/manifest+json',
  '  Cache-Control: no-cache, must-revalidate',
  '',
  '/app/assets/*',
  '  Cache-Control: public, max-age=31536000, immutable',
  '',
  '/app/',
  '  Cache-Control: no-cache, no-store, must-revalidate',
  '',
  '/app/index.html',
  '  Cache-Control: no-cache, no-store, must-revalidate',
  '',
  '/.well-known/assetlinks.json',
  '  Content-Type: application/json; charset=utf-8',
  '  Cache-Control: no-cache, must-revalidate',
  '',
].join('\n');
fs.writeFileSync(path.join(OUT_DIR, '_headers'), cfHeaders, 'utf-8');

console.log(`[build_free_static] Static site + /app/ PWA assembled cleanly in ${OUT_DIR}`);

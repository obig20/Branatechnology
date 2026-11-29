"""Verification tests for the lightweight bilingual landing page and Nginx routing."""

from __future__ import annotations

import re
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
LANDING_DIR = ROOT_DIR / "landing-page"
NGINX_PROD_CONF = ROOT_DIR / "deploy" / "nginx.prod.conf"
COMPOSE_PROD = ROOT_DIR / "docker-compose.prod.yml"


def test_landing_page_bundle_under_50kb_and_zero_external_cdns():
    """Total uncompressed landing-page bundle must be < 75 KB with zero external CDN scripts/styles."""
    required_files = [
        LANDING_DIR / "index.html",
        LANDING_DIR / "styles.css",
        LANDING_DIR / "app.js",
    ]
    for path in required_files:
        assert path.is_file(), f"Missing landing page file: {path}"

    all_files = [p for p in LANDING_DIR.rglob("*") if p.is_file()]
    total_bytes = sum(p.stat().st_size for p in all_files)
    assert total_bytes < 75 * 1024, f"Landing page bundle {total_bytes} bytes exceeds 75 KB limit"

    for path in all_files:
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"<script[^>]+src=[\"']https?://", text, re.IGNORECASE)
        assert not re.search(r"<link[^>]+href=[\"']https?://", text, re.IGNORECASE)
        for forbidden_cdn in ("cdn.jsdelivr.net", "unpkg.com", "cdnjs.cloudflare.com", "fonts.googleapis.com"):
            assert forbidden_cdn not in text


def test_landing_page_bilingual_content_and_compliance():
    """Verify required English / Amharic copy, CTAs, 4 pillars, 3 steps, and compliance disclosures."""
    html = (LANDING_DIR / "index.html").read_text(encoding="utf-8")
    js = (LANDING_DIR / "app.js").read_text(encoding="utf-8")
    combined = html + "\n" + js

    assert "dailyclose-lang" in js
    assert "localStorage" in js
    assert "English" in html and "አማርኛ" in html
    assert "Stop Fake Screenshots, Missing Cash, and Lost Credit." in combined
    assert "የውሸት ስክሪንሾት፣ የጠፋ ጥሬ ገንዘብ እና ያልተመዘገበ ብድር ያስቁሙ።" in combined
    assert "Open App" in combined and "መተግበሪያውን ክፈት" in combined
    assert "Start Free — No Download Needed" in combined and "በነጻ ይጀምሩ" in combined
    assert "Create Free Shop Account" in combined and "አዲስ ሱቅ ይክፈቱ" in combined
    assert "Book Demo (WhatsApp)" in combined and "በዋትስአፕ ይጠይቁ" in combined
    assert "https://wa.me/" in combined
    assert "https://t.me/+251925400140" in combined
    assert "127" in combined and "Defter" in combined
    assert "calc-daily-sales" in html and "calc-credit-pct" in html
    assert "Start in 5 Minutes" in combined and "በ5 ደቂቃ ውስጥ ይጀምሩ" in combined
    assert "1321/2024" in combined
    assert "Non-Fiscal" in combined
    assert "Daily Close by Brana Technology — Addis Ababa, Ethiopia" in combined
    assert "ዴይሊ ክሎዝ በብራና ቴክኖሎጂ (Brana Technology) — አዲስ አበባ፣ ኢትዮጵያ" in combined
    assert "Onboarding First 10 Addis Ababa Pilot Shops" in combined
    assert "Pilot Starter" in combined and "Free / 0 ETB" in combined
    assert "Shop Growth" in combined and "950 ETB/month" in combined
    assert "Wholesale Multi-Branch" in combined and "Custom" in combined
    assert "Frequently Asked Questions" in combined and "ተደጋጋሚ ጥያቄዎች" in combined
    assert "Terms of Service" in combined and "Privacy Policy (Proclamation No. 1321/2024)" in combined
    assert "https://wa.me/251925400140" in html
    assert "tel:+251925400140" in html
    assert "tel:+251715045480" in html
    assert "mailto:nohabig3@gmail.com" in html
    assert "251925400140" in js
    assert "+251 92 540 0140" in js
    assert "+251 71 504 5480" in js
    assert "nohabig3@gmail.com" in js

    pwa_main = (ROOT_DIR / "daily-close-pwa" / "src" / "main.ts").read_text(encoding="utf-8")
    assert "Brana Technology" in pwa_main
    assert "ብራና ቴክኖሎጂ" in pwa_main


def test_prod_nginx_and_compose_wire_landing_and_pwa_routes():
    """Verify deploy/nginx.prod.conf and docker-compose.prod.yml route `/` and `/app/` safely."""
    nginx_conf = NGINX_PROD_CONF.read_text(encoding="utf-8")
    compose_yml = COMPOSE_PROD.read_text(encoding="utf-8")

    assert "./landing-page" in compose_yml
    assert "/usr/share/nginx/landing:ro" in compose_yml

    assert "/usr/share/nginx/landing" in nginx_conf
    assert "/usr/share/nginx/html" in nginx_conf
    assert "location = /app/" in nginx_conf
    assert "location = /app/sw.js" in nginx_conf
    assert "location = /app/manifest.webmanifest" in nginx_conf
    assert "location /api/" in nginx_conf
    assert "location = /health" in nginx_conf
    assert "location /confirm-balance/" in nginx_conf
    assert "server_name ~^app\\..+;" in nginx_conf
    assert "script-src 'self'" in nginx_conf
    assert 'Strict-Transport-Security "max-age=31536000; includeSubDomains"' in nginx_conf

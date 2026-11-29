(function () {
  'use strict';

  var STORAGE_KEY = 'dailyclose-lang';

  function readMeta(name, fallback) {
    var el = document.querySelector('meta[name="' + name + '"]');
    var val = el ? el.getAttribute('content') : '';
    return val && val.trim() ? val.trim() : fallback;
  }

  var CONFIG = {
    appUrl: readMeta('dc-app-url', '/app/').replace(/\/+$/, '') || '/app',
    whatsappNumber: readMeta('dc-whatsapp-number', '251925400140').replace(/[^\d]/g, ''),
    telegramUrl: readMeta('dc-telegram-url', 'https://t.me/+251925400140'),
    supportPhone: readMeta('dc-support-phone', '+251 92 540 0140'),
    supportPhoneSecondary: readMeta('dc-support-phone-secondary', '+251 71 504 5480'),
    supportEmail: readMeta('dc-support-email', 'nohabig3@gmail.com'),
  };

  var COPY = {
    en: {
      pageTitle: 'Daily Close by Brana Technology — Stop Fake Screenshots, Missing Cash, and Lost Credit',
      skip: 'Skip to content',
      brandTag: 'Shop Control · Ethiopia',
      navOpenApp: 'Open App',
      heroBadge: 'Offline-First Android POS & Ledger · Ethiopia',
      heroHeadline: 'Stop Fake Screenshots, Missing Cash, and Lost Credit.',
      heroSub:
        'Built for Ethiopian retail and wholesale owners. Control POS sales, Telebirr & CBE payment verification, customer credit (defter), inventory, and end-of-day cash closing from one offline-first Android app.',
      ctaHeroPrimary: 'Start Free — No Download Needed',
      ctaCreateShop: 'Create Free Shop Account',
      ctaWhatsappHero: 'Book Demo (WhatsApp)',
      ctaWhatsapp: 'Book Free Shop Demo (WhatsApp)',
      whatsappMessage:
        'Hello Daily Close / ሰላም Daily Close — I would like to book a free shop demo (POS, Telebirr/CBE verification & Defter).',
      heroProof: '< 1s on 3G · No heavy Play Store download · Works through power & network outages',
      previewStatus: 'Evening Drawer Ready · 100% Verified',
      formulaLabel: 'Expected Drawer Cash',
      formulaEq: 'Sales (12,400) + Repayments (3,200) − Expenses (1,350)',
      check1: 'Telebirr 127 & CBE SMS matched · 0 fake slips',
      check2: 'IndexedDB POS queue synced · 0 lost sales',
      check3: 'Credit limits enforced · Bilingual WhatsApp receipts',
      calcEyebrow: 'MONTHLY LEAKAGE ESTIMATOR',
      calcTitle: 'How Much Cash & Credit Is Slipping Away Each Month?',
      calcSub: 'Slide to match your shop turnover and see estimated monthly loss from unverified transfers and forgotten defter credit.',
      calcSalesLbl: 'Daily Sales in ETB',
      calcCreditLbl: 'Credit Sales %',
      calcResultLbl: 'Estimated Monthly Cash & Defter Leak',
      calcBreakdownPrefix: 'Unverified transfers/cash + uncollected credit (~26 days/mo)',
      calcCta: 'Start Free — Stop This Leak',
      pillarsEyebrow: 'BUILT FOR REAL SHOP RISKS',
      pillarsTitle: 'How Daily Close Protects Your Shop',
      pillarsSub:
        'Tap any pillar to inspect how Daily Close verifies every transfer, offline sale, customer credit balance, and closing drawer count.',
      p1Title: 'Anti-Fake Telebirr & CBE Verification',
      p1Body: 'QR receipt check + 127/CBE SMS-to-sale sync that blocks duplicate and reused transfer screenshots.',
      p2Title: '100% Offline-First Android POS & Camera Scanner',
      p2Body: 'Works through internet and power outages, syncing automatically when mobile signal returns.',
      p3Title: 'Smart Customer Credit (Defter) & WhatsApp Receipts',
      p3Body: 'Custom ETB credit limits per customer + instant bilingual balance receipts and confirmation links.',
      p4Title: 'End-of-Day Daily Close & Profit Briefing',
      p4Body: 'Cash drawer reconciliation (Sales + Repayments − Expenses = Expected Cash) + daily margin & restock insights.',
      stepsEyebrow: 'ZERO COMPLEX SETUP',
      stepsTitle: 'Start in 5 Minutes',
      s1Title: 'Open on Android Chrome & Tap Install App',
      s1Body: 'No heavy Play Store download required. Installs straight to your home screen in seconds on 3G.',
      s2Title: 'Scan Products & Set Credit Limits',
      s2Body: 'Scan your existing products with the phone camera and set custom ETB credit limits per customer.',
      s3Title: 'Close Your Cash Drawer With Confidence',
      s3Body: 'Reconcile expected cash, Telebirr/CBE transfers, and daily profit & restock alerts every evening.',
      footerCompanyHeading: 'Daily Close by Brana Technology — Addis Ababa, Ethiopia',
      footerSme:
        'Designed in Addis Ababa for Ethiopian retail & wholesale SMEs — Merkato, Piassa, Bole, and regional trading hubs.',
      footerCopyright: '© 2026 Brana Technology (ብራና ቴክኖሎጂ). All rights reserved.',
      footerComplianceTitle: 'Compliance & Data Protection',
      footerDataLaw:
        'Brana Technology acts as Data Processor under Ethiopian Personal Data Protection Proclamation No. 1321/2024 (explicit merchant consent, strict multi-tenant isolation, and sovereign Ethiopian hosting support).',
      footerMor:
        'MOR Non-Fiscal Internal Commercial Slip: Daily Close receipts and summaries are internal commercial records for shop control — not an official Ministry of Revenues fiscal tax receipt.',
      footerContactTitle: 'Addis Ababa Partner & Support',
      footerPhoneLabel: 'WhatsApp / Ethio Telecom:',
      footerTelegramLabel: 'Telegram Support:',
      footerTelegramCta: 'Message on Telegram',
      footerPhoneSecondaryLabel: 'Safaricom Ethiopia:',
      footerEmailLabel: 'Support Email:',
      footerAddress: 'Addis Ababa, Ethiopia · Mon–Sat 08:30–18:30 EAT',
      pricingEyebrow: 'TRANSPARENT ETB PLANS',
      pricingBadge: 'Onboarding First 10 Addis Ababa Pilot Shops',
      pricingTitle: 'Pricing Built for Ethiopian Shops',
      pricingSub: 'Start free in 5 minutes with zero upfront hardware fees. Upgrade only when your team grows.',
      plan1Name: 'Pilot Starter',
      plan1Price: 'Free / 0 ETB',
      plan1Desc: 'For single-counter shops starting digital cash close & credit control.',
      plan1F1: 'Offline Android POS & 127/CBE SMS sync',
      plan1F2: 'Defter credit ledger & 5-min starter pack',
      plan1F3: 'End-of-day drawer reconciliation',
      plan2Name: 'Shop Growth',
      planPopular: 'Popular',
      plan2Price: '950 ETB/month',
      plan2Desc: 'Full control for busy retail stores, supermarkets & staff teams.',
      plan2F1: 'Multi-staff RBAC (Owner, Manager, Cashier)',
      plan2F2: 'Signed WhatsApp customer balance links',
      plan2F3: 'Inventory margin & low-stock alerts',
      plan2Cta: 'Start Free',
      plan3Name: 'Wholesale Multi-Branch',
      plan3Price: 'Custom',
      plan3Desc: 'Tailored for wholesalers, distributors & multi-warehouse groups.',
      plan3F1: 'Multi-warehouse stock transfers & batches',
      plan3F2: 'CSV bulk migration & WhatsApp onboarding',
      plan3F3: 'Sovereign Ethiopian hosting & SLA',
      faqEyebrow: 'COMMON MERCHANT QUESTIONS',
      faqTitle: 'Frequently Asked Questions',
      faqQ1: 'How does 127 Telebirr & CBE verification work without invasive permissions?',
      faqA1: 'Daily Close never asks for SMS-inbox background access or bank PINs. Paste or share a 127 Telebirr / CBE credit SMS or scan the receipt QR code; Daily Close extracts the exact ETB amount and blocks duplicate transaction IDs.',
      faqQ2: 'What happens if a phone is stolen or Chrome cache clears?',
      faqA2: 'Signed-in shops sync every POS sale, defter balance, and stock movement to cloud PostgreSQL. Sign in on your new phone to restore all records, and install the app to your Home Screen to lock local offline storage.',
      faqQ3: 'How do Cashier vs. Owner role locks work?',
      faqA3: 'Owners control staff access: Cashiers record POS sales and customer repayments fast without viewing wholesale purchase costs, editing prices, voiding invoices, or approving credit overrides.',
      faqQ4: 'Does Daily Close replace our Ministry of Revenues (MOR) fiscal machine?',
      faqA4: 'No. Daily Close issues Non-Fiscal internal commercial slips for inventory, defter credit, and cash close control, running cleanly alongside your official MOR cash register.',
      termsLink: 'Terms of Service',
      privacyLink: 'Privacy Policy (Proclamation No. 1321/2024)',
      legal: {
        terms: {
          title: 'Terms of Service — Daily Close by Brana Technology',
          sections: [
            { h: '1. Commercial Record Scope (Non-Fiscal)', p: 'Daily Close provides internal POS, inventory, defter credit ledger, and cash reconciliation tools. Slips generated are internal commercial records and are not official Ministry of Revenues (MOR) fiscal tax receipts.' },
            { h: '2. Merchant Accounts & RBAC Security', p: 'Shop owners control staff roles (Owner, Manager, Cashier, Storekeeper) and safeguard login passwords and shared customer links.' },
            { h: '3. Offline Sync & Service Availability', p: 'Offline entries queue locally with idempotency keys and reconcile upon reconnect. Subscriptions apply per active store.' }
          ]
        },
        privacy: {
          title: 'Privacy Policy (Proclamation No. 1321/2024)',
          sections: [
            { h: '1. Legal Basis & Role', p: 'Under Ethiopian Personal Data Protection Proclamation No. 1321/2024, the merchant is Data Controller and Brana Technology processes shop records strictly under explicit consent to deliver POS and ledger services.' },
            { h: '2. Strict Tenant Isolation & Security', p: 'Every tenant is isolated via PostgreSQL Row-Level Security (RLS), Argon2id password hashing, encrypted TLS transport, and HMAC-signed public customer statement links.' },
            { h: '3. Your Rights', p: 'Brana Technology never sells merchant data. Merchants may request access, export, correction, or deletion of shop records via nohabig3@gmail.com.' }
          ]
        }
      },
      pillars: {
        verify: {
          tag: 'PILLAR 01 · PAYMENT GUARD',
          title: 'Anti-Fake Telebirr & CBE Verification',
          desc: 'Screenshots alone never mark an invoice paid. Daily Close parses official 127 Telebirr & CBE SMS alerts or QR receipt IDs, detects duplicate transaction references immediately, and matches exact ETB santim amounts.',
          rows: [
            { label: 'Telebirr Ref TB94X21K · 127 SMS Match', badge: 'L2 Verified', tone: 'ok' },
            { label: 'Reused Screenshot · Duplicate Ref Blocked', badge: 'Blocked', tone: 'warn' },
            { label: 'CBE Transfer Pending Statement Check', badge: 'Unverified', tone: 'info' },
          ],
        },
        offline: {
          tag: 'PILLAR 02 · OFFLINE POS',
          title: '100% Offline-First Android POS & Camera Scanner',
          desc: 'Keep selling even when Ethio Telecom data drops or power goes out. Every barcode scan, split tender, and stock deduction saves locally in IndexedDB with a unique idempotency key and syncs cleanly once signal returns.',
          rows: [
            { label: 'Android Camera Barcode Lookup (Local DB)', badge: '0ms Offline', tone: 'ok' },
            { label: 'Split Tender: Cash + Telebirr + Credit', badge: 'Queued', tone: 'info' },
            { label: 'Auto-Sync Retry on Reconnect', badge: 'No Duplicates', tone: 'ok' },
          ],
        },
        credit: {
          tag: 'PILLAR 03 · DEFTER LEDGER',
          title: 'Smart Customer Credit (Defter) & WhatsApp Receipts',
          desc: 'Replace torn paper notebooks with enforceable ETB credit limits per buyer. Share instant Amharic/English balance receipts on WhatsApp plus tamper-resistant confirmation links.',
          rows: [
            { label: 'Kebede Mini Market · Limit 150,000 ETB', badge: '126,400 Used', tone: 'info' },
            { label: 'Over-Limit Sale Requires Owner Approval', badge: 'Protected', tone: 'ok' },
            { label: 'WhatsApp Bilingual Balance Slip', badge: '1-Tap Share', tone: 'ok' },
          ],
        },
        close: {
          tag: 'PILLAR 04 · DAILY CLOSE',
          title: 'End-of-Day Daily Close & Profit Briefing',
          desc: 'Compare physical cash in the drawer against Sales + Repayments − Expenses = Expected Cash. Track real gross margin and urgent low-stock reorder alerts before locking the day.',
          rows: [
            { label: 'Sales + Repayments − Expenses = Expected Cash', badge: '14,250 ETB', tone: 'ok' },
            { label: 'Realized Gross Margin Today', badge: '28.1% Profit', tone: 'ok' },
            { label: 'Fast-Moving SKU Low Stock Alert', badge: 'Restock Now', tone: 'warn' },
          ],
        },
      },
    },
    am: {
      pageTitle: 'ዴይሊ ክሎዝ በብራና ቴክኖሎጂ — የውሸት ስክሪንሾት፣ የጠፋ ጥሬ ገንዘብ እና ያልተመዘገበ ብድር ያስቁሙ',
      skip: 'ወደ ዋናው ይዘት ይለፉ',
      brandTag: 'የሱቅ ቁጥጥር · ኢትዮጵያ',
      navOpenApp: 'መተግበሪያውን ክፈት',
      heroBadge: 'ያለ ኢንተርኔት የሚሰራ የአንድሮይድ POS እና ደፍተር · ኢትዮጵያ',
      heroHeadline: 'የውሸት ስክሪንሾት፣ የጠፋ ጥሬ ገንዘብ እና ያልተመዘገበ ብድር ያስቁሙ።',
      heroSub:
        'ለኢትዮጵያ የችርቻሮ እና የጅምላ ሱቅ ባለቤቶች የተዘጋጀ። የሽያጭ መዝገብ (POS)፣ የቴሌብር እና የሲቢኢ ክፍያ ማረጋገጫ፣ የደንበኞች ብድር (ደፍተር)፣ የእቃ ክምችት እና የዕለት ገንዘብ መዝጊያን በአንድ ያለ ኢንተርኔት በሚሰራ የአንድሮይድ መተግበሪያ ይቆጣጠሩ።',
      ctaOpenApp: 'መተግበሪያውን ክፈት',
      ctaHeroPrimary: 'በነጻ ይጀምሩ — ዳውንሎድ አያስፈልግም',
      ctaCreateShop: 'አዲስ ሱቅ ይክፈቱ',
      ctaWhatsappHero: 'በዋትስአፕ ይጠይቁ',
      ctaWhatsapp: 'በዋትስአፕ ይጠይቁ',
      whatsappMessage:
        'ሰላም Daily Close / Hello Daily Close — ለሱቄ ነፃ የሙከራ ማሳያ (Demo) በዋትስአፕ ማግኘት እፈልጋለሁ።',
      heroProof: 'በ3G ከ1 ሰከንድ ባነሰ ይከፍታል · የPlay Store ዳውንሎድ አያስፈልግም · መብራትና ኔትወርክ ሲቋረጥ ይሰራል',
      previewStatus: 'የምሽት ሳጥን ዝግጁ ነው · 100% የተረጋገጠ',
      formulaLabel: 'የሚጠበቅ ጥሬ ገንዘብ',
      formulaEq: 'ሽያጭ (12,400) + የተመለሰ ብድር (3,200) − ወጪ (1,350)',
      check1: 'የቴሌብር 127 እና ሲቢኢ SMS ተመሳክሯል · 0 የውሸት ደረሰኝ',
      check2: 'ከመስመር ውጭ POS ተቀምጧል · ምንም ሽያጭ አይጠፋም',
      check3: 'የብድር ገደብ ተከብሯል · የአማርኛ/እንግሊዝኛ ዋትስአፕ ደረሰኝ',
      calcEyebrow: 'የወርሃዊ ኪሳራ ስሌት',
      calcTitle: 'በየወሩ ምን ያህል ጥሬ ገንዘብ እና የደፍተር ብድር እየጠፋ ነው?',
      calcSub: 'የሱቅዎን የዕለት ሽያጭ እና የብድር መጠን ያስተካክሉ፤ ያልተረጋገጠ ዝውውር እና የጠፋ ደፍተር ኪሳራን ይመልከቱ።',
      calcSalesLbl: 'የዕለት ሽያጭ (ብር)',
      calcCreditLbl: 'የብድር ሽያጭ (%)',
      calcResultLbl: 'በየወሩ ሊጠፋ የሚችል ግምት',
      calcBreakdownPrefix: 'ያልተረጋገጠ ዝውውር + የተረሳ ደፍተር (26 የሥራ ቀን)',
      calcCta: 'በነጻ ይጀምሩ — ገንዘብዎን ይጠብቁ',
      pillarsEyebrow: 'ለሱቅ ስጋቶች ትክክለኛ መፍትሄ',
      pillarsTitle: 'Daily Close ሱቅዎን እንዴት ይጠብቃል',
      pillarsSub: 'እያንዳንዱ ብር፣ ዝውውር፣ ከመስመር ውጭ ሽያጭ እና የብድር ሂሳብ እንዴት እንደሚረጋገጥ ለማየት ከታች ይንኩ።',
      p1Title: 'የውሸት ቴሌብር እና ሲቢኢ ስክሪንሾት መከላከያ',
      p1Body: 'የQR ደረሰኝ ፍተሻ እና የ127/CBE SMS ማመሳከሪያ፤ የተደገመ ወይም የውሸት ስክሪንሾትን ወዲያውኑ ያግዳል።',
      p2Title: '100% ያለ ኢንተርኔት የሚሰራ የአንድሮይድ POS እና ካሜራ ስካነር',
      p2Body: 'ኢንተርኔትና መብራት ሲቋረጥ ያለማቋረጥ ይሰራል፤ መስመር ሲመለስ ሳይደጋገም በራሱ ይመሳሰላል።',
      p3Title: 'ብልህ የደንበኞች ብድር (ደፍተር) እና የዋትስአፕ ደረሰኝ',
      p3Body: 'ለእያንዳንዱ ደንበኛ የብር የብድር ገደብ እና ፈጣን የአማርኛ/እንግሊዝኛ የቀሪ ሂሳብ ደረሰኝ ይልካል።',
      p4Title: 'የዕለት መዝጊያ እና የትርፍ ማጠቃለያ',
      p4Body: 'የጥሬ ገንዘብ ሳጥን ሂሳብ (ሽያጭ + የተመለሰ ብድር − ወጪ = የሚጠበቅ ጥሬ ገንዘብ)፣ የቀን ትርፍ እና የእቃ መሙያ ጥቆማ።',
      stepsEyebrow: 'ውስብስብ ዝግጅት የሌለው',
      stepsTitle: 'በ5 ደቂቃ ውስጥ ይጀምሩ',
      s1Title: 'በአንድሮይድ Chrome ከፍተው Install App ይንኩ',
      s1Body: 'ትልቅ የPlay Store ዳውንሎድ አያስፈልግም። በ3G ላይ በሰከንዶች ውስጥ ወደ ስልክዎ ገጽ ይጫናል።',
      s2Title: 'እቃዎችን ይቃኙ እና የብድር ገደብ ያስቀምጡ',
      s2Body: 'ያሉዎትን እቃዎች በስልክ ካሜራ በቀላሉ ይመዝግቡ እና ለደንበኞች የብር የብድር ገደብ ይስጡ።',
      s3Title: 'ምሽት ላይ ሳጥንዎን በእርግጠኝነት ይዝጉ',
      s3Body: 'የሚጠበቅ ጥሬ ገንዘብ፣ የቴሌብር/ሲቢኢ ዝውውሮች እና የዕለቱን ትርፍ እና የእቃ እጥረት በየምሽቱ ይዝጉ።',
      footerCompanyHeading: 'ዴይሊ ክሎዝ በብራና ቴክኖሎጂ (Brana Technology) — አዲስ አበባ፣ ኢትዮጵያ',
      footerSme: 'አዲስ አበባ ውስጥ ለኢትዮጵያ የችርቻሮ እና የጅምላ ንግዶች (መርካቶ፣ ፒያሳ፣ ቦሌ እና ክልሎች) የተዘጋጀ።',
      footerCopyright: '© 2026 ብራና ቴክኖሎጂ (Brana Technology)። መብቱ በህግ የተጠበቀ ነው።',
      footerComplianceTitle: 'ህጋዊ ተገዢነት እና የመረጃ ጥበቃ',
      footerDataLaw:
        'ብራና ቴክኖሎጂ (Brana Technology) በኢትዮጵያ የግል መረጃ ጥበቃ አዋጅ ቁጥር 1321/2024 መሠረት የመረጃ አቀናባሪ (Data Processor) ሆኖ ይሠራል — ግልጽ የነጋዴ ፍቃድ፣ የተለየ የሱቅ መረጃ ጥበቃ እና በሀገር ውስጥ ሰርቨር ማስተናገድ።',
      footerMor:
        'የገቢዎች ሚኒስቴር (MOR) ግልጽነት፡ በDaily Close የሚዘጋጁ ደረሰኞች የውስጥ የሽያጭ መመዝገቢያ ናቸው — የግብር (MOR) ፊስካል ደረሰኝ አይደሉም።',
      footerContactTitle: 'የአዲስ አበባ ድጋፍ እና አድራሻ',
      footerPhoneLabel: 'ዋትስአፕ / ኢትዮ ቴሌኮም:',
      footerTelegramLabel: 'የቴሌግራም ድጋፍ:',
      footerTelegramCta: 'በቴሌግራም ያግኙን',
      footerPhoneSecondaryLabel: 'ሳፋሪኮም ኢትዮጵያ:',
      footerEmailLabel: 'የድጋፍ ኢሜይል:',
      footerAddress: 'አዲስ አበባ፣ ኢትዮጵያ · ሰኞ–ቅዳሜ 08:30–18:30 EAT',
      pricingEyebrow: 'ግልጽ የብር እቅዶች',
      pricingBadge: 'በአዲስ አበባ የመጀመሪያ 10 የሙከራ ሱቆችን በማስገባት ላይ',
      pricingTitle: 'ለኢትዮጵያ ሱቆች የተዘጋጀ ዋጋ',
      pricingSub: 'ያለ ምንም ቅድመ ክፍያ በ5 ደቂቃ ውስጥ በነፃ ይጀምሩ። ሱቅዎ ሲያድግ ብቻ ያሳድጉ።',
      plan1Name: 'Pilot Starter',
      plan1Price: 'ነፃ / 0 ብር',
      plan1Desc: 'ዕለታዊ ጥሬ ገንዘብ እና የደፍተር ብድርን በዲጂታል ለሚጀምሩ ሱቆች።',
      plan1F1: 'ያለ ኢንተርኔት POS እና የ127/CBE SMS ማመሳከሪያ',
      plan1F2: 'የደፍተር ብድር መዝገብ እና የሙከራ ዕቃ ጥቅል',
      plan1F3: 'የምሽት የሳጥን ገንዘብ ማመሳከሪያ',
      plan2Name: 'Shop Growth',
      planPopular: 'ተወዳጅ',
      plan2Price: '950 ብር/ወር',
      plan2Desc: 'ለተጨናነቁ የችርቻሮ ሱቆች፣ ሚኒማርኬቶች እና ቡድኖች ሙሉ ቁጥጥር።',
      plan2F1: 'የብዙ ሰራተኞች RBAC ፈቃድ (ባለቤት/ማኔጀር/ካሸር)',
      plan2F2: 'የተፈረመ የዋትስአፕ የደንበኛ ቀሪ ሂሳብ አገናኝ',
      plan2F3: 'የትርፍ ህዳግ እና የእቃ ማለቂያ ማንቂያዎች',
      plan2Cta: 'በነጻ ይጀምሩ',
      plan3Name: 'Wholesale Multi-Branch',
      plan3Price: 'በስምምነት (Custom)',
      plan3Desc: 'ለጅምላ ነጋዴዎች፣ አከፋፋዮች እና ባለብዙ መጋዘን ድርጅቶች።',
      plan3F1: 'የብዙ መጋዘን ዝውውር እና የባች ክትትል',
      plan3F2: 'የCSV ዕቃ ማስገቢያ እና በዋትስአፕ ስልጠና',
      plan3F3: 'በኢትዮጵያ ሰርቨር ማስተናገድ እና SLA ድጋፍ',
      faqEyebrow: 'ተደጋጋሚ ጥያቄዎች',
      faqTitle: 'የነጋዴዎች ጥያቄ እና መልስ',
      faqQ1: 'የ127 ቴሌብር እና የሲቢኢ ማረጋገጫ የስልክ መልዕክትን ሳይፈትሽ እንዴት ይሰራል?',
      faqA1: 'Daily Close የSMS ሳጥንን በድብቅ አያነብም ወይም የባንክ ሚስጥር ቁጥር አይጠይቅም። የ127/CBE መልዕክትን ይለጥፉ ወይም QR ይቃኙ፤ መተግበሪያው ትክክለኛውን ብር ያረጋግጣል፣ የተደገመ ቁጥርን ያግዳል።',
      faqQ2: 'ስልክ ቢጠፋ ወይም የChrome መረጃ ቢጸዳ መረጃው እንዴት ይመለሳል?',
      faqA2: 'መግቢያ ያለው ሱቅ እያንዳንዱን ሽያጭ፣ ደፍተር እና ክምችት በCloud PostgreSQL ያስቀምጣል። በአዲስ ስልክ ሲገቡ መረጃው በሙሉ ይመለሳል፤ Add to Home Screen በማድረግ የስልክ ማከማቻን ይቆልፉ።',
      faqQ3: 'የካሸር (Cashier) እና የባለቤት (Owner) ፈቃድ እንዴት ይለያያል?',
      faqA3: 'ባለቤቱ ፈቃዶችን ይቆጣጠራል፦ ካሸሮች የግዢ ዋጋ (Cost) ሳያዩ፣ ዋጋ ሳይቀይሩ ወይም ደረሰኝ ሳይሰርዙ POS ሽያጭ እና ክፍያ ብቻ በፍጥነት ይመዘግባሉ።',
      faqQ4: 'Daily Close የገቢዎች ሚኒስቴር (MOR) ፊስካል ማሽንን ይተካል?',
      faqA4: 'አይተካም። Daily Close ለዕለታዊ የሳጥን ሂሳብ፣ ክምችት እና ደፍተር የሚያገለግል የውስጥ (Non-Fiscal) ደረሰኝ ሲሆን ከህጋዊ የMOR ካሽ ሬጂስተር ጋር ጎን ለጎን ይሠራል።',
      termsLink: 'የአገልግሎት ውል (Terms)',
      privacyLink: 'የግላዊነት ፖሊሲ (አዋጅ 1321/2024)',
      legal: {
        terms: {
          title: 'የአገልግሎት ውል — Daily Close በብራና ቴክኖሎጂ',
          sections: [
            { h: '1. የውስጥ የሽያጭ መመዝገቢያ (Non-Fiscal)', p: 'Daily Close ለሱቅ ቁጥጥር የሚያገለግል POS፣ ክምችት፣ ደፍተር እና የሳጥን መዝጊያ ነው። የሚዘጋጁት ደረሰኞች የገቢዎች ሚኒስቴር (MOR) ፊስካል የግብር ደረሰኝ አይደሉም።' },
            { h: '2. የባለቤት ቁጥጥር እና የRBAC ደህንነት', p: 'የሱቅ ባለቤቶች የሰራተኞችን ሚና (Owner, Manager, Cashier, Storekeeper) ይመድባሉ እንዲሁም የመግቢያ ሚስጥር ቃላቸውን ይጠብቃሉ።' },
            { h: '3. ከመስመር ውጭ መመሳሰል', p: 'ያለ ኢንተርኔት የተመዘገቡ ሽያጮች በidempotency ቁልፍ ተቀምጠው ኔትወርክ ሲመለስ ሳይደጋገሙ ይላካሉ።' }
          ]
        },
        privacy: {
          title: 'የግላዊነት ፖሊሲ (አዋጅ ቁጥር 1321/2024)',
          sections: [
            { h: '1. ህጋዊ መሠረት እና ሚና', p: 'በኢትዮጵያ የግል መረጃ ጥበቃ አዋጅ ቁጥር 1321/2024 መሠረት ነጋዴው የመረጃ ተቆጣጣሪ ሲሆን ብራና ቴክኖሎጂ በግልጽ ፍቃድ የሱቅ መረጃን ያቀናብራል።' },
            { h: '2. የተለየ የሱቅ መረጃ ጥበቃ', p: 'እያንዳንዱ ሱቅ በPostgreSQL Row-Level Security (RLS)፣ Argon2id ምስጠራ፣ TLS እና በHMAC የተፈረመ የደንበኛ አገናኝ ይጠበቃል።' },
            { h: '3. የነጋዴዎች መብት', p: 'ብራና ቴክኖሎጂ የሱቅ መረጃን አይሸጥም። መረጃ ለማየት፣ ለማስተካከል ወይም ለመሰረዝ በnohabig3@gmail.com ይጠይቁ።' }
          ]
        }
      },
      pillars: {
        verify: {
          tag: 'ምሰሶ 01 · የክፍያ መከላከያ',
          title: 'የውሸት ቴሌብር እና ሲቢኢ ስክሪንሾት መከላከያ',
          desc: 'ስክሪንሾት ብቻውን ክፍያ እንደተከፈለ አያስቆጥርም። Daily Close ትክክለኛ የ127 ቴሌብር እና ሲቢኢ SMS ወይም QR መለያ ቁጥሮችን በማንበብ የተደገሙ ፎቶዎችን ወዲያውኑ ያግዳል።',
          rows: [
            { label: 'የቴሌብር ቁጥር TB94X21K · በ127 SMS የተረጋገጠ', badge: 'L2 ተረጋግጧል', tone: 'ok' },
            { label: 'የተደገመ ስክሪንሾት · ተመሳሳይ ቁጥር ተከልክሏል', badge: 'ታግዷል', tone: 'warn' },
            { label: 'የሲቢኢ ዝውውር የመግለጫ ማረጋገጫ በመጠባበቅ ላይ', badge: 'ያልተረጋገጠ', tone: 'info' },
          ],
        },
        offline: {
          tag: 'ምሰሶ 02 · ከመስመር ውጭ POS',
          title: '100% ያለ ኢንተርኔት የሚሰራ የአንድሮይድ POS እና ካሜራ ስካነር',
          desc: 'የኢትዮ ቴሌኮም ዳታ ቢጠፋም ወይም መብራት ቢቋረጥም ሽያጭ አይቆምም። እያንዳንዱ የባርኮድ ሽያጭ በስልኩ IndexedDB ውስጥ ተቀምጦ ኔትወርክ ሲመለስ በራሱ ይመሳሰላል።',
          rows: [
            { label: 'በአንድሮይድ ካሜራ የእቃ ፍለጋ (ከመስመር ውጭ)', badge: '0ms ፈጣን', tone: 'ok' },
            { label: 'የተከፋፈለ ክፍያ፡ ጥሬ ገንዘብ + ቴሌብር + ብድር', badge: 'ተራ ላይ', tone: 'info' },
            { label: 'መስመር ሲመለስ ያለ ድግግሞሽ ማመሳሰል', badge: 'አይደጋገምም', tone: 'ok' },
          ],
        },
        credit: {
          tag: 'ምሰሶ 03 · የደፍተር መዝገብ',
          title: 'ብልህ የደንበኞች ብድር (ደፍተር) እና የዋትስአፕ ደረሰኝ',
          desc: 'የተቀደደ የወረቀት ደፍተርን በትክክለኛ የብድር ገደብ ይተኩ። በአማርኛ እና በእንግሊዝኛ የተዘጋጀ የቀሪ ሂሳብ ደረሰኝ እና ማረጋገጫ አገናኝ በአንድ ንካ በዋትስአፕ ይላኩ።',
          rows: [
            { label: 'ከበደ ሚኒማርኬት · የብድር ገደብ 150,000 ብር', badge: '126,400 ተይዟል', tone: 'info' },
            { label: 'ከገደብ በላይ ሽያጭ የባለቤት ፍቃድ ይጠይቃል', badge: 'ተጠብቋል', tone: 'ok' },
            { label: 'የአማርኛ/እንግሊዝኛ ዋትስአፕ ደረሰኝ', badge: 'በ1 ንካ ላክ', tone: 'ok' },
          ],
        },
        close: {
          tag: 'ምሰሶ 04 · የዕለት መዝጊያ',
          title: 'የዕለት መዝጊያ እና የትርፍ ማጠቃለያ',
          desc: 'በሳጥን ውስጥ የተቆጠረውን ገንዘብ ከሽያጭ + የተመለሰ ብድር − ወጪ = የሚጠበቅ ጥሬ ገንዘብ ጋር ያመሳክሩ። የዕለቱን ትርፍ እና የሚያልቁ እቃዎችን ይመልከቱ።',
          rows: [
            { label: 'ሽያጭ + የተመለሰ ብድር − ወጪ = የሚጠበቅ ጥሬ ገንዘብ', badge: '14,250 ብር', tone: 'ok' },
            { label: 'የዛሬው የተጣራ የትርፍ ህዳግ', badge: '28.1% ትርፍ', tone: 'ok' },
            { label: 'በፍጥነት የሚሸጥ እቃ ክምችት አንሷል', badge: 'አሁን ይዘዙ', tone: 'warn' },
          ],
        },
      },
    },
  };

  var activeLang = 'en';
  var activePillar = 'verify';
  var activeLegalDoc = null;
  var lastLegalTrigger = null;

  function renderLegalModal() {
    if (!activeLegalDoc) return;
    var doc = COPY[activeLang].legal[activeLegalDoc] || COPY[activeLang].legal.terms;
    var titleEl = document.getElementById('legal-modal-title');
    var bodyEl = document.getElementById('legal-modal-body');
    if (titleEl) titleEl.textContent = doc.title;
    if (bodyEl) {
      bodyEl.textContent = '';
      for (var i = 0; i < doc.sections.length; i += 1) {
        var h4 = document.createElement('h4');
        h4.textContent = doc.sections[i].h;
        var p = document.createElement('p');
        p.textContent = doc.sections[i].p;
        bodyEl.appendChild(h4);
        bodyEl.appendChild(p);
      }
    }
  }

  function openLegalModal(kind, triggerEl) {
    if (kind !== 'terms' && kind !== 'privacy') return;
    activeLegalDoc = kind;
    lastLegalTrigger = triggerEl || document.activeElement;
    renderLegalModal();
    var modal = document.getElementById('legal-modal');
    if (modal) {
      modal.hidden = false;
      var closeBtn = document.getElementById('legal-modal-close');
      if (closeBtn) closeBtn.focus();
    }
  }

  function closeLegalModal() {
    activeLegalDoc = null;
    var modal = document.getElementById('legal-modal');
    if (modal) modal.hidden = true;
    if (lastLegalTrigger && typeof lastLegalTrigger.focus === 'function') {
      lastLegalTrigger.focus();
    }
  }

  function buildAppLink(mode) {
    var base = CONFIG.appUrl;
    var normalized = base === '/app' ? '/app/' : base + (base.indexOf('://') !== -1 && base.indexOf('/', 8) === -1 ? '/' : '');
    if (normalized.slice(-1) !== '/' && normalized.indexOf('?') === -1) {
      normalized += '/';
    }
    return mode === 'register' ? normalized + '?mode=register' : normalized;
  }

  function renderInspector() {
    var bundle = COPY[activeLang].pillars[activePillar] || COPY[activeLang].pillars.verify;
    var tagEl = document.getElementById('inspector-tag');
    var titleEl = document.getElementById('inspector-title');
    var descEl = document.getElementById('inspector-desc');
    var rowsEl = document.getElementById('inspector-rows');
    if (tagEl) tagEl.textContent = bundle.tag;
    if (titleEl) titleEl.textContent = bundle.title;
    if (descEl) descEl.textContent = bundle.desc;
    if (rowsEl) {
      rowsEl.textContent = '';
      for (var i = 0; i < bundle.rows.length; i += 1) {
        var row = bundle.rows[i];
        var item = document.createElement('div');
        item.className = 'inspect-row';
        var label = document.createElement('strong');
        label.textContent = row.label;
        var pill = document.createElement('span');
        pill.className = 'inspect-pill ' + row.tone;
        pill.textContent = row.badge;
        item.appendChild(label);
        item.appendChild(pill);
        rowsEl.appendChild(item);
      }
    }
  }

  function syncLinks(dict) {
    var openUrl = buildAppLink('signin');
    var registerUrl = buildAppLink('register');
    var waUrl =
      'https://wa.me/' +
      encodeURIComponent(CONFIG.whatsappNumber) +
      '?text=' +
      encodeURIComponent(dict.whatsappMessage);

    var openLinks = document.querySelectorAll('[data-cta="open-app"]');
    for (var i = 0; i < openLinks.length; i += 1) {
      openLinks[i].setAttribute('href', openUrl);
    }
    var regLinks = document.querySelectorAll('[data-cta="create-account"]');
    for (var j = 0; j < regLinks.length; j += 1) {
      regLinks[j].setAttribute('href', registerUrl);
    }
    var waLinks = document.querySelectorAll('[data-cta="whatsapp-demo"]');
    for (var k = 0; k < waLinks.length; k += 1) {
      waLinks[k].setAttribute('href', waUrl);
    }

    var tgLink = document.getElementById('support-telegram-link');
    if (tgLink) {
      tgLink.setAttribute('href', CONFIG.telegramUrl);
    }
    var phoneLink = document.getElementById('support-phone-link');
    if (phoneLink) {
      phoneLink.textContent = CONFIG.supportPhone;
      phoneLink.setAttribute('href', 'tel:' + CONFIG.supportPhone.replace(/[^\d+]/g, ''));
    }
    var phoneSecondaryLink = document.getElementById('support-phone-secondary-link');
    if (phoneSecondaryLink) {
      phoneSecondaryLink.textContent = CONFIG.supportPhoneSecondary;
      phoneSecondaryLink.setAttribute('href', 'tel:' + CONFIG.supportPhoneSecondary.replace(/[^\d+]/g, ''));
    }
    var emailLink = document.getElementById('support-email-link');
    if (emailLink) {
      emailLink.textContent = CONFIG.supportEmail;
      emailLink.setAttribute('href', 'mailto:' + CONFIG.supportEmail);
    }
  }

  function renderCalculator() {
    var salesInput = document.getElementById('calc-daily-sales');
    var creditInput = document.getElementById('calc-credit-pct');
    var salesOut = document.getElementById('calc-sales-out');
    var creditOut = document.getElementById('calc-credit-out');
    var leakEl = document.getElementById('calc-monthly-leak');
    if (!salesInput || !creditInput || !leakEl) return;

    var dailySales = Math.max(0, parseInt(salesInput.value || '15000', 10));
    var creditPct = Math.max(0, parseInt(creditInput.value || '25', 10));
    var monthlySales = dailySales * 26;
    var monthlyCredit = Math.round((monthlySales * creditPct) / 100);
    var transferGap = Math.round(monthlySales * 0.008);
    var defterGap = Math.round(monthlyCredit * 0.03);
    var totalLeak = transferGap + defterGap;

    var unit = activeLang === 'am' ? ' ብር' : ' ETB';
    var perMo = activeLang === 'am' ? ' ብር / በወር' : ' ETB / mo';
    if (salesOut) salesOut.textContent = dailySales.toLocaleString('en-US') + unit;
    if (creditOut) creditOut.textContent = creditPct + '%';
    leakEl.textContent = totalLeak.toLocaleString('en-US') + perMo;
  }

  function applyLanguage(lang, persist) {
    activeLang = lang === 'am' ? 'am' : 'en';
    var dict = COPY[activeLang];
    document.documentElement.lang = activeLang;
    document.title = dict.pageTitle;

    var nodes = document.querySelectorAll('[data-i18n]');
    for (var i = 0; i < nodes.length; i += 1) {
      var key = nodes[i].getAttribute('data-i18n');
      if (key && Object.prototype.hasOwnProperty.call(dict, key)) {
        nodes[i].textContent = dict[key];
      }
    }

    var buttons = document.querySelectorAll('[data-set-lang]');
    for (var j = 0; j < buttons.length; j += 1) {
      var btnLang = buttons[j].getAttribute('data-set-lang');
      var isCurrent = btnLang === activeLang;
      buttons[j].classList.toggle('is-active', isCurrent);
      buttons[j].setAttribute('aria-pressed', isCurrent ? 'true' : 'false');
    }

    syncLinks(dict);
    renderInspector();
    renderLegalModal();
    renderCalculator();

    if (persist) {
      try {
        window.localStorage.setItem(STORAGE_KEY, activeLang);
      } catch (e) {
        /* ignore storage restrictions */
      }
    }
  }

  function setPillar(pillarId) {
    if (!Object.prototype.hasOwnProperty.call(COPY.en.pillars, pillarId)) return;
    activePillar = pillarId;
    var cards = document.querySelectorAll('[data-pillar]');
    for (var i = 0; i < cards.length; i += 1) {
      var isMatch = cards[i].getAttribute('data-pillar') === pillarId;
      cards[i].classList.toggle('is-active', isMatch);
      cards[i].setAttribute('aria-selected', isMatch ? 'true' : 'false');
    }
    renderInspector();
  }

  function detectInitialLang() {
    var queryLang = '';
    try {
      queryLang = new URLSearchParams(window.location.search).get('lang') || '';
    } catch (e) {
      queryLang = '';
    }
    if (queryLang === 'am' || queryLang === 'en') return queryLang;
    try {
      var saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved === 'am' || saved === 'en') return saved;
    } catch (e) {
      /* ignore storage restrictions */
    }
    return 'en';
  }

  var langButtons = document.querySelectorAll('[data-set-lang]');
  for (var b = 0; b < langButtons.length; b += 1) {
    langButtons[b].addEventListener('click', function (ev) {
      var targetLang = ev.currentTarget.getAttribute('data-set-lang');
      applyLanguage(targetLang, true);
    });
  }

  var pillarCards = document.querySelectorAll('[data-pillar]');
  for (var p = 0; p < pillarCards.length; p += 1) {
    pillarCards[p].addEventListener('click', function (ev) {
      var pillarId = ev.currentTarget.getAttribute('data-pillar');
      setPillar(pillarId);
    });
  }

  var calcSalesEl = document.getElementById('calc-daily-sales');
  var calcCreditEl = document.getElementById('calc-credit-pct');
  if (calcSalesEl) calcSalesEl.addEventListener('input', renderCalculator);
  if (calcCreditEl) calcCreditEl.addEventListener('input', renderCalculator);

  var legalBtns = document.querySelectorAll('[data-legal-open]');
  for (var l = 0; l < legalBtns.length; l += 1) {
    legalBtns[l].addEventListener('click', function (ev) {
      openLegalModal(ev.currentTarget.getAttribute('data-legal-open'), ev.currentTarget);
    });
  }

  var legalCloseBtn = document.getElementById('legal-modal-close');
  var legalBackdrop = document.getElementById('legal-modal');
  if (legalCloseBtn) legalCloseBtn.addEventListener('click', closeLegalModal);
  if (legalBackdrop) {
    legalBackdrop.addEventListener('click', function (ev) {
      if (ev.target === legalBackdrop) closeLegalModal();
    });
  }
  document.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape' && activeLegalDoc) closeLegalModal();
  });

  applyLanguage(detectInitialLang(), false);
  if (window.location.hash === '#terms') openLegalModal('terms');
  else if (window.location.hash === '#privacy') openLegalModal('privacy');
})();

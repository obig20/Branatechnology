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
      ctaOpenApp: 'Open App',
      ctaCreateShop: 'Create Free Shop Account',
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
      footerPhoneSecondaryLabel: 'Safaricom Ethiopia:',
      footerEmailLabel: 'Support Email:',
      footerAddress: 'Addis Ababa, Ethiopia · Mon–Sat 08:30–18:30 EAT',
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
      ctaCreateShop: 'አዲስ ሱቅ ይክፈቱ',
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
      footerPhoneSecondaryLabel: 'ሳፋሪኮም ኢትዮጵያ:',
      footerEmailLabel: 'የድጋፍ ኢሜይል:',
      footerAddress: 'አዲስ አበባ፣ ኢትዮጵያ · ሰኞ–ቅዳሜ 08:30–18:30 EAT',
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

  applyLanguage(detectInitialLang(), false);
})();

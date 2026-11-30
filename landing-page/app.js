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
      pageTitle: document.title,
      whatsappMessage: 'Hello Daily Close / ሰላም Daily Close — I would like to book a free shop demo (POS, Telebirr/CBE verification & Defter).',
      legal: {
        terms: {
          title: 'Terms of Service — Daily Close by Brana Technology',
          sections: [
            { h: '1. Commercial Record Scope (Non-Fiscal)', p: 'Daily Close provides POS, inventory, defter ledger, and cash reconciliation tools. Generated slips are internal commercial records, not official Ministry of Revenues (MOR) fiscal tax receipts.' },
            { h: '2. Merchant Accounts & RBAC Security', p: 'Shop owners manage staff roles (Owner, Manager, Cashier, Storekeeper) and safeguard login credentials and customer links.' },
            { h: '3. Offline Sync & Availability', p: 'Offline entries queue locally with idempotency keys and reconcile upon reconnect.' }
          ]
        },
        privacy: {
          title: 'Privacy Policy (Proclamation No. 1321/2024)',
          sections: [
            { h: '1. Legal Basis & Role', p: 'Under Ethiopian Personal Data Protection Proclamation No. 1321/2024, the merchant is Data Controller and Brana Technology processes shop records strictly under explicit consent.' },
            { h: '2. Strict Tenant Isolation', p: 'Every tenant is isolated via PostgreSQL Row-Level Security (RLS), Argon2id password hashing, TLS, and HMAC-signed public customer statement links.' },
            { h: '3. Merchant Rights', p: 'We never sell merchant data. Request export, correction, or deletion anytime at nohabig3@gmail.com.' }
          ]
        }
      },
      phone: {
        pos: {
          a: {
            head: 'POS · Camera Scan', badge: 'IndexedDB Offline', tone: 'emerald',
            rows: [
              { k: 'Harar Coffee 500g × 1', v: '420.00 ETB' },
              { k: 'Stock Deducted Locally', v: '24 -> 23 pcs' },
              { k: 'Tender Selected', v: 'Cash / ETB' },
            ],
            totalLbl: 'Cart Subtotal', totalVal: '420.00 ETB', btn: '+ Scan Teff Flour 5kg (680 ETB)',
          },
          b: {
            head: 'POS · Split Tender Queued', badge: 'Queued · 0ms', tone: 'emerald',
            rows: [
              { k: 'Harar Coffee + Teff Flour 5kg', v: '1,100.00 ETB' },
              { k: 'Cash 500 + Telebirr 600', v: 'Split Match' },
              { k: 'Idempotency Key Saved', v: 'dc-9f31…' },
            ],
            totalLbl: 'Offline Queue Total', totalVal: '1,100.00 ETB', btn: 'Reset Sample Cart',
          }
        },
        verify: {
          a: {
            head: '127 Telebirr Guard', badge: '409 Blocked', tone: 'danger',
            rows: [
              { k: 'Customer Screenshot Ref TB94X21K', v: '850.00 ETB', blocked: true },
              { k: 'Reason: Reused Yesterday at 17:12', v: 'Blocked', blocked: true },
              { k: 'Ledger Impact', v: '0.00 ETB Paid' },
            ],
            totalLbl: 'Fake Slip Stopped', totalVal: '409 Blocked', btn: 'Test Genuine 127 SMS Match',
          },
          b: {
            head: '127 Telebirr Guard', badge: 'L2 Verified', tone: 'emerald',
            rows: [
              { k: '127 SMS · Ref BKL78945612', v: '1,250.00 ETB' },
              { k: 'Payer: Abebe B. · Exact Santim', v: 'Auto-Matched' },
              { k: 'Duplicate Check Passed', v: 'First Use' },
            ],
            totalLbl: 'Verified Transfer', totalVal: '1,250.00 ETB', btn: 'Simulate Duplicate Screenshot',
          }
        },
        close: {
          a: {
            head: 'Evening Cash Drawer', badge: '100% Verified', tone: 'emerald',
            rows: [
              { k: 'Cash Sales + Credit Repaid', v: '+ 15,600.00 ETB' },
              { k: 'Recorded Shop Expenses', v: '− 1,350.00 ETB' },
              { k: '127/CBE Verified Digital', v: '8,450.00 ETB' },
            ],
            totalLbl: 'Expected Drawer Cash', totalVal: '14,250.00 ETB', btn: 'Inspect Variance Check (0.00 Variance)',
          },
          b: {
            head: 'Evening Cash Drawer', badge: 'Day Locked', tone: 'emerald',
            rows: [
              { k: 'Counted Physical Drawer', v: '14,250.00 ETB' },
              { k: 'Variance vs Ledger', v: '0.00 ETB (Exact)' },
              { k: 'Realized Gross Margin Today', v: '28.1% Profit' },
            ],
            totalLbl: 'Closed Shift Total', totalVal: '14,250.00 ETB', btn: 'Back to Drawer Preview',
          }
        }
      }
    },
    am: {
      pageTitle: 'ዴይሊ ክሎዝ በብራና ቴክኖሎጂ — የውሸት ስክሪንሾት፣ የጠፋ ጥሬ ገንዘብ እና ያልተመዘገበ ብድር ያስቁሙ',
      skip: 'ወደ ዋናው ይዘት ይለፉ',
      brandTag: 'ብራና ቴክኖሎጂ · ኢትዮጵያ',
      navFeatures: 'አገልግሎቶች',
      navCalc: 'የኪሳራ ስሌት',
      navPricing: 'ዋጋዎች',
      navFaq: 'ጥያቄዎች',
      navOpenApp: 'መተግበሪያውን ክፈት',
      heroBadge: 'አዲስ አበባ ውስጥ የተገነባ · ያለ ኢንተርኔት የሚሰራ POS እና ደፍተር',
      heroHeadline: 'የውሸት ስክሪንሾት፣ የጠፋ ጥሬ ገንዘብ እና ያልተመዘገበ ብድር ያስቁሙ።',
      heroSub: 'የPOS ሽያጭ፣ የ127 ቴሌብር እና ሲቢኢ SMS ማረጋገጫ፣ የደንበኞች ብድር (ደፍተር) እና የምሽት ጥሬ ገንዘብ መዝጊያን በአንድ ፈጣን የአንድሮይድ መተግበሪያ ይቆጣጠሩ።',
      ctaHeroPrimary: 'በነጻ ይጀምሩ — ዳውንሎድ አያስፈልግም',
      ctaCreateShop: 'አዲስ ሱቅ ይክፈቱ',
      ctaWhatsappHero: 'በዋትስአፕ ይጠይቁ',
      ctaWhatsapp: 'በዋትስአፕ ይጠይቁ',
      whatsappMessage: 'ሰላም Daily Close / Hello Daily Close — ለሱቄ ነፃ የሙከራ ማሳያ (Demo) በዋትስአፕ ማግኘት እፈልጋለሁ።',
      heroProof: 'በ3G ከ1 ሰከንድ ባነሰ ይከፍታል · በChrome ይጫናል · መብራትና ኔትወርክ ሲቋረጥ ይሰራል',
      phoneNet: 'ያለ ኢንተርኔት',
      tabPos: 'ሽያጭ POS',
      tabVerify: '127 ማረጋገጫ',
      tabClose: 'የዕለት መዝጊያ',
      pillarsEyebrow: 'ለሱቅ ስጋቶች ትክክለኛ መፍትሄ',
      pillarsTitle: 'Daily Close ሱቅዎን እንዴት ይጠብቃል',
      pillarsSub: 'ለኢትዮጵያ ችርቻሮ፣ ሚኒማርኬት እና ጅምላ ሱቆች የተዘጋጁ 4 ዋና የቁጥጥር መሳሪያዎች።',
      p1Title: 'የውሸት ቴሌብር እና ሲቢኢ ስክሪንሾት መከላከያ',
      p1Body: 'የQR ደረሰኝ ፍተሻ እና የ127/CBE SMS ማመሳከሪያ፤ የተደገመ ወይም የውሸት ስክሪንሾትን ወዲያውኑ ያግዳል።',
      b1Ok: 'L2 ተረጋግጧል',
      b1Block: '409 ታግዷል',
      p2Title: '100% ያለ ኢንተርኔት የሚሰራ የአንድሮይድ POS እና ካሜራ ስካነር',
      p2Body: 'ኢንተርኔትና መብራት ሲቋረጥ ያለማቋረጥ ይሰራል፤ መስመር ሲመለስ ሳይደጋገም በራሱ ይመሳሰላል።',
      b2Label1: 'በካሜራ የባርኮድ ፍለጋ',
      b2Label2: 'ሳይደጋገም መላክ (Outbox)',
      b2Badge: '0 ድግግሞሽ',
      p3Title: 'ብልህ የደንበኞች ብድር (ደፍተር) እና የዋትስአፕ ደረሰኝ',
      p3Body: 'ለእያንዳንዱ ደንበኛ የብር የብድር ገደብ እና ፈጣን የአማርኛ/እንግሊዝኛ የቀሪ ሂሳብ ደረሰኝ ይልካል።',
      b3Label: 'ከበደ ሚኒማርኬት',
      b3Link: 'በHMAC የተፈረመ አገናኝ',
      p4Title: 'የዕለት መዝጊያ እና የትርፍ ማጠቃለያ',
      p4Body: 'የጥሬ ገንዘብ ሳጥን ሂሳብ (ሽያጭ + የተመለሰ ብድር − ወጪ = የሚጠበቅ ጥሬ ገንዘብ)፣ የቀን ትርፍ እና የእቃ መሙያ ጥቆማ።',
      b4Label2: 'የቀን ትርፍ ህዳግ እና የእቃ ጥቆማ',
      formulaEq: 'ሽያጭ (12,400) + የተመለሰ ብድር (3,200) − ወጪ (1,350)',
      calcEyebrow: 'የወርሃዊ ኪሳራ ስሌት',
      calcTitle: 'በየወሩ ምን ያህል ጥሬ ገንዘብ እና የደፍተር ብድር እየጠፋ ነው?',
      calcSub: 'የሱቅዎን የዕለት ሽያጭ እና የብድር መጠን ያስተካክሉ፤ ያልተረጋገጠ ዝውውር እና የጠፋ ደፍተር ኪሳራን ይመልከቱ።',
      calcSalesLbl: 'የዕለት ሽያጭ (ብር)',
      calcCreditLbl: 'የብድር ሽያጭ (%)',
      calcResultLbl: 'በየወሩ ሊጠፋ የሚችል ግምት',
      calcBreakdownPrefix: 'ያልተረጋገጠ ዝውውር + የተረሳ ደፍተር (26 የሥራ ቀን)',
      calcCta: 'በነጻ ይጀምሩ — ገንዘብዎን ይጠብቁ',
      stepsEyebrow: 'ውስብስብ ዝግጅት የሌለው',
      stepsTitle: 'በ5 ደቂቃ ውስጥ ይጀምሩ',
      s1Title: 'በአንድሮይድ Chrome ከፍተው Install App ይንኩ',
      s1Body: 'ትልቅ የPlay Store ዳውንሎድ አያስፈልግም። በ3G ላይ በሰከንዶች ውስጥ ወደ ስልክዎ ገጽ ይጫናል።',
      s2Title: 'እቃዎችን ይቃኙ እና የብድር ገደብ ያስቀምጡ',
      s2Body: 'ያሉዎትን እቃዎች በስልክ ካሜራ በቀላሉ ይመዝግቡ እና ለደንበኞች የብር የብድር ገደብ ይስጡ።',
      s3Title: 'ምሽት ላይ ሳጥንዎን በእርግጠኝነት ይዝጉ',
      s3Body: 'የሚጠበቅ ጥሬ ገንዘብ፣ የቴሌብር/ሲቢኢ ዝውውሮች እና የዕለቱን ትርፍ እና የእቃ እጥረት በየምሽቱ ይዝጉ።',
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
      footerCompanyHeading: 'ዴይሊ ክሎዝ በብራና ቴክኖሎጂ (Brana Technology) — አዲስ አበባ፣ ኢትዮጵያ',
      footerSme: 'አዲስ አበባ ውስጥ ለኢትዮጵያ የችርቻሮ እና የጅምላ ንግዶች (መርካቶ፣ ፒያሳ፣ ቦሌ እና ክልሎች) የተዘጋጀ።',
      footerCopyright: '© 2026 ብራና ቴክኖሎጂ (Brana Technology)። መብቱ በህግ የተጠበቀ ነው።',
      footerComplianceTitle: 'ህጋዊ ተገዢነት እና የመረጃ ጥበቃ',
      footerDataLaw: 'ብራና ቴክኖሎጂ (Brana Technology) በኢትዮጵያ የግል መረጃ ጥበቃ አዋጅ ቁጥር 1321/2024 መሠረት የመረጃ አቀናባሪ (Data Processor) ሆኖ ይሠራል — ግልጽ የነጋዴ ፍቃድ፣ የተለየ የሱቅ መረጃ ጥበቃ እና በሀገር ውስጥ ሰርቨር ማስተናገድ።',
      footerMor: 'የገቢዎች ሚኒስቴር (MOR) ግልጽነት፡ በDaily Close የሚዘጋጁ ደረሰኞች የውስጥ የሽያጭ መመዝገቢያ ናቸው — የግብር (MOR) ፊስካል ደረሰኝ አይደሉም።',
      footerContactTitle: 'የአዲስ አበባ ድጋፍ እና አድራሻ',
      footerPhoneLabel: 'ዋትስአፕ / ኢትዮ ቴሌኮም:',
      footerTelegramLabel: 'የቴሌግራም ድጋፍ:',
      footerTelegramCta: 'በቴሌግራም ያግኙን',
      footerPhoneSecondaryLabel: 'ሳፋሪኮም ኢትዮጵያ:',
      footerEmailLabel: 'የድጋፍ ኢሜይል:',
      footerAddress: 'አዲስ አበባ፣ ኢትዮጵያ · ሰኞ–ቅዳሜ 08:30–18:30 EAT',
      termsLink: 'የአገልግሎት ውል (Terms)',
      privacyLink: 'የግላዊነት ፖሊሲ (አዋጅ 1321/2024)',
      legal: {
        terms: {
          title: 'የአገልግሎት ውል — Daily Close በብራና ቴክኖሎጂ',
          sections: [
            { h: '1. የውስጥ የሽያጭ መመዝገቢያ (Non-Fiscal)', p: 'Daily Close ለሱቅ ቁጥጥር የሚያገለግል POS፣ ክምችት፣ ደፍተር እና የሳጥን መዝጊያ ነው። የሚዘጋጁት ደረሰኞች የገቢዎች ሚኒስቴር (MOR) ፊስካል የግብር ደረሰኝ አይደሉም።' },
            { h: '2. የባለቤት ቁጥጥር እና RBAC', p: 'የሱቅ ባለቤቶች የሰራተኞችን ሚና (Owner, Manager, Cashier, Storekeeper) ይመድባሉ እንዲሁም የመግቢያ ሚስጥር ቃላቸውን ይጠብቃሉ።' },
            { h: '3. ከመስመር ውጭ መመሳሰል', p: 'ያለ ኢንተርኔት የተመዘገቡ ሽያጮች በidempotency ቁልፍ ተቀምጠው ኔትወርክ ሲመለስ ሳይደጋገሙ ይላካሉ።' }
          ]
        },
        privacy: {
          title: 'የግላዊነት ፖሊሲ (አዋጅ ቁጥር 1321/2024)',
          sections: [
            { h: '1. ህጋዊ መሠረት እና ሚና', p: 'በኢትዮጵያ የግል መረጃ ጥበቃ አዋጅ ቁጥር 1321/2024 መሠረት ነጋዴው የመረጃ ተቆጣጣሪ ሲሆን ብራና ቴክኖሎጂ በግልጽ ፍቃድ የሱቅ መረጃን ያቀናብራል።' },
            { h: '2. የተለየ የሱቅ መረጃ ጥበቃ', p: 'እያንዳንዱ ሱቅ በPostgreSQL RLS፣ Argon2id፣ TLS እና በHMAC የተፈረመ የደንበኛ አገናኝ ይጠበቃል።' },
            { h: '3. የነጋዴዎች መብት', p: 'ብራና ቴክኖሎጂ መረጃ አይሸጥም። ለመጠየቅ ወይም ለመሰረዝ nohabig3@gmail.com ይጻፉ።' }
          ]
        }
      },
      phone: {
        pos: {
          a: {
            head: 'POS · በካሜራ መቃኘት', badge: 'ከመስመር ውጭ ዝግጁ', tone: 'emerald',
            rows: [
              { k: 'የሐረር ቡና 500ግ × 1', v: '420.00 ብር' },
              { k: 'ክምችት ከስልክ ተቀንሷል', v: '24 -> 23 ፍሬ' },
              { k: 'የክፍያ ዘዴ', v: 'ጥሬ ገንዘብ' },
            ],
            totalLbl: 'የሽያጭ ድምር', totalVal: '420.00 ብር', btn: '+ ጤፍ ዱቄት 5ኪግ ጨምር (680 ብር)',
          },
          b: {
            head: 'POS · የተከፋፈለ ክፍያ', badge: 'ተራ ላይ · 0ms', tone: 'emerald',
            rows: [
              { k: 'ቡና + ጤፍ ዱቄት 5ኪግ', v: '1,100.00 ብር' },
              { k: 'ጥሬ 500 + ቴሌብር 600', v: 'ተመጣጥኗል' },
              { k: 'Idempotency ቁልፍ ተቀምጧል', v: 'dc-9f31…' },
            ],
            totalLbl: 'ያለ ኢንተርኔት የተያዘ', totalVal: '1,100.00 ብር', btn: 'ሽያጩን ዳግም አስጀምር',
          }
        },
        verify: {
          a: {
            head: 'የ127 ቴሌብር መከላከያ', badge: '409 ታግዷል', tone: 'danger',
            rows: [
              { k: 'የደንበኛ ስክሪንሾት TB94X21K', v: '850.00 ብር', blocked: true },
              { k: 'ምክንያት፡ ትላንት 17:12 ተጠቅሟል', v: 'ታግዷል', blocked: true },
              { k: 'የተመዘገበ ገንዘብ', v: '0.00 ብር' },
            ],
            totalLbl: 'የውሸት ስክሪንሾት ቆሟል', totalVal: '409 ታግዷል', btn: 'ትክክለኛ የ127 SMS ሞክር',
          },
          b: {
            head: 'የ127 ቴሌብር መከላከያ', badge: 'L2 ተረጋግጧል', tone: 'emerald',
            rows: [
              { k: '127 SMS · Ref BKL78945612', v: '1,250.00 ብር' },
              { k: 'ከፋይ፡ አበበ በ. · ትክክለኛ መጠን', v: 'ተረጋግጧል' },
              { k: 'የድግግሞሽ ፍተሻ አልፏል', v: 'አዲስ ዝውውር' },
            ],
            totalLbl: 'የተረጋገጠ ዝውውር', totalVal: '1,250.00 ብር', btn: 'የተደገመ ስክሪንሾት ሞክር',
          }
        },
        close: {
          a: {
            head: 'የምሽት ጥሬ ገንዘብ ሳጥን', badge: '100% የተረጋገጠ', tone: 'emerald',
            rows: [
              { k: 'ሽያጭ + የተመለሰ ብድር', v: '+ 15,600.00 ብር' },
              { k: 'የተመዘገበ የሱቅ ወጪ', v: '− 1,350.00 ብር' },
              { k: 'የተረጋገጠ ቴሌብር እና ሲቢኢ', v: '8,450.00 ብር' },
            ],
            totalLbl: 'የሚጠበቅ ጥሬ ገንዘብ', totalVal: '14,250.00 ብር', btn: 'የተቆጠረ ገንዘብ አመሳክር (0 ልዩነት)',
          },
          b: {
            head: 'የምሽት ጥሬ ገንዘብ ሳጥን', badge: 'ቀኑ ተዘግቷል', tone: 'emerald',
            rows: [
              { k: 'በእጅ የተቆጠረ ገንዘብ', v: '14,250.00 ብር' },
              { k: 'ልዩነት ከመዝገብ ጋር', v: '0.00 ብር (ትክክል)' },
              { k: 'የዛሬ የተጣራ የትርፍ ህዳግ', v: '28.1% ትርፍ' },
            ],
            totalLbl: 'የተዘጋ የቀን ሂሳብ', totalVal: '14,250.00 ብር', btn: 'ወደ ሳጥን ቅድመ እይታ ተመለስ',
          }
        }
      }
    },
  };

  var activeLang = 'en';
  var activePhoneTab = 'pos';
  var phoneState = { pos: 'a', verify: 'a', close: 'a' };
  var activeLegalDoc = null;
  var lastLegalTrigger = null;

  function renderPhonePreview() {
    var body = document.getElementById('phone-body');
    if (!body) return;
    var variant = phoneState[activePhoneTab] || 'a';
    var scr = COPY[activeLang].phone[activePhoneTab][variant];
    body.textContent = '';

    var head = document.createElement('div');
    head.className = 'phone-head-row';
    var hTitle = document.createElement('strong');
    hTitle.textContent = scr.head;
    var badge = document.createElement('span');
    badge.className = 'tag-pill tag-' + scr.tone;
    badge.textContent = scr.badge;
    head.appendChild(hTitle);
    head.appendChild(badge);
    body.appendChild(head);

    var rowsWrap = document.createElement('div');
    rowsWrap.className = 'sim-rows';
    for (var i = 0; i < scr.rows.length; i += 1) {
      var r = scr.rows[i];
      var rowEl = document.createElement('div');
      rowEl.className = 'sim-row' + (r.blocked ? ' is-blocked' : '');
      var kEl = document.createElement('span');
      kEl.textContent = r.k;
      var vEl = document.createElement('strong');
      vEl.className = 'num';
      vEl.textContent = r.v;
      rowEl.appendChild(kEl);
      rowEl.appendChild(vEl);
      rowsWrap.appendChild(rowEl);
    }
    body.appendChild(rowsWrap);

    var totalBox = document.createElement('div');
    totalBox.className = 'phone-total';
    var tLbl = document.createElement('span');
    tLbl.textContent = scr.totalLbl;
    var tVal = document.createElement('strong');
    tVal.className = 'phone-total-amt';
    tVal.textContent = scr.totalVal;
    totalBox.appendChild(tLbl);
    totalBox.appendChild(tVal);
    body.appendChild(totalBox);

    var actBtn = document.createElement('button');
    actBtn.type = 'button';
    actBtn.className = 'phone-action';
    actBtn.textContent = scr.btn;
    actBtn.addEventListener('click', function () {
      phoneState[activePhoneTab] = phoneState[activePhoneTab] === 'a' ? 'b' : 'a';
      renderPhonePreview();
    });
    body.appendChild(actBtn);
  }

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
    if (lastLegalTrigger && typeof lastLegalTrigger.focus === 'function') lastLegalTrigger.focus();
  }

  function buildAppLink(mode) {
    var base = CONFIG.appUrl;
    var normalized = base === '/app' ? '/app/' : base + (base.indexOf('://') !== -1 && base.indexOf('/', 8) === -1 ? '/' : '');
    if (normalized.slice(-1) !== '/' && normalized.indexOf('?') === -1) normalized += '/';
    return mode === 'register' ? normalized + '?mode=register' : normalized;
  }

  function syncLinks(dict) {
    var openUrl = buildAppLink('signin');
    var registerUrl = buildAppLink('register');
    var waUrl = 'https://wa.me/' + encodeURIComponent(CONFIG.whatsappNumber) + '?text=' + encodeURIComponent(dict.whatsappMessage);

    document.querySelectorAll('[data-cta="open-app"]').forEach(function (el) { el.setAttribute('href', openUrl); });
    document.querySelectorAll('[data-cta="create-account"]').forEach(function (el) { el.setAttribute('href', registerUrl); });
    document.querySelectorAll('[data-cta="whatsapp-demo"]').forEach(function (el) { el.setAttribute('href', waUrl); });

    var tg = document.getElementById('support-telegram-link');
    if (tg) tg.setAttribute('href', CONFIG.telegramUrl);
    var ph1 = document.getElementById('support-phone-link');
    if (ph1) { ph1.textContent = CONFIG.supportPhone; ph1.setAttribute('href', 'tel:' + CONFIG.supportPhone.replace(/[^\d+]/g, '')); }
    var ph2 = document.getElementById('support-phone-secondary-link');
    if (ph2) { ph2.textContent = CONFIG.supportPhoneSecondary; ph2.setAttribute('href', 'tel:' + CONFIG.supportPhoneSecondary.replace(/[^\d+]/g, '')); }
    var em = document.getElementById('support-email-link');
    if (em) { em.textContent = CONFIG.supportEmail; em.setAttribute('href', 'mailto:' + CONFIG.supportEmail); }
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
    var totalLeak = Math.round(monthlySales * 0.008) + Math.round(monthlyCredit * 0.03);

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

    document.querySelectorAll('[data-i18n]').forEach(function (node) {
      var key = node.getAttribute('data-i18n');
      if (key && Object.prototype.hasOwnProperty.call(dict, key)) node.textContent = dict[key];
    });
    document.querySelectorAll('[data-set-lang]').forEach(function (btn) {
      var isCurrent = btn.getAttribute('data-set-lang') === activeLang;
      btn.classList.toggle('is-active', isCurrent);
      btn.setAttribute('aria-pressed', isCurrent ? 'true' : 'false');
    });

    syncLinks(dict);
    renderPhonePreview();
    renderLegalModal();
    renderCalculator();

    if (persist) {
      try { window.localStorage.setItem(STORAGE_KEY, activeLang); } catch (e) { /* ignore */ }
    }
  }

  function detectInitialLang() {
    try {
      var q = new URLSearchParams(window.location.search).get('lang');
      if (q === 'am' || q === 'en') return q;
      var saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved === 'am' || saved === 'en') return saved;
    } catch (e) { /* ignore */ }
    return 'en';
  }

  document.querySelectorAll('[data-set-lang]').forEach(function (btn) {
    btn.addEventListener('click', function (ev) {
      applyLanguage(ev.currentTarget.getAttribute('data-set-lang'), true);
    });
  });

  document.querySelectorAll('[data-phone-tab]').forEach(function (tab) {
    tab.addEventListener('click', function (ev) {
      var next = ev.currentTarget.getAttribute('data-phone-tab');
      if (!COPY.en.phone[next]) return;
      activePhoneTab = next;
      document.querySelectorAll('[data-phone-tab]').forEach(function (el) {
        var isMatch = el.getAttribute('data-phone-tab') === next;
        el.classList.toggle('is-active', isMatch);
        el.setAttribute('aria-selected', isMatch ? 'true' : 'false');
      });
      renderPhonePreview();
    });
  });

  var calcSalesEl = document.getElementById('calc-daily-sales');
  var calcCreditEl = document.getElementById('calc-credit-pct');
  if (calcSalesEl) calcSalesEl.addEventListener('input', renderCalculator);
  if (calcCreditEl) calcCreditEl.addEventListener('input', renderCalculator);

  document.querySelectorAll('[data-legal-open]').forEach(function (btn) {
    btn.addEventListener('click', function (ev) {
      openLegalModal(ev.currentTarget.getAttribute('data-legal-open'), ev.currentTarget);
    });
  });

  var legalClose = document.getElementById('legal-modal-close');
  var legalBackdrop = document.getElementById('legal-modal');
  if (legalClose) legalClose.addEventListener('click', closeLegalModal);
  if (legalBackdrop) {
    legalBackdrop.addEventListener('click', function (ev) {
      if (ev.target === legalBackdrop) closeLegalModal();
    });
  }
  document.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape' && activeLegalDoc) closeLegalModal();
  });

  document.querySelectorAll('[data-i18n]').forEach(function (node) {
    var key = node.getAttribute('data-i18n');
    if (key && !Object.prototype.hasOwnProperty.call(COPY.en, key)) COPY.en[key] = node.textContent;
  });

  applyLanguage(detectInitialLang(), false);
  if (window.location.hash === '#terms') openLegalModal('terms');
  else if (window.location.hash === '#privacy') openLegalModal('privacy');
})();

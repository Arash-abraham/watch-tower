# راهنمای پیاده‌سازی ماژول ۷: مدیریت و اعتبارسنجی یافته‌ها

**وضعیت (به‌روزرسانی ۲۰۲۶-۱۲-۱۸، شاخهٔ `arena/694797eb-watch-tower`):** بندهای اصلی راهنما در همین شاخه پیاده‌سازی شده‌اند: احراز هویت Sanctum با ability `api`، گرنت‌های programمحور (سه نقش `viewer`/`researcher`/`admin` + دستور `watchtower:grant`)، کل API یافته‌ها (§۱۲: lifecycle، validation، evidence، notes، assign، duplicates/merge/separate/mark-related، گزارش‌های نسخه‌دار + export)، اعلان digest بدون محتوای شواهد، و UI داشبورد (`/login`، `/findings`، `/findings/{id}`، `/grants`). CVSS فقط با کتابخانهٔ `cvss` (وکتور نامعتبر → `ValueError`/`null`+خطا، امتیازِ دستیِ ورودی هرگز پذیرفته نمی‌شود). انحراف‌های عمده نسبت به متن راهنما: **merge گروهی (bulk) پیاده‌سازی نشد** — فقط جفت‌های تکی با provenance کامل؛ «promote» در گزارش‌ها با ساختن اولین draft یکی شد (چرخهٔ گزارش فقط `DRAFT` است)؛ PDF/AI غیرفعال. تست‌های Feature لاراول در CI (job `api-security-tests` با `mongo:7`) اجرا می‌شوند چون این sandbox PHP ندارد. پیش از تغییر کد، متن پایین را با همین شاخه تطبیق دهید.

## ۱. هدف و قواعد غیرقابل‌چشم‌پوشی

یک سیستم یکپارچه برای دریافت، بررسی، دسته‌بندی، ارتباط‌دهی، اعتبارسنجی غیرفعال و گزارش‌سازی یافته‌ها بسازید؛ نه اسکنر جدید و نه سیستم ارسال خودکار باونتی. هر یافته باید به برنامه، دارایی و شواهد واقعی و مجاز متصل باشد.

- خروجی اسکنر **مشاهده** است، نه آسیب‌پذیری تأییدشده. امتیاز confidence، severity و وضعیت تأیید سه مفهوم مستقل‌اند.
- موتور به‌صورت پیش‌فرض هیچ درخواست شبکه‌ای به هدف نمی‌فرستد. آزمایش فعال، دور زدن کنترل دسترسی، حملهٔ مخرب یا دستکاری داده را خودکار نکنید. اعتبارسنجی access control صرفاً با شواهد پژوهشگر و حساب‌های مجاز انجام شود.
- مجوز برنامه و scope را در سرور و در زمان عملیات بررسی کنید؛ `IN_SCOPE` ارسالی کاربر یا اسکنر دلیل مجوز نیست. به‌ویژه قبل از ورود مشاهده، تأیید، تولید گزارش آمادهٔ ارسال و هر کار فعال دوباره scope را بررسی کنید. موارد ناشناخته/خارج از scope قابل اقدام یا گزارش به آن برنامه نیستند.
- شواهد، impact، CVSS، مراحل بازتولید و تصاویر را جعل نکنید. گزارش بدون بخش لازم باید آن بخش را «ارائه نشده/تأیید نشده» بنامد.
- در صورت خطای احراز هویت، مجوز، ارزیابی scope، ذخیرهٔ امن یا ثبت ممیزی حساس، fail closed عمل کنید. خطاهای قابل‌بازیابی را بدون افشای داده به کاربر نمایش دهید.

## ۲. وضعیت واقعی مخزن و آنچه باید حفظ شود

ساختار پروژه سه بخش دارد: `Watch-Tower-Python-Core`, `Watch-Tower-Laravel-Core`, `Watch-Tower-Vue-Js-Core` و پایگاه MongoDB. ماژول‌های قبلی را جایگزین نکنید.

| بخش | محل و وضعیت مبنا | اقدام |
|---|---|---|
| هستهٔ یافته‌ها | `Watch-Tower-Python-Core/core/findings/` شامل `normalizer.py`, `manager.py`, `evidence.py`, `validation.py`, `integrations.py`, `report.py`, `severity.py`, `store.py` | کد و تست موجود را بخوانید؛ تکمیل تدریجی، بدون پیاده‌سازی موازی |
| ورود Recon | `integrations.import_recon_artifact`، دستی و مبتنی بر `workflow_artifacts` نوع `safe_check_findings` | دادهٔ اصلی در مجموعهٔ منبع می‌ماند؛ ورود خودکار امن و idempotent بسازید |
| Scope | `core/scope_intelligence/rules.py`, `evaluator.py` و `core/recon/scope_gate.py` | ارزیابی برنامه‌محور را reuse کنید؛ از scope سراسری دارایی به‌تنهایی نتیجه نگیرید |
| اطلاعات دیگر | `core/asset_intelligence`, `technology_intelligence`, `intelligence`, `recon`, `program_intelligence` | از schema و ID واقعی استفاده کنید، نه فرض روی نام فیلدها |
| Laravel | مسیرها در `Watch-Tower-Laravel-Core/routes/api.php` با prefix `/api/v2.1`؛ بیشتر مسیرهای موجود فقط throttle دارند | احراز هویت و authorization را قبل از نمایش دادهٔ حساس کامل کنید |
| مجوز نمونه | `app/Security/ProgramAccess.php`, `app/Models/ProgramAccessGrant.php` و دو endpoint آرتیفکت Recon | فقط نقطهٔ شروع‌اند؛ provisioning و ایزولاسیون سراسری و runtime verification کامل نیستند |
| رابط | `src/router/index.js`, `src/services/api.js`, `src/components/Content`, `src/components/ui` | صفحات واقعی روی API محافظت‌شده؛ از قرارداد `data`/`meta` موجود پیروی کنید |
| تست | `tests/test_findings_foundation.py` و تست‌های Laravel/Vue موجود | هیچ تست قبلی حذف یا ضعیف نشود |

در نسخه‌های اخیر worktree، hardeningهای اضافی ممکن است در Git ثبت نشده باشند: scope محدودتر در ورودی و بررسی مجدد آن، بررسی یکپارچگی metadata و توانایی `evidence:read`. قبل از اتکا، `git status`, `git diff`, تاریخچه و کد واقعی را بررسی کنید. وضعیت قبلی تست‌ها تضمین وضعیت فعلی نیست. Laravel و MongoDB در محیط قبلی به‌صورت اجرایی تأیید نشده‌اند.

## ۳. ترتیب اجرا و معیار عبور

1. **موجودی و محیط:** بررسی diff و فایل‌های بالا، تشخیص تغییرات ثبت‌نشده، راه‌اندازی محیط واقعی Laravel/MongoDB و ثبت baseline تست‌ها. از بازنویسی کار دیگران پرهیز کنید.
2. **امنیت سراسری:** هویت، نقش، مجوز برنامه، کنترل مجموعه‌ها و شناسه‌های تو‌در‌تو، ممیزی، حفاظت artifact؛ پیش از ساخت API حساس. عبور: تست HTTP واقعی مجاز و غیرمجاز و cross-program سبز.
3. **هسته و داده:** ورودی اتمیک/idempotent، scope، شواهد، امتیاز، dedupe و lifecycle. عبور: تست race/retry و حفظ provenance.
4. **گزارش و API:** ذخیرهٔ نسخه‌دار و export ایمن، سپس endpointهای محافظت‌شده و تست قرارداد/API.
5. **Vue:** صفحه‌های واقعی متصل به API با مدیریت 401/403، بارگذاری، خطا، دادهٔ خالی و مجوزها؛ بدون mock در production.
6. **اتصال و کیفیت:** integration ماژول‌های ۱–۶، notification، تست سراسری، security review و مستندات. تا تأیید همهٔ معیارها اعلام تکمیل نکنید.

## ۴. احراز هویت و مدل مجوز

### ۴.۱ هویت

از Sanctum موجود استفاده کنید، اما ابتدا سازگاری مدل `User`، provider پایگاه‌داده، migrations کاربران و `personal_access_tokens`، login/session، hash و expiry/revocation توکن را واقعاً اجرا و آزمون کنید. اگر SPA از cookie استفاده می‌کند، stateful domain، CSRF، SameSite، Secure و CORS را درست تنظیم کنید؛ برای bearer token فقط توکن hash‌شده را در دیتابیس نگه دارید. از logging توکن، cookie و Authorization بپرهیزید. کلاینت هیچ هویت، نقش یا grant دلخواهی را تعیین نکند.

### ۴.۲ مجوز

یک policy/service واحد با `deny by default` بسازید. هویت از `request->user()` گرفته شود؛ actor را از header یا body نگیرید. grantهای سرور برای هر `(user_id, program_id)` و نقش‌های مثلاً `viewer`, `researcher`, `program_admin` تعریف شوند؛ admin یک برنامه به‌صورت پیش‌فرض admin کل سیستم نیست. لغو grant فوراً مؤثر شود. اگر واقعاً tenant اضافه می‌کنید، tenant سرور و membership را در **همهٔ** queryها و uniqueness/indexها بگنجانید؛ با نبود مدل tenant ادعای tenant isolation نکنید.

پیشنهاد abilities: `program:read`, `finding:read`, `finding:review`, `evidence:read`, `evidence:write`, `report:write`, `report:export`, `program:admin`. برای هر درخواست، **هم role/grant و هم ability توکن** بررسی شود. sessionهای Sanctum رفتار transient-token خود را دارند و باید جداگانه تست شوند. wildcard token یا global admin را بدون سیاست صریح و ممیزی مجاز نکنید.

- برای list/search/aggregate، محدودیت برنامه و tenant را **در query پیش از pagination و aggregation** اعمال کنید؛ فیلتر رابط یا فیلتر بعد از pagination کافی نیست.
- برای detail/update/delete ابتدا resource ذخیره‌شده را بارگیری کنید، بعد program و ownership آن را بررسی کنید؛ با تغییر `program_id`, `asset_id`, `finding_id`, `report_id` یا `user_id` نباید مجوز ایجاد شود. در روابط تو‌در‌تو، فرزند باید هم به والد و هم به همان برنامه مجاز تعلق داشته باشد.
- متن 401 برای ناشناس، 403 برای عملیات فاقد نقش و در صورت لزوم 404 برای عدم افشای وجود resource را در کل API یکسان کنید. هیچ مسیر فرعی، آمار کلی، log، جست‌وجو، دانلود یا job ایجادشده توسط API نباید کنترل را دور بزند.
- تمام ۱۷۶ method گزارش‌شده در ممیزی ایستا (شامل resource expansion) را با `php artisan route:list` در زمان اجرا دوباره استخراج و طبقه‌بندی کنید؛ این عدد تضمین همهٔ مسیرهای runtime نیست. `/api/health` فقط اطلاعات سلامت غیرحساس را عمومی بدهد. همهٔ endpointهای دیگر را با نیاز واقعی بررسی کنید؛ تغییر جمعی middleware بدون محدودسازی query، ایزولاسیون ایجاد نمی‌کند.

## ۵. مدل MongoDB و قرارداد شناسه‌ها

از collectionهای پیشنهادشده زیر، تنها آنچه واقعاً لازم است بسازید و schema version ثبت کنید. IDها در لایهٔ API رشته‌اند، ولی داده‌های قبلی ممکن است `ObjectId` باشند؛ از helperهای موجود مانند `App\Support\Mongo::idVariants` استفاده کنید و رفتار string/ObjectId را در تست بررسی کنید.

| Collection | فیلدهای کلیدی | ایندکس و نکته |
|---|---|---|
| `finding_observations` | `_id, finding_id, source_type, source_id, program_id, asset_id, endpoint, category, rule_id, detected_at, ingested_at, source_collection, source_record_id` | unique روی `(source_type, source_id)` با namespace کافی؛ شاخص finding/program/time؛ منبع خام را تغییر ندهید |
| `vulnerability_findings` | `_id, program_id, asset_id, endpoint, category, fingerprint, title, status, validation_status, severity, confidence, first_observed_at, last_observed_at, version` | unique روی fingerprint نسخه‌دار و program؛ index روی program/status/category/severity/time؛ scope از confidence جدا |
| `finding_evidence` | `finding_id, program_id, type, source, collected_at, storage_ref, sha256, sensitivity, redaction_status, expires_at` | index روی finding/program؛ فایل خارج از public root؛ reference هرگز URL عمومی نباشد |
| `finding_validation_history`, `finding_status_history`, `finding_scores`, `finding_audit_logs` | finding/program/actor/time، before/after یا مدل امتیاز | append-only؛ ایندکس `(finding_id, time)` و برنامه؛ هیچ توکن یا raw body در log |
| `finding_relationships` | `program_id, left_id, right_id, kind, status, actor, reason, history` | زوج canonical و unique؛ از رابطهٔ بین برنامه‌ای جلوگیری |
| `vulnerability_reports` | `finding_id, program_id, draft_id, version, fields, evidence_ids, created_by, created_at` | نسخهٔ immutable، optimistic locking، index finding/version؛ هیچ ارسال خودکار |
| `finding_recommendations` | finding/program/reason/evidence/action/confidence/manual/status | lifecycle و index مناسب؛ recommendation اثبات نیست |

TTL را فقط پس از تعریف سیاست حقوقی/عملیاتی، دورهٔ نگهداری، نسخهٔ گزارش، audit و حذف ایمن artifact فعال کنید. برای دادهٔ حساس encryption at rest، مدیریت کلید، backup و محدودیت دسترسی MongoDB را در deployment تعریف کنید. Indexها باید در Python و migrationهای Laravel هم‌ساز باشند؛ در Mongo واقعی و با دادهٔ موجود تست شوند. در صورت نیاز به تراکنش، replica set واقعی لازم است؛ mongomock جایگزین آن نیست.

## ۶. ورود و نرمال‌سازی

1. Adapterهای مشخص برای Module 4 security events، Module 5 آرتیفکت تأییدشده و Module 6 recommendation بنویسید. هر change/recommendation به‌طور خودکار vulnerability نیست. manual و Nuclei را نیز با نوع و schema مشخص بپذیرید؛ منبع ناشناخته یا payload نامعتبر رد شود.
2. منبع، شناسهٔ اصلی، timestamp، ابزار/نسخه، برنامه، دارایی، endpoint، دسته، rule/template، severity خام و مرجع شواهد را حفظ کنید. دادهٔ خام را در محل اصلی محافظت‌شده نگه دارید؛ در سند نرمال‌شده از کپی body یا credential پرهیز کنید.
3. URL فقط HTTP(S) معتبر؛ userinfo ممنوع، query/fragment و مقادیر حساس در متن ذخیره نشوند. path می‌تواند حاوی token/PII باشد: redaction و سیاست نگهداری لازم است. برای fingerprint از نسخه‌بندی و canonicalization مشخص استفاده کنید و بدون حفظ plaintext، تمایز parameter/object/security boundary را حفظ کنید؛ hash بدون کلید در برابر حدس محرمانه نیست.
4. برنامه را از دیتابیس پیدا کنید؛ scope را با قواعد همان برنامه بررسی کنید. exclusion، conflict، inactive یا unknown باعث رد/قرنطینهٔ غیرقابل‌اقدام شود. asset باید متعلق به برنامه و واقعاً با host/URL هدف منطبق باشد؛ global `scope_status` یا صرف عضویت asset کافی نیست. هر دو inclusion و exclusion شامل scheme/port/path و ambiguityهای encoding بررسی شوند. روی redirect خارج از scope کاری انجام نشود.
5. کلید idempotency مربوط به source را با unique index و fingerprint مرتبط استفاده کنید. ثبت observation، finding، evidence و audit باید تراکنشی یا با الگوی قابل‌بازیابی/outbox باشد؛ crash بین دو write نباید رکورد یتیم یا مشاهدهٔ از‌دست‌رفته تولید کند. import ناقص/تکراری و race را تست کنید.

## ۷. taxonomy، validation و امتیاز

Taxonomy قابل توسعه با مقدار `OTHER` داشته باشید: access control/IDOR/BOLA/BFLA، auth/session، misconfiguration، disclosure، injection/XSS/CSRF/SSRF، file/business logic، API/rate limit/inventory، exposed service/TLS/storage، mobile/crypto/component. mapping ابزار را جدا و versioned نگه دارید؛ عنوان template به‌تنهایی اثبات نیست.

Validation statusهای `UNREVIEWED`, `EVIDENCE_RECEIVED`, `PRELIMINARY_VALIDATION`, `REQUIRES_MANUAL_REVIEW`, `STRONG_EVIDENCE`, `CONFIRMED_BY_RESEARCHER`, `FALSE_POSITIVE`, `INCONCLUSIVE` را مستقل از lifecycle ثبت کنید. هر ارزیابی method، evidence IDهای بررسی‌شده، confidence، فقدان داده، actor/component، زمان و توضیح دارد. سیستم مجاز به ثبت `CONFIRMED_BY_RESEARCHER` نیست؛ پژوهشگر مجاز با شواهد و دلیل باید صریحاً اقدام کند. بررسی‌های passive فقط metadata، سازگاری و integrity شواهد را ارزیابی کنند؛ fingerprint فناوری یا advisory به‌تنهایی آسیب‌پذیری را تأیید نکند.

**Confidence پیشنهادی:** وزن‌های evidence 30، reproducibility 20، reliability 15، validation 20، scope certainty 10، freshness 5؛ version و weights ذخیره شوند. برای هر عامل input، contribution، missing و explanation را برگردانید، مجموع را روی ۰–۱۰۰ normalize کنید. شواهد تکراری یا نامعتبر امتیاز را بالا نبرند. وزن‌ها با validation و مجوز admin تغییر کنند؛ score به‌تنهایی هیچ transition ندهد.

**Severity:** `INFORMATIONAL`, `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`، به‌همراه raw scanner severity، severity پژوهشگر، rationale و impact evidence. CVSS 3.1/4.0 را فقط با کتابخانهٔ معتبر و vector کامل نسخهٔ درست محاسبه کنید؛ در غیر این صورت null و هشدار. bounty/reward یا confidence مبنای افزایش severity نیست.

## ۸. مدیریت شواهد

- ingestion فقط نوع‌های صریح و allowlist: metadata درخواست/پاسخ، نام header و status، excerpt سانیتایز‌شده، DNS، fingerprint، خروجی اسکنر، یادداشت، مراحل، screenshot reference و event. ورودی arbitrary object و HTML خام را بدون بررسی نپذیرید.
- قبل از persistence، Authorization/Proxy-Authorization، Cookie/Set-Cookie، bearer/API key، token در query و سایر secretها حذف یا جایگزین شوند. دادهٔ شخصی و body فقط در حد ضرورت با بازبینی انسانی؛ redaction regex به‌تنهایی تضمین کامل نیست. مقدارهای redacted و classification/روش/زمان را ثبت کنید، نه secret اصلی.
- برای uploadها سقف اندازه، تعداد، MIME allowlist و بررسی محتوا/magic bytes، نام تصادفی سروری، خارج از public web root، عدم اجرای فایل و quarantine/malware handling تعیین کنید. فایل HTML/ SVG فعال را inline اجرا نکنید. اگر زیرساخت امن وجود ندارد upload را disable نگه دارید.
- `sha256` برای صحت انتقال/تغییرات تصادفی کافی است، نه اثبات اصالت در برابر مهاجمی که hash را هم عوض می‌کند. برای tamper evidence از HMAC/امضای مناسب با کلید مدیریت‌شده یا لاگ append-only محافظت‌شده استفاده کنید. دسترسی و دانلود با policy، audit و header مناسب (`attachment`, `nosniff`)؛ قبل از هر file open مجوز چک شود.
- Vue با interpolation متن رندر کند؛ از `v-html` برای دادهٔ نامطمئن استفاده نشود. Markdown/HTML با sanitizer معتبر و CSP ایمن و allowlist URL؛ از `javascript:` جلوگیری شود. list عمومی یا notification هرگز raw evidence یا مسیر فایل ندهد.

## ۹. Deduplication و correlation

Fingerprint دقیق شامل program، asset canonical، endpoint نرمال‌شده، category، rule ID و parameter/object/security boundary باشد؛ قالب و نسخهٔ fingerprint ثبت شوند. اگر rule وجود ندارد محافظه‌کارانه source identity را لحاظ کنید تا موارد مستقل ادغام نشوند. similarity صرفاً پیشنهاد `LIKELY_DUPLICATE` یا `RELATED` است، نه merge خودکار. endpoint یا boundary متفاوت به‌تنهایی مستقل تلقی شود مگر پژوهشگر مجاز پس از بررسی خلاف آن را ثبت کند.

Merge/separate/mark-related باید actor، دلیل، تاریخ و جهت رابطه را با تاریخچهٔ append-only نگه دارند؛ original observations و evidence حذف نشوند. جلوگیری از self-link، cycle، duplicate link و cross-program relationship؛ با optimistic locking/transaction و تست هم‌زمانی. هنگام جداکردن مشخص کنید کدام observation به کدام canonical finding بازمی‌گردد؛ جداکردن صرفِ برچسب کافی نیست.

Correlation با asset، scope snapshot، technology observations، recon run/artifact، intelligence events، advisory و recommendation از طریق ID معتبر و بررسی مالکیت برنامه انجام شود. timestamp و منبع را نمایش دهید و ارتباط را «زمینه» بنامید، نه اثبات exploitability یا causation.

## ۱۰. چرخهٔ عمر و مرور انسانی

وضعیت‌ها: `NEW`, `NEEDS_TRIAGE`, `UNDER_REVIEW`, `AWAITING_EVIDENCE`, `REQUIRES_MANUAL_VALIDATION`, `VALIDATED`, `REPORT_READY`, `SUBMITTED`, `ACCEPTED`, `DUPLICATE`, `INFORMATIVE`, `REJECTED`, `FALSE_POSITIVE`, `RESOLVED`, `REOPENED`, `ARCHIVED`.

یک transition table واحد در service با تست exhaustive تعریف کنید. نمونهٔ مسیر مجاز: `NEW → NEEDS_TRIAGE → UNDER_REVIEW → REQUIRES_MANUAL_VALIDATION → VALIDATED → REPORT_READY → SUBMITTED → ACCEPTED → RESOLVED → REOPENED`. از review به awaiting/false positive/duplicate با دلیل می‌توان رفت؛ برگشت به review و archive فقط طبق جدول صریح. برای `VALIDATED` تأیید پژوهشگر و evidence؛ برای `REPORT_READY` scope فعلی، تأیید انسانی و گزارش کامل؛ برای `SUBMITTED` ثبت دستی پژوهشگر؛ برای `ACCEPTED` تصمیم ثبت‌شدهٔ پلتفرم لازم است. هیچ score سیستم این حالت‌ها را خودکار ایجاد نکند.

هر تغییر `{from,to,actor,timestamp,reason,note,evidence_ids,version}` ثبت کند، evidenceها متعلق به همان finding باشند، actor از auth بیاید و concurrency conflict به 409 منجر شود. Assignment فقط به عضو مجاز همان برنامه؛ comments/notes ورودی نامطمئن، محدود، redacted، versioned و audit‌شده باشند.

## ۱۱. گزارش و اعلان

یک report service مستقل از validation بسازید: draft نسخه‌دار با optimistic locking، نویسنده و evidence references، قابل ویرایش، به‌همراه template `generic`, `hackerone`, `bugcrowd`, `yeswehack`, `intigriti` قابل پیکربندی. از راهنمای عمومی پلتفرم در زمان توسعه استفاده کنید؛ الزامات را جعل نکنید. بخش‌ها: عنوان، summary، program/asset/endpoint/component، category/CWE/CVSS معتبر، description، preconditions، مراحل تأییدشدهٔ پژوهشگر، expected/actual، impact واقعی، evidence redacted، remediation و references. اطلاعات خالی/تأییدنشده آشکار باشند.

Export `Markdown`, HTML escaped/sanitized و JSON را با کنترل برنامه/finding/report انجام دهید. PDF تنها اگر renderer امن و تست‌شده موجود است؛ فایل‌ها و URL خارجی از renderer fetch نشوند (SSRF). لینک‌ها و محتوای markup نامطمئن sanitize شوند؛ دانلود `Content-Disposition: attachment` و `X-Content-Type-Options: nosniff`. تولید draft به معنی آمادگی یا ارسال نیست. هیچ ارسال خودکار به پلتفرم صورت نگیرد.

Notification از زیرساخت Telegram/Discord موجود، در قالب event/outbox با idempotency key، cooldown/rate limit و تنظیمات کاربر/برنامه؛ شامل شناسه، عنوان پاک‌سازی‌شده، وضعیت، severity و confidence. بدون token، PII، request/response یا فایل. delivery failure/retry را ممیزی کنید و هیچ ارسال خارج از دسترسی برنامه انجام ندهید.

## ۱۲. Laravel API پیشنهادی

با route group `auth:sanctum`, throttle و policyهای برنامه/resource و response conventions موجود پیاده‌سازی کنید. هیچ endpoint زیر فعلاً صرفاً به دلیل وجودش در این جدول پیاده‌سازی‌شده نیست. همهٔ نوشتن‌ها validation، actor سروری، version و audit دارند.

| مسیر زیر `/api/v2.1` | عملیات و کنترل |
|---|---|
| `GET/POST /findings` | list محدود به grant با filter/search/pagination؛ ingest فقط role و scope مجاز |
| `GET/PATCH /findings/{id}` | detail/edit فقط پس از authorization resource؛ program/owner غیرقابل‌تغییر دلخواه |
| `POST /findings/{id}/transition` و `GET .../history` | بررسی جدول، evidence متعلق به finding و تاریخچه |
| `POST /findings/{id}/validate` و `GET .../validation-history` | passive یا تأیید انسانی با role، scope، audit؛ بدون active testing |
| `GET/POST /findings/{id}/evidence` و `GET/DELETE .../evidence/{evidenceId}` | محدودسازی parent/program، redaction، retention و دسترسی مجزا |
| `GET /findings/{id}/duplicates`, `POST .../merge`, `.../separate`, `.../mark-related` | هر دو resource همان برنامه و مجوز؛ history و provenance |
| `GET/POST /findings/{id}/notes`, `POST .../assign` | عضو و actor سروری؛ sanitize و audit |
| `POST /findings/{id}/reports`, `GET .../reports`, `GET/PATCH /reports/{reportId}`, `GET /reports/{reportId}/export` | همه به finding و برنامه مجاز متصل، نسخه‌دار و دانلود ایمن |
| `GET /findings/{id}/recommendations`, `POST .../{recommendationId}/dismiss` | هر recommendation متعلق به همان finding و برنامه |

از `DELETE` فیزیکی دادهٔ دارای سابقه بدون retention policy خودداری کنید؛ archive با قابلیت audit را ترجیح دهید. در ایجاد job، scope و مجوز را هنگام enqueue و مجدداً هنگام اجرا چک کنید. consumer داخلی با service identity مجزا، حداقل دسترسی و احراز هویت service-to-service کار کند؛ Python collector را به endpoint عمومی بدون auth وصل نکنید.

## ۱۳. رابط Vue

در `src/services/api.js` متدهای واقعی با URL نسبی `/api/v2.1`، credentials/session یا bearer امن و رسیدگی به expiry اضافه کنید. routeهای lazy و navigation را طبق الگوی پروژه اضافه کنید. صفحات:

1. Overview با شمارنده‌های دقیق و denominator روشن (مشاهدهٔ بررسی‌نشده = finding تأییدشده نیست).
2. Explorer با فیلتر برنامه/asset/category/status/severity/confidence/source/date، مرتب‌سازی و pagination سروری.
3. Detail شامل program، scope فعلی، validation در برابر confirmation، severity، breakdown، evidence، منبع، تاریخچه و رویدادهای مرتبط.
4. Evidence viewer امن، duplicate review، workspace مرور و assignment/notes با دکمه‌هایی که واقعاً API را فراخوانی می‌کنند.
5. Report editor، history/version conflict، preview سانیتایز و export مجاز.

فیلتر نمایش نقش، جایگزین policy سرور نیست. حالت‌های loading، empty، 401، 403، 404، 409 و API unavailable، صف و دادهٔ قدیمی را پوشش دهید. دادهٔ دمو نباید در production fallback شود.

## ۱۴. تست و CI

در Python با fixture/mongomock و تست جداگانهٔ Mongo واقعی: ورودی معتبر/خراب/منبع ناشناخته، scope unknown/out/exclusion، asset نادرست، دوباره‌کاری و crash/race؛ dedupe exact/شبیه ولی مستقل/merge/separate و provenance؛ شواهد redaction/integrity/اندازه؛ confidence و severity مستقل و CVSS نامعتبر؛ transitionهای معتبر/نامعتبر/concurrent؛ report بدون جعل و escape و نداشتن درخواست شبکه؛ adapterهای Modules 1–6.

در Laravel با HTTP واقعی و MongoDB آزمایشی: guest، token نامعتبر/منقضی/لغوشده/فاقد ability، viewer/researcher/admin، grant لغوشده، user دیگر، برنامه دیگر، tenant دیگر اگر وجود دارد، تغییر ID و nested parent، search/aggregate/pagination، upload/download/export، assignment، background job و audit failure. هم موارد مجاز و هم غیرمجاز را تست کنید. `actingAs` مفید است اما برای lifecycle توکن/session کافی نیست؛ تست persistence، revocation و CSRF جدا لازم است. اگر Mongo در security job در دسترس نباشد job باید fail شود، نه skip.

در Vue با Vitest: فیلتر و pagination، 401/403، جزئیات و history، mutationها و conflict نسخه، متن مخرب/لینک نامطمئن و عدم استفاده از `v-html`. end-to-end واقعی با دو کاربر و دو برنامه نیز اضافه شود.

فرمان‌های نمونه (با تنظیمات پروژه و دیتابیس disposable؛ ممکن است نیاز به آماده‌سازی migrations و serviceها داشته باشند):

```sh
cd Watch-Tower-Python-Core
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v

cd ../Watch-Tower-Vue-Js-Core
npm ci && npm test && npm run build

cd ../Watch-Tower-Laravel-Core
composer install
cp .env.example .env
php artisan key:generate
DB_URI=mongodb://127.0.0.1:27017 MONGODB_DATABASE=watchtower_auth_tests WATCHTOWER_REQUIRE_MONGO=1 php artisan test --filter=ProgramEvidenceAuthorizationTest
DB_URI=mongodb://127.0.0.1:27017 MONGODB_DATABASE=watchtower_auth_tests WATCHTOWER_REQUIRE_MONGO=1 php artisan test
```

PHP سازگار با `composer.json`، Composer، extension MongoDB و Mongo واقعی لازم‌اند. مقدار `MONGODB_DATABASE` تنها در صورتی مؤثر است که نسخهٔ checkout آن را در `config/database.php` پشتیبانی کند؛ در غیر این صورت تنظیم اتصال آزمایشی مجزا انجام دهید. از Mongo production در تست استفاده نکنید. workflow `.github/workflows/ci.yml` باید Python، Vue، PHP lint، تست واقعی authorization و Mongo service را اجرا کند؛ فعال‌شدن workflow و branch protection را در GitHub واقعاً بررسی کنید. نتیجهٔ skip یا نبود runtime را صریحاً گزارش کنید.

## ۱۵. چک‌لیست نهایی تحویل

- [ ] هیچ endpoint حساس عمومی یا فقط throttle نیست؛ همهٔ list/detail/nested/job/download و منابع متقاطع با policy واقعی محافظت شده‌اند.
- [ ] تست‌های واقعی token/session، نقش، program، tenant در صورت وجود، IDOR و evidence/report روی Laravel و MongoDB موفق‌اند.
- [ ] ورود شواهد و دادهٔ خام محدود، redacted، دارای provenance، integrity و retention است؛ سرور هر بار scope را بررسی می‌کند.
- [ ] duplicate grouping/merge/separate قابل بازگشت و audit است؛ هیچ provenance از بین نرفته است.
- [ ] validation انسانی، severity مستقل، confidence توضیح‌پذیر و lifecycle با کنترل concurrent درست کار می‌کنند.
- [ ] گزارش‌ها نسخه‌دار، ویرایش‌پذیر و با مجوز قابل export هستند؛ هیچ ارسال خودکاری ندارند.
- [ ] رابط Vue به API واقعی و محافظت‌شده متصل است؛ notification امن و deduplicated است.
- [ ] integration ماژول‌های ۱–۶ با دادهٔ واقعی/fixture مطابق schema و بدون traffic غیرمجاز تأیید شده است.
- [ ] تست‌های موجود و جدید، build و CI اجباری سبز؛ نتایج و تست‌های اجرا‌نشده دقیق ثبت شده‌اند.
- [ ] راهنمای عملیاتی، migration/rollback، backup، بازیابی، مدیریت کلید و حساب، تهدیدها و محدودیت‌ها به‌روز شده‌اند.

تا زمان تکمیل و تأیید موارد بالا، **ماژول ۷ و امنیت سراسری را کامل یا production-ready اعلام نکنید.**

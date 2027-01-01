# استاندارد توسعه Workerهای Bot-Arbitrage

> به‌روزرسانی سیاست پنل (2026-12-30): [OWNER_PANEL_POLICY.md](OWNER_PANEL_POLICY.md) در موارد مربوط به زمان‌بندی، مسیرهای پنل و کنترل Normal، جایگزین توضیحات قدیمی این سند است. مفاد اجرایی و گیت Trial تغییری ندارند.


## گزارش تکمیل QuickSwap و الگوی مرجع توسعه Workerهای آینده

| مشخصه | مقدار |
| --- | --- |
| نسخه سند | 1.0.0 — تأییدشده توسط مالک (2026-12-30) |
| پروژه | elvito2808/Bot-Arbitrage |
| چارچوب مدیریت توسعه | Agent-Management-Framework 2.0.0، پین تأییدشده `95ea56940489ec864d22cab23ad7149e38e6ad5a` |
| مبنای توسعه QuickSwap | QS-REQ-02 و QS-PLAN-02 |
| نسخه مرجع کد برای این گزارش | `2242523e47ffa66ead570e8144f6e1d287a02904` (main، ادغام PR #35) |
| Git tree مرجع | `24ccebcaab95445a89e0f455a6f1101f522ae1fc` |
| تاریخ مشاهده و پذیرش کنسول | 2026-12-29، طبق خروجی‌های ارسالی مالک |
| وضعیت انتشار این سند | تأیید صریح مالک برای ثبت در مخزن در 2026-12-30 |
| مسیر ثبت | `project/WORKER_DEVELOPMENT_STANDARD.md` |

### هدف و شیوه استفاده

این سند نتیجه تجربه توسعه QuickSwap از یک Worker قیمت‌خوان مستقل به یک Worker قابل اجرای آربیتراژ، یکپارچه با NetSwap و KuCoin مشترک است. هم گزارش کار گذشته است و هم **استاندارد اجرایی تأییدشده برای توسعه هر Worker جدید**. هدف آن است که Agent 0 در توسعه بعدی، این سند و آخرین کد را به‌عنوان مبنا به کار بگیرد و مالک مجبور نباشد تصمیم‌های قبلی، ساختار منو، شیوه محاسبه و الگوی لاگ را دوباره توضیح دهد.

با تأیید مالک در 2026-12-30، قواعد عمومی این سند باید در توسعه‌های بعدی رعایت شوند؛ مقادیر اختصاصی QuickSwap صرفاً مرجع همان Worker هستند. دستور صریح جدید مالک بر تصمیم قدیمی اولویت دارد. `AGENTS.md`، آخرین کد و مستندات عملیاتی جاری نیز باید در آغاز هر کار بررسی شوند. سند فنی پیشین `project/evidence/quickswap/DEX DEVELOPMENT STANDARD.md` برای جزئیات پروتکل‌ها مفید است، اما بخش‌های تاریخی آن و مستندات QS05/QS06 پیش از تصمیم‌های اصلاحی، سیاست جاری مالک را جایگزین نمی‌کنند. این سند هیچ تغییر یا مجوز عملیاتی مستقلی ایجاد نمی‌کند.

---

## 1. نتیجه توسعه و دامنه پذیرش

پیش از این توسعه، NetSwap Worker عملیاتی مرجع پروژه بود و QuickSwap برای محاسبه قیمت یک مسیر V2 به‌صورت read-only آماده شده بود. هدف ارتقا، تکمیل هر دو سوی DEX و CEX، مدیریت معامله و موجودی، اجرای مستقل Workerها و امکان نظارت از CLI و پنل بود؛ نه ایجاد رباتی جداگانه با برنامه تکراری یا تغییر رفتار NetSwap.

در نسخه مرجع:

- NetSwap دو مسیر METIS/m.USDT و METIS/m.USDC دارد؛ QuickSwap مسیر مستقیم ORBS/USDC.e در Polygon با بازار متناظر ORBS/USDT در KuCoin دارد.
- هر Worker قیمت DEX خود را مستقل محاسبه می‌کند؛ تولید قیمت KuCoin از چرخه Workerها جدا شده است.
- یک هماهنگ‌کننده مشترک، حساب و ریسک انجام معاملات را مدیریت می‌کند؛ قفل مالی به Worker تعلق ندارد.
- Workerها Start، Stop، Restart، Mode، Configuration، Console، Arbitrage Log، Error Log و Profit مستقل دارند. یک سرویس میزبان مشترک می‌تواند این Workerهای منطقی را اجرا کند.
- منطق Dry-Run و مسیر کدنویسی‌شده Normal برای QuickSwap وجود دارد؛ حساب واقعی و موجودی شبیه‌سازی‌شده جدا هستند.
- لاگ چندخطی NetSwap بازگردانده شد و QuickSwap طبق نمونه‌ای که مالک تعیین کرد همان سبک را دارد.
- اشکال دریافت قیمت ORBS از دفتر سفارش KuCoin رفع شد. در آخرین نمونه‌های ارسالی، برای هر دو Worker قیمت DEX، قیمت CEX و سود هر جهت محاسبه و نمایش داده شده‌اند و مالک این نتایج را پذیرفته است.

**مرز پذیرش:** خروجی‌های مورد پذیرش، شواهد اجرای موفق چرخه‌های قیمت و بررسی فرصت در Dry-Run هستند. این شواهد نه ارسال یا موفقیت معامله واقعی را ثابت می‌کنند، نه سلامت دائمی RPC، نه پذیرش نهایی تمام صفحات پنل پس از آخرین اصلاح. نسخه دقیق فعال VPS از روی لاگ قابل تعیین نیست. آخرین SHA مشاهده‌شده در `DEPLOYMENT_STATUS.md` را نباید با SHA مرجع Git یکی فرض کرد. Normal روی VPS، دسترسی‌ها و موجودی‌های واقعی، پذیرش نهایی پنل و سایر آزمون‌های عملیاتی باقی‌مانده، جداگانه بررسی می‌شوند. MMFinance و Ubeswap همچنان read-only هستند.

## 2. تصمیم‌های ثابت مالک برای توسعه‌های بعدی

این بخش تصمیم‌های عمومی تأییدشده در توسعه QuickSwap را ثبت می‌کند. در کار بعدی نباید دوباره درباره آن‌ها سؤال شود مگر آنکه یک Worker واقعاً ویژگی ناسازگار داشته باشد یا مالک سیاست را تغییر دهد.

| شناسه | سیاست |
| --- | --- |
| W-01 | الگوی عملکرد و ترتیب معامله NetSwap حفظ شود؛ تغییر لازم برای ویژگی شبکه/DEX جدید محدود، مستند و قابل آزمون باشد. |
| W-02 | حجم معامله بر حسب مقدار ثابت توکن پایه تعریف شود: همان مقدار در خرید و فروش. قیمت بر حسب دارایی مظنه به ازای یک واحد توکن پایه باشد. |
| W-03 | قیمت KuCoin از تولیدکننده مشترک و مستقل دریافت شود؛ دوره به‌روزرسانی 15 ثانیه و اعتبار پیش‌فرض 15 ثانیه؛ اعتبار از پنل قابل تنظیم است. قیمت نامعتبر یا غایب = رد همان چرخه بدون انتظار برای دریافت قیمت. |
| W-04 | حساب Classic Spot در KuCoin مشترک باشد؛ کنترل موجودی، رزرو و تعارض معاملات در سطح هماهنگ‌کننده انجام شود. بررسی فرصت‌ها مستقل و هم‌زمان است. |
| W-05 | قفل اجرای مالی را هماهنگ‌کننده مشترک مدیریت کند، نه یک Worker در تمام مدت فعال بودن. در معماری فعلی پذیرش مالی سری است؛ Worker دیگر همچنان قیمت می‌گیرد. فرصت معطل در صف برای معامله بعدی ذخیره نشود. |
| W-06 | ارزش تمام استیبل‌کوین‌های مورد استفاده در محاسبه برابر 1:1 با USDT فرض شود. هیچ دریافت نرخ تبدیل، تست برابری قیمت یا تبدیل خودکار انجام نشود. هویت و موجودی واقعی دارایی‌ها مستقل باقی بماند. |
| W-07 | کارمزد معاملاتی KuCoin برای مدل محاسباتی 0.1% مبلغ USDT، برای خرید و فروش و هر دو Worker. در Normal داده واقعی fill و fee نیز ثبت شود. |
| W-08 | نهایی‌شدن، تلاش مجدد، محاسبه موجودی و ترتیب اجرای معامله مانند سیاست NetSwap؛ تفاوت‌های واقعی شبکه (توکن native، فرمت gas، finality و رسید) جداگانه پیاده‌سازی شوند. |
| W-09 | Workerها Mode و Start/Stop/Restart مستقل دارند. تنها زیرساخت، حساب و هماهنگ‌کننده مشترک‌اند. کنترل کلی ربات از منوی اصلی انجام می‌شود. |
| W-10 | لاگ چرخه‌ها به سبک اصلی NetSwap و نمونه تأییدشده QuickSwap، چندخطی و خوانا؛ کنسول زنده، نه 50 خط آخر. |
| W-11 | پنل قیمت و لاگ واقعی موتور را نمایش دهد. پیش‌فرض ارسال مشاهده هر چرخه است؛ فقط اگر بار اندازه‌گیری‌شده مشکل ایجاد کرد، تجمیع/نمونه‌برداری پنل هر 10 چرخه طبق اجازه مالک ممکن است. منطق محاسبه، کنسول و همه خطاها نباید نمونه‌برداری شوند. |
| W-12 | اطلاعات RPC و KuCoin از عملیات واقعی خود موتور حاصل شود؛ Refresh پنل نباید اتصال/تست جدید را القا یا آغاز کند. |
| W-13 | پس از تأیید اطلاعات استخر، توکن‌ها، رفتار مورد انتظار و هزینه‌های محاسباتی توسط مالک، اثبات یا گواهی بیرونی اضافی مطالبه نشود. کنترل‌های فنی لازم در زمان اجرا پابرجاست. |
| W-14 | بدون دستور مالک، شکل لاگ، ساختار منو، دسترسی، مدت اعتبار Verify، الگوریتم، هزینه‌ها، حجم معامله و تنظیمات سایر Workerها تغییر نکند. محدودیت یا قابلیت اضافی به سلیقه Agent وارد نشود. |
| W-15 | Dry-Run، آزمون آفلاین، پذیرش نسخه و مجوز Normal چهار مفهوم جدا هستند. هیچ‌یک به‌تنهایی مجوز معامله واقعی نیست. |

**توضیح W-14:** در اصلاح انجام‌شده، محدودیت زمانی مستقل پنج‌دقیقه‌ای Verify برای نشست احراز هویت‌شده مالک حذف شد. این تصمیم به معنی حذف ورود، MFA، CSRF یا قواعد موجود نشست نیست. هیچ زمان‌بندی یا فرایند احراز هویت جدیدی نباید بدون خواست مالک اضافه شود.

## 3. مشخصات اختصاصی QuickSwap (نمونه تکمیل‌شده شناسنامه Worker)

| فیلد | مقدار یا قرارداد |
| --- | --- |
| شناسه Worker | `polygon_quickswap_v2` |
| شبکه، Chain ID | Polygon PoS، 137 |
| DEX و مدل | QuickSwap V2، Constant Product، مسیر مستقیم بدون Aggregator |
| دارایی پایه | ORBS، 18 رقم اعشار |
| آدرس ORBS | `0x614389EaAE0A6821DC49062D56BDA3d9d45Fa2ff` |
| دارایی مظنه DEX | USDC.e، 6 رقم اعشار |
| آدرس USDC.e | `0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174` |
| LP | `0xB2b6D423e535b57aaD06E9866803B95fB66152EA` |
| Router V2 | `0xa5E0829CaCEd8fFDD4De3c43696c57F7D7A678ff` |
| Factory | `0x5757371414417b8C6CAad45BaeF941aBc7d3Ab32` |
| توکن native | POL، 18 رقم اعشار؛ استیبل‌کوین نیست |
| مقدار ثابت | 10,000 ORBS، برابر `10000 × 10^18` واحد اتمی؛ exact-out در خرید، exact-in در فروش |
| جفت CEX | ORBS/USDT، شناسه API: `ORBS-USDT` |
| کارمزد LP | 0.3% دارایی ورودی |
| هزینه شبکه برای محاسبه سود | 0.004471 USDT برای هر تلاش سواپ |
| سقف هزینه native | 0.5 POL برای هر تراکنش |
| ذخیره native محفوظ | 5 POL در کیف پول |
| حداقل سود | 0.2 USDT؛ شرط سخت‌گیرانه بیشتر از آستانه طبق سیاست موجود |
| کارمزد CEX | 0.001 از ارزش USDT هر خرید/فروش، با گرد کردن مطابق قواعد مظنه |
| RPC پیش‌فرض تعریف‌شده در کد | `https://polygon-bor-rpc.publicnode.com`؛ آدرس واقعی انتخابی می‌تواند در پیکربندی محلی متفاوت باشد |

مقادیر LP، توکن، نرخ LP و هزینه شبکه به تأیید مالک رسیده‌اند. کارمزد LP هنگام فروش در همان مقدار ورودی ORBS و هنگام خرید در مقدار ورودی USDC.e است؛ توکن ثالث یا کسر مجدد LP در محاسبه وجود ندارد. در اسکرین‌شات تاریخی مالک، فروش 10,000 ORBS با LP fee برابر 30 ORBS و خرید همان مقدار با LP fee حدود 0.171 USDC.e مشاهده شد. مبلغ گس که شبکه از POL کسر می‌کند موضوع جداگانه‌ای است؛ نرخ ثابت USDT صرفاً فرض محاسبه سود است.

### 3.1 تنظیمات اجرایی الگو

| تنظیم | پیش‌فرض طراحی QuickSwap | کاربرد |
| --- | --- | --- |
| دوره چرخه DEX | 5 s | دریافت قیمت و بررسی فرصتی مستقل |
| فاصله تلاش مجدد | 5 s | تنها پس از شکست قطعی مجاز |
| تعداد تلاش DEX | حداکثر 2 | تلاش اول و حداکثر یک retry |
| اعتبار قیمت DEX | 10 s | از مشاهده اصلی، نه زمان بازنشر |
| دوره به‌روزرسانی موجودی | 1800 s | مشاهده تشخیصی دوره‌ای؛ قبل معامله نیز خواندن ضروری |
| دوره بررسی نقدینگی | 300 s | تشخیص دوره‌ای؛ ذخایر برای هر quote همچنان خوانده می‌شوند |
| DEX slippage | 1 bps (0.01%) | محاسبه حد تراکنش، مطابق تنظیم اجرایی |
| Deadline و انتظار رسید | هرکدام 30 s | پایان انتظار به معنی شکست قطعی نیست |
| ضریب gas | 2 | بر اساس مدل هزینه Polygon و تنظیم مجاز |
| دوره انتشار کوکوین | 15 s | در runtime مشترک فعلی ثابت؛ مستقل از TTL |
| TTL کوکوین | 15 s | فیلد `kucoin_validity` در General، دامنه موجود 1 تا 60 ثانیه |

این‌ها پیش‌فرض‌ها/سیاست طراحی ثبت‌شده‌اند، نه گزارشی از همه مقادیر فعلی VPS. پیکربندی قبلی مالک نباید بی‌صدا بازنویسی شود. سقف و ذخیره native، آستانه سود و هزینه ثابت QuickSwap در توسعه Worker جدید به شبکه و انتخاب مالک بستگی دارند؛ کپی کردن عدد POL به شبکه دیگر ممنوع است. Slippage نمایشی UI صرافی هم به‌تنهایی تنظیم ربات را تغییر نمی‌دهد.

## 4. پیاده‌سازی DEX؛ نخستین بخش هر Worker

### 4.1 ترتیب کار و اعتبارسنجی

1. درخت مستقل `dex/<worker>/` و شناسه ثابت Worker، شبکه و مسیر معاملاتی تعریف یا تکمیل شود. قراردادها، ABI، توکن پایه/مظنه و اعشار از پیکربندی خوانده شوند.
2. RPC و chain ID بررسی شوند. هویت Token، Pair، Router و Factory و ارتباط آن‌ها مطابق پروتکل کنترل شود. برای استخرهای قطعی V2، CREATE2 فقط اگر الگوریتم و init code hash مربوط به همان deployment معلوم باشد، کنترل تکمیلی معتبر است.
3. ذخایر با ترتیب واقعی token0/token1 و در یک بلوک مشخص خوانده شوند؛ hash/timestamp بلوک، تغییر بلوک در صورت reorg و اعتبار quote کنترل شود. قیمت spot به‌تنهایی جای قیمت قابل معامله در حجم هدف را نگیرد.
4. خرید exact-out و فروش exact-in با حجم ثابت محاسبه و با `getAmountsIn` و `getAmountsOut` Router در همان بلوک تطبیق داده شوند. خطای RPC، عمق ناکافی، ذخیره صفر، واحد اشتباه یا quote منقضی به‌صورت مشخص گزارش شود و معامله انجام نشود.
5. محدودیت‌های سواپ، موجودی، نقدینگی، gas، allowance، recipient، deadline و nonce در یک طرح immutable ثبت شوند. بررسی و شبیه‌سازی بدون امضا و بدون ارسال ممکن باشد.
6. امضا، ارسال، خواندن رسید و تعیین نهایی‌شدن در لایه‌ای مستقل از quote پیاده‌سازی شوند. اجرای آفلاین از transport تزریقی و fixture استفاده کند.
7. مسیر Normal ابتدا از نظر مهندسی و آزمون تکمیل شود؛ در آزمون، هیچ کلید واقعی یا سفارش واقعی استفاده نشود. خروجی unsigned باید با serializer واقعی کتابخانه آزموده شود و سپس dry-run service wiring انجام شود.

### 4.2 فرمول QuickSwap V2

اگر Q مقدار اتمی ثابت ORBS، B ذخیره اتمی ORBS و S ذخیره اتمی USDC.e باشد، با ضریب کارمزد ورودی 997/1000:

```text
Sell ORBS / exact input:
  quoteOut = (Q * 997 * S) // (B * 1000 + Q * 997)

Buy ORBS / exact output:
  quoteIn  = (S * Q * 1000) // ((B - Q) * 997) + 1
```

خرید فقط اگر 0 < Q < B و ذخایر معتبر باشند. `//` تقسیم صحیح است؛ جمع 1 در exact-output، از جمله در تقسیم بدون باقیمانده، مطابق قرارداد V2 است. مقادیر با اعشار توکن به واحد انسانی تبدیل می‌شوند؛ قیمت واحد = مبلغ مظنه تقسیم بر حجم پایه. اثر حجم بر قیمت و LP fee در همین فرمول لحاظ شده‌اند؛ دوباره کم کردن fee یا اضافه کردن price impact اشتباه است. حداقل خروجی SELL و حداکثر ورودی BUY با گرد کردن مناسب و slippage تثبیت می‌شوند.

برای V3 یا مدل‌های دیگر، **فرمول V2 را کپی نکنید**. از Quoter یا منبع مناسب همان پروتکل و تمام ویژگی‌های مسیر، fee tier، tick و نقدینگی مؤثر استفاده شود. قیمت خوانده‌شده برای مقدار واقعی، هر دو جهت و وضعیت بلوک مبنا، مبنای پذیرش است. اگر مدل توکن transfer fee/rebase یا رفتار ویژه دارد، مسیر محاسبات و رسید مختص آن لازم است؛ نباید با فرض عادی ERC-20 مخفی شود.

### 4.3 اجرای DEX و نهایی‌شدن

- در Polygon طرح type-2/EIP-1559 با محدودیت `maxFeePerGas` و priority fee همان شبکه تولید شد. مبلغ gas پیش‌بینی‌شده از gas limit و سقف قیمت gas به دست می‌آید؛ افزایش gas نمی‌تواند cap یا reserve را نقض کند. رفتار خاص Bor و forkهای شبکه در تحلیل gas و receipt لحاظ شد.
- در preflight، موجودی و allowance لازم برای حداکثر ورودی، native fee و ذخیره محافظت‌شده، nonce معتبر و نتیجه شبیه‌سازی همان طرح بررسی می‌شوند. Approval خودکار یا افزایش مجوز توکن انجام نمی‌شود.
- مقصد در payload امضا مطابق فرمت لازم کتابخانه (checksum EVM) است؛ فیلد RPC-only مانند `from` در payload امضایی نامعتبر نباید قرار گیرد. این تفاوت قبلاً موجب اصلاح مسیر unsigned شد.
- پیش از اولین ارسال، مشخصات معامله، attempt، wallet/nonce و hash قطعی مورد انتظار با رزرو ثبت می‌شوند. ارسال تنها با اختیار صریح و طرح پذیرفته‌شده، از transport کنترل‌شده و بدون retry مخفی انجام می‌شود.
- موفقیت فقط با رسید همان hash و شواهد نهایی‌شدن canonical شبکه، عضویت صحیح tx در بلوک و رویداد/تغییر مقدار قابل انتساب به معامله احراز می‌شود. `status=1` به‌تنهایی برای اثبات مقدار و settlement کافی نیست.
- هزینه واقعی native و تغییر واقعی توکن‌ها از رسید و شواهد معتبر ثبت می‌شود. رویداد سیستم Bor یا tip تکراری دوباره به هزینه اضافه نشود؛ revert نیز می‌تواند هزینه gas داشته باشد.
- در timeout، قطع transport یا hash ناسازگار بعد از intent، وضعیت UNKNOWN است، نه مجوز ارسال مجدد. بازیابی بر اساس همان hash و nonce انجام می‌شود. فقط revert قطعی بدون exposure اصلی می‌تواند با nonce به‌روز، فاصله retry، قیمت و سود معتبر و پوشش هزینه قبلی موجب یک retry شود. رسید نامعتبر یا نامعلوم retry نیست.
- بعد از نتیجه نهایی، موجودی‌های درگیر مجدداً خوانده می‌شوند. شکست خواندن موجودی به معنی باطل شدن نتیجه نهایی قبلی نیست؛ snapshot نامعتبر از تصمیم بعدی کنار گذاشته می‌شود.

این اقدامات در مرحله پایه DEX، QS01 و اصلاحات پیشین unsigned/receipt انجام شدند. این الگو برای Worker بعدی با قابلیت‌های واقعی شبکه، نه با تکرار مکانیکی جزئیات Bor، تکرار می‌شود.

## 5. KuCoin؛ سرویس مستقل قیمت و مدل سود

### 5.1 تولیدکننده مشترک قیمت

طراحی اولیه پیشنهادی مالک — متغیر مشترک قیمت به‌جای دریافت CEX داخل هر Worker — با producer مستقل و cache مشترک host-local عملی شد. فایل cache نقش snapshot قابل خواندن هم‌زمان را دارد.

```text
Public KuCoin price manager (refresh ~15s)
   |-- METIS-USDT metadata + depth -> quote(s) for configured volume(s)
   |-- ORBS-USDT metadata + depth  -> quote(s) for 10,000 ORBS
   |            publish each valid result independently
   v
Atomic local cache (symbol + amount + config revision + fee + slippage)
   |                                      |
NetSwap cycles                         QuickSwap cycles
   DEX quote -> cache read                 DEX quote -> cache read
   -> both directions                     -> both directions
   -> shared coordinator if eligible     -> shared coordinator if eligible
```

- در هر refresh، metadata و snapshot عمومی Level-100 برای هر بازار با زمان/حد مستقل خوانده می‌شوند. عمق یک بازار نباید مانع انتشار نتیجه بازار دیگر شود. اگر برای چند مسیر حجم متفاوت نیاز باشد، نتیجه متناسب همان حجم از عمق محاسبه شود.
- snapshot شامل timestamp اصلی exchange، زمان مشاهده و انتشار، مدت اعتبار wall/monotonic، شناسه boot و revision پیکربندی درخواست است. کلید فقط symbol نیست. نتایج قدیمی یا ناسازگار با مقدار/fee/slippage جدید قابل استفاده نیستند.
- cache با نوشتن اتمیک و دسترسی هویت سرویس مورد اعتماد منتشر می‌شود؛ بدون رمز، کلید API یا اطلاعات حساب. هر Worker فقط یک خواندن محلی محدود انجام می‌دهد؛ network fetch یا انتظار refresh در مسیر خواندن cache ندارد.
- نامعتبر بودن metadata، عمق ناکافی، snapshot منقضی، خطای transport، quote ناسازگار یا تغییر clock/boot موجب cache miss همان نتیجه است. موفقیت بازار دیگر حفظ می‌شود. خطای یک بازار، timestamp بازار دیگر را تازه نمی‌کند.
- درخواست‌ها از watcher مستقل قیمت با credential عمومی جدا از client خصوصی اجرا هستند. پنل برای خواندن قیمت نباید فراخوانی KuCoin/RPC جداگانه ایجاد کند.

### 5.2 محاسبه قیمت قابل معامله KuCoin

خرید از asks و فروش به bids تا تکمیل کل حجم ثابت؛ میانگین وزنی gross از مبلغ کل تقسیم بر حجم. best bid/ask به‌تنهایی کافی نیست. قواعد metadata برای سفارش واقعی (base size increment، quote increment، price tick، حداقل/حداکثر و سایر محدودیت‌های موجود) با کنترل عمق مشاهده‌شده متفاوت‌اند.

در توسعه ORBS دقیقاً این تفاوت پوشش داده شد: عمق تجمیع‌شده مثبت را با Decimal و دقت واقعی مصرف کن، نه اینکه به اجبار هر ردیف را روی شبکه افزایش سفارش جدید گرد یا رد کنی. ساختار، ترتیب، crossed book، freshness و حجم کامل همچنان بررسی شوند. قیمت limit و اندازه FOK واقعی به increment مجاز منطبق و عمق قابل اجرا در limit نهایی مجدداً بررسی شود؛ slip موجود به دلیل مشکل داده افزایش نیابد.

### 5.3 سود و قیمت نهایی؛ جلوگیری از کسر تکراری

تعاریف زیر حجم Q را به **واحد انسانی** می‌گیرند. D_buy و D_sell مبلغ کل USDC.e حاصل quote DEX شامل LP fee هستند؛ K_buy و K_sell مبلغ gross USDT محاسبه‌شده از عمق KuCoin، و F_buy/F_sell کارمزد USDT همان معامله با rounding صحیح. G برای QuickSwap برابر 0.004471 USDT است. استیبل‌کوین‌ها فقط برای مقایسه در یک واحد حسابداری 1:1 هستند.

```text
DEX final buy unit  = (D_buy  + G) / Q
DEX final sell unit = (D_sell - G) / Q

KuCoin observed buy unit  = K_buy  / Q  (before fee)
KuCoin observed sell unit = K_sell / Q  (before fee)

Sell QuickSwap, Buy KuCoin
  Cost    = K_buy + F_buy
  Proceeds= D_sell - G
  Profit  = Proceeds - Cost

Buy QuickSwap, Sell KuCoin
  Cost    = D_buy + G
  Proceeds= K_sell - F_sell
  Profit  = Proceeds - Cost
```

- نرخ F بر مبنای 0.001 × مبلغ USDT است و مقدار نهایی آن تابع گرد کردن بازار است. فرمول‌ها از برابری حسابداری استیبل‌کوین بهره می‌برند؛ مقادیر USDC.e در کیف پول Polygon و USDT در Spot KuCoin به هم تبدیل یا منتقل نمی‌شوند.
- قیمت DEX در کنسول QuickSwap باید نهایی باشد، یعنی G در هر جهت لحاظ شود حتی اگر KuCoin ناموجود باشد. واحد قیمت ORBS با 10 رقم اعشار، مبلغ کل و سود با 6 رقم نمایش داده شوند. گرد کردن نمایشی عدد، تصمیم مالی را تغییر ندهد.
- سود تخمینی چرخه با قیمت جاری و سود محافظه‌کارانه محدوده اجرا متفاوت‌اند. در Normal برای admission از DEX max input/min output و KuCoin limit/fee worst-case و همه هزینه‌های لازم استفاده می‌شود. مثبت بودن تخمین، حتی اگر از آستانه بالاتر باشد، بدون funds، اعتبار قیمت و شروط bounded کافی نیست.
- هزینه تلاش اولِ revert در تصمیم retry لحاظ شود؛ برای دو تلاش شکست‌خورده هزینه تخمینی شبکه QuickSwap برابر 0.008942 USDT است. actual POL از فرض G جداست؛ در Paper سقف native به‌صورت محافظه‌کارانه بدهکار می‌شود، نه اینکه مبلغ واقعی گس محسوب شود.
- در Normal مقادیر fill/fee واقعی و native spent ثبت می‌شوند. برآورد سود مبتنی بر هزینه ثابت با سود تحقق‌یافته دقیق USD یکی نیست و نباید در جمع realized-only ادغام شود.

## 6. هماهنگ‌کننده مشترک، موجودی و معامله

### 6.1 معماری و مالکیت قفل

```text
NetSwap logical Worker       QuickSwap logical Worker
independent cycle / mode     independent cycle / mode
       |                                   |
       +----- non-blocking admission ------+
                       |
               Shared Coordinator
    shared account UID / available balances / reservations
         host ownership fence + financial exclusion
               durable intent and settlement journal
                       |
        DEX selected by opportunity -> verify finality
                  -> exactly one opposing CEX FOK
```

تفکیک مهم: قفل مالکیت میزبان برای جلوگیری از حضور دو نویسنده مجاز روی state مشترک است؛ قفل پذیرش مالی متعلق به هماهنگ‌کننده و برای معامله/تسویه است. Workerها حق ندارند حین تمام عمر خود قفل حساب مشترک را نگه دارند. اگر فرصت هم‌زمان تشخیص داده شود، اسکن هر دو ادامه دارد اما مجوز اجرای مالی پس از بررسی مشترک داده می‌شود. فرصت ردشده به دلیل busy نباید بعداً بدون quote و admission جدید ارسال شود.

### 6.2 موجودی و رزرو

- شناسه منابع شامل venue، account، network و asset است. موجودی USDT کوکوین واحد مشترک است و دوبار به دو Worker تخصیص داده نمی‌شود؛ موجودی METIS، ORBS، m.USDC، m.USDT، USDC.e و native هر شبکه با هویت خود ثبت می‌شوند.
- حساب خصوصی KuCoin با UID مورد انتظار و مجوز Spot مقید است. موجودی‌های دوره‌ای برای نمایش/تشخیص مفیدند؛ برای admission و پیش از leg بعدی، available جاری به‌همراه تعهدات باز بررسی شود. مبلغ رزرو شامل هزینه‌های worst-case و امکان retry مجاز است.
- رزرو مشترک، intent، شناسه معامله DEX، nonce و clientOid/side/symbol/size/limit FOK قبل از ارسال durable شوند. SQLite و پیوند اتمیک journalها و قیدهای یکتا مانع ارسال هم‌زمان تکراری و رهاسازی اشتباه exposure هستند.
- نتیجه نهایی، رزرو و snapshot مربوط را تسویه/نامعتبر می‌کند و خواندن تازه انجام می‌گیرد. داده نامعتبر یا تاریخچه ناقص نباید باعث افزایش موجودی فرضی شود؛ ذخیره native محافظت شود.
- Dry-Run از ledger فرضی مشترک و اتمیک با موجودی‌های مشخص استفاده می‌کند؛ بدون signer واقعی، کلید خصوصی یا درخواست حساب خصوصی برای اجرای Paper. تخصیص ناکافی با reset خودکار پنهان نشود. Paper و Normal، history و profit جداگانه دارند.

### 6.3 ترتیب اجرای آربیتراژ

1. دریافت قیمت معتبر DEX، خواندن cache CEX، محاسبه دو جهت و بررسی سود/حدها/موجودی.
2. درخواست admission از coordinator. در صورت busy، قیمت نامعتبر یا عدم احراز شروط، همان فرصت رد شود.
3. رزرو و ثبت طرح ثابت هر دو leg، کنترل identity، allowance، fee cap، زمان، nonce و حجم.
4. اجرای DEX اول، چه خرید باشد چه فروش. تنها در صورت revert قطعی واجد شروط، حداکثر یک retry از همان سیاست؛ در صورت عدم وجود exposure و شکست نهایی، پایان با ثبت هزینه.
5. پس از تأیید success نهایی DEX و مقدار واقعی، همان FOK (Fill or Kill) طرف مقابل در KuCoin طبق intent ثبت‌شده، فقط یک بار ارسال شود. قیمت limit، اندازه، حساب و clientOid به بهانه تغییر قیمت یا expiry cache پس از leg اول تعویض نشوند؛ طرح مجاز قبلی و controls پیش از leg دوم همچنان لازم‌اند.
6. نتیجه سفارش و fill واقعی با هویت اصلی خوانده و ثبت شود؛ تسویه کامل دو leg یا شکست قطعی بدون exposure موجب آزادسازی مجاز می‌شود.
7. در ارسال نامعلوم، سفارش نامعلوم، fill ناقص/صفر پس از DEX success، یا DEX success بدون ارسال leg دوم در recovery پس از restart، وضعیت حل‌نشده نگه داشته شود. admission مالی جدید متوقف می‌ماند؛ مشاهده قیمت‌ها و تشخیص ادامه دارد. هیچ replay، FOK دوم، widening limit یا hedge خودکار پس از restart مجاز نیست. تطبیق دقیق و تصمیم مالک برای exposure باز لازم است.

این سیاست مانع اشتباه «timeout یعنی fail، دوباره بفرست» و معامله مکرر یا موجودی منفی است. همچنین معامله دو صرافی اتمیک روی یک زنجیره نیست؛ تضمین سود یا حذف کامل ریسک exposure ادعا نمی‌شود.

---

## 7. کنترل ربات و Workerها؛ الگوی قطعی CLI

منوی اصلی کنترل کلی ربات است و هر Worker تنظیمات و کنسول مستقل دارد. شماره و ساختار تأییدشده مالک در توسعه بعدی حفظ شوند. Worker جدید در فهرست Workers اضافه می‌شود؛ ابزار KuCoin مشترک به زیرمنوی اختصاصی DEX منتقل نمی‌شود.

```text
BOT-ARBITRAGE
1. Start
2. Stop
3. Restart
4. Status
5. Workers
6. KuCoin
7. Balances
8. Telegram Settings
9. Exit

WORKERS
1. NetSwap
2. QuickSwap
3. MMFinance
4. Ubeswap
0. Back

NETSWAP / QUICKSWAP / <NEW WORKER>
1. Select Mode (Normal or Dry-Run)
2. Start
3. Stop
4. Restart
5. Status
6. Configuration
7. Console
8. Arbitrage Log
9. Error Log
10. Profit
0. Back
```

| عملیات | رفتار |
| --- | --- |
| اصلی Start/Stop/Restart | عملیات گروهی مطابق Workerهای مجاز و سیاست موجود |
| Select Mode | تغییر مستقل mode در وضعیت توقف همان Worker؛ تنظیم ذخیره‌شده مجوز Normal نیست |
| Start اختصاصی | فعال‌کردن چرخه همان Worker؛ اگر host خاموش است با Worker درخواستی شروع می‌شود |
| Stop اختصاصی | درخواست cooperative stop؛ جلوگیری از admission جدید، پایان/تطبیق pending و دریافت acknowledgement. اگر آخرین Worker باشد host متوقف می‌شود |
| Restart اختصاصی | Stop تأییدشده سپس generation جدید فقط برای همان Worker؛ بدون restart غیرضروری سایر Workerها |
| Status | وضعیت مشاهده‌شده همان Worker، mode، generation/ack؛ active فیزیکی به معنی readiness معامله نیست |
| Configuration | پارامترهای Worker؛ تنظیمات مشترک و حساس با قرارداد فعلی تغییر در وضعیت مجاز |
| Console | جریان زنده چرخه‌ها و خطاها؛ خروج از stream به Worker فرمان توقف نمی‌دهد |
| Arbitrage Log | جریان رخدادهای معاملاتی همان Worker؛ جدا از تمام چرخه‌های قیمت |
| Error Log | جریان خطاهای همان Worker با مرحله و علت |
| Profit | تاریخچه سود فیلترشده بر Worker، مسیر و mode؛ بدون جمع‌کردن Paper و Normal |

در معماری فعلی `metis-bot.service` میزبان مشترک است؛ per-worker service فیزیکی جدا برای NetSwap و QuickSwap لازم نشده. intent مستقل محافظت‌شده و acknowledgement سرویس، عملیات را با generation و invocation متناظر می‌کند. نتیجه نامعلوم موفق اعلام نمی‌شود؛ force stop، replay یا تغییر mode پنهان ممنوع. سرویس read-only قدیمی Polygon نباید هم‌زمان نویسنده فعال همان Worker باشد. MMFinance و Ubeswap تا توسعه جداگانه execution صرفاً read-only‌اند؛ انتخاب Normal، سود و تاریخچه معامله برای آن‌ها ادعا نمی‌شود.

برای استفاده عملی در VPS پس از نصب نسخه بررسی‌شده، منوی `sudo metis-bot` مسیر اصلی است. مشاهده هم‌زمان کنسول‌ها از دو نشست SSH یا دستورهای صرفاً خواندنی:

```bash
# NetSwap
sudo -u metis-bot tail -q -n 0 -F \
  /var/lib/metis-bot/logs/METIS/arbitrage_bot.log \
  /var/lib/metis-bot/logs/METIS_USDC/arbitrage_bot.log
# QuickSwap (در ترمینال جدا)
sudo -u metis-bot tail -n 0 -F \
  /var/lib/metis-bot/logs/QUICKSWAP/arbitrage_bot.log
```

مسیر METIS_USDC فقط در صورت تنظیم آن مسیر وجود دارد. `-n 0 -F` فقط رکورد جدید را دنبال می‌کند و چرخش فایل را پوشش می‌دهد؛ `-q` از سرخط تکراری هنگام خواندن چند فایل جلوگیری می‌کند. Ctrl+C تنها کنسول را می‌بندد. این مثال‌ها دستور مشاهده‌اند، نه اجرای خودکار.

## 8. استاندارد لاگ‌نویسی و پنل

### 8.1 لاگ چرخه؛ الگوی مرجع الزام‌آور بعد از تأیید سند

قالب اصلی NetSwap با شناسه METIS-LOG-FORMAT-001 حفظ شود. الگوی مشابه QuickSwap از آخرین نمونه‌ای که مالک تأیید کرد استخراج شده است. هر پیام زمان، level، شناسه Worker، پیام و suffix بلوک/chain خود را دارد. ترتیب: آغاز، قیمت DEX هر مسیر، قیمت KuCoin، نتیجه SELL DEX / BUY CEX، نتیجه BUY DEX / SELL CEX، جمع‌بندی چرخه. نمونه دیگر Workerها نام بازار، دارایی و chain خود را جایگزین می‌کند؛ نام‌های تاریخی بدون درخواست مالک تغییر نمی‌کنند.

**نمونه NetSwap؛ متن نمونه با placeholder قیمت‌ها، بدون timestamp واقعی:**

```text
INFO: [METIS] Starting arbitrage check cycle (Block: N/A, ChainID: 1088)
INFO: [METIS] Netswap Metis_m.USDC prices: Sell=..., Buy=... (Block: N/A, ChainID: 1088)
INFO: [METIS] Netswap Metis_m.USDT prices: Sell=..., Buy=... (Block: N/A, ChainID: 1088)
INFO: [METIS] KuCoin Metis/USDT prices: Sell=..., Buy=... (Block: N/A, ChainID: 1088)
INFO: [METIS] Sell Netswap, Buy KuCoin for Metis_m.USDC: Total Cost USDT=..., m.USDC=..., Profit=... (Block: N/A, ChainID: 1088)
INFO: [METIS] Buy Netswap, Sell KuCoin for Metis_m.USDC: Total Cost m.USDC=..., USDT=..., Profit=... (Block: N/A, ChainID: 1088)
INFO: [METIS] Sell Netswap, Buy KuCoin for Metis_m.USDT: Total Cost USDT=..., m.USDT=..., Profit=... (Block: N/A, ChainID: 1088)
INFO: [METIS] Buy Netswap, Sell KuCoin for Metis_m.USDT: Total Cost m.USDT=..., USDT=..., Profit=... (Block: N/A, ChainID: 1088)
INFO: [METIS] No Arbitrage (Block: N/A, ChainID: 1088)
```

**نمونه QuickSwap؛ قالب دقیق مورد پذیرش، با اعداد نمونه نتیجه تأییدشده:**

```text
INFO: [QUICKSWAP] Starting arbitrage check cycle (Block: N/A, ChainID: 137)
INFO: [QUICKSWAP] Quickswap Orbs_USDC.e prices: Sell=0.0054277177, Buy=0.0054653584 (Block: N/A, ChainID: 137)
INFO: [QUICKSWAP] KuCoin Orbs/USDT prices: Sell=0.0054124940, Buy=0.0054351340 (Block: N/A, ChainID: 137)
INFO: [QUICKSWAP] Sell Quickswap , Buy KuCoin for Orbs_USDC.e: Total Cost USDT=54.405700, USDC.e=54.277177, Profit=-0.128523 (Block: N/A, ChainID: 137)
INFO: [QUICKSWAP] Buy Quickswap, Sell KuCoin for Orbs_USDC.e: Total Cost USDC.e=54.653584, USDT=54.070810, Profit=-0.582774 (Block: N/A, ChainID: 137)
INFO: [QUICKSWAP] No Arbitrage (Block: N/A, ChainID: 137)
```

این دو نمونه الگوی خروجی‌اند؛ اطلاعات قیمت و سود تأییدشده برای بازتولید قالب، بدون log خام سرور، timestamp خصوصی یا شناسه حساب آورده شده‌اند. timestamp واقعی از logger اضافه می‌شود. NetSwap قیمت 8 رقمی و QuickSwap قیمت 10 رقمی بعد از اعشار؛ totals/profit با 6 رقم پس از اعشار، بدون تغییر دقت محاسبات داخلی.

- چرخه NetSwap شامل مسیرهای هم‌زمان و هم‌خوان با همان mode/generation است. برای ترکیب لاگ، قیمت قدیمی مسیر دیگر استفاده نشود؛ در نبود یک مسیر، نتیجه incomplete مشخص شود. ترکیب نمایشی نباید اجرای مستقل مسیرها را کند کند.
- خطا یا quote غایب با علت و unavailable مشخص شود؛ قیمت DEX معتبر موجود حتی در نبود KuCoin نمایش داده شود. `No Arbitrage` فقط برای ارزیابی کامل که فرصت مجاز تشخیص نداده است؛ skip/error/incomplete با نتیجه خود نمایش داده شود. رخداد اجرای معامله، fill، retry و recovery جدا ثبت شوند.
- `errors.log` و `trades.log` و `arbitrage_bot.log` دسته‌های مستقل logger موجودند؛ گردش روزانه/نگهداری مطابق تنظیم موجود (7 backup برای logger مربوط). جزئیات stage، reason، cycle، market، chain، duration و block در رخداد ساخت‌یافته کافی باشد؛ متن خام exception یا URL حاوی credential در پنل/لاگ قابل انتشار قرار نگیرد. تغییر نمایش به یک خط طولانی با فیلدهای جدید جایگزین قالب اصلی نشود.

### 8.2 Live Prices

تولید و مصرف قیمت در پنل از trade admission جدا است. پنل قیمت خرید/فروش هر DEX و CEX برای حجم مشخص، زمان واقعی مشاهده، وضعیت اعتبار و service/worker mode را نشان دهد. برای نبود یا انقضای CEX، DEX صحیح نباید پنهان شود. آخرین observation در صورت stale با برچسب واضح و جدا از quote جاری نمایش داده شود؛ هرگز از آن برای معامله استفاده نشود. Refresh رابط (برای نمونه 3 ثانیه در پنل موجود) تنها داده محلی تله‌متری را بخواند. با اندازه‌گیری latency می‌توان ارسال داده نمایشی را هر 10 چرخه یک بار کرد، نه اینکه چرخه آربیتراژ را هر 10 چرخه اجرا کرد.

### 8.3 Live Logs و Connections

- کنسول برای هر چرخه باقی بماند؛ Live Logs از رخدادهای واقعی موتور با زمانی که واقعاً ثبت شده، severity، Worker، پیام و بلوک تغذیه شود. فیلتر، follow و history ساخت‌یافته حفظ شوند. هشدارها و خطاها بدون کاهش نمونه ثبت شوند. وضعیت «connected» به منبع log به معنی RPC یا CEX متصل نیست.
- در Connections برای هر Worker/شبکه، آخرین read موفق یا ناموفق DEX RPC، شناسه شبکه/بلوکی که واقعاً خوانده شده، latency و زمان مشاهده، و برای KuCoin وضعیت عمومی metadata/depth و قیمت بازار متناظر ثبت/نمایش داده شود. عدم مشاهده با Unknown و قدمت داده با stale مشخص شوند. موفقیت خواندن کتاب سفارش عمومی، مجوز API خصوصی حساب را ثابت نمی‌کند.
- RPC HTTP و KuCoin REST در طول کار همچنان request برای قیمت و بلاک جدید دارند. این‌ها به معنی reconnect کامل نیستند؛ client/session قابل استفاده مجدد حفظ شود و بازیابی transport فقط در صورت ضرورت طبق سیاست موجود. refresh صفحه وضعیت نباید خودش باعث probe/reconnect تکراری یا تازه‌کردن مصنوعی timestamp شود؛ تست دستی عمومی از مسیر مجاز و مشخص انجام شود.
- shared projection و sampler وضعیت نباید منتظر قفل mutation، قفل مالی یا I/O خارجی بمانند. در خواندن snapshot، سازگاری و هویت داده بررسی شود؛ وضعیت فیزیکی میزبان جدا از وضعیت هر worker باشد. اگر داده آماده نیست، UI علت را بیان کند نه اینکه active جعلی بسازد.
- صفحات فرصت‌ها، موجودی، history، notification، system monitor و CLI بر داده واقعی موتور و فیلتر Worker/route/mode مشترک تکیه کنند. در نسخه مرجع، view مالی تجمیعی وب هنوز بر mode NetSwap است؛ CLI فیلتر mode مستقل دارد. قبل از ادعای پذیرش mixed-mode در وب باید مورد فوق بررسی/توسعه داده شود؛ ترکیب Paper و Normal در یک سود کل ممنوع است.

## 9. مسیر توسعه انجام‌شده؛ QS00 تا QS07

| مرحله | کار انجام‌شده و محدوده خروج |
| --- | --- |
| پیش‌نیاز فنی DEX | ارزیابی DEX DEVELOPMENT STANDARD، محاسبه V2، بررسی آدرس/ABI/روابط، نقل‌قول read-only Router، طرح unsigned، بررسی gas/receipt و اصلاح fixtures مستقل (f5ff826، 613f337، a900b91). |
| QS00 | تعیین مبنای main و Framework 2.0.0، ثبت QS-REQ-02/QS-PLAN-02، موجودی پروژه/مسیرهای DEX و Web/CLI، اجرای baseline ایزوله. هیچ معامله‌ای انجام نشد. |
| QS01 | تکمیل Settings، برنامه سواپ ثابت، preflight و balance/allowance/gas/nonce، signer و sender قابل تزریق، journal Polygon و retry/receipt/reconciliation. بدون ورود به CEX و بدون signer واقعی. |
| QS02 | metadata و depth عمومی دو بازار، producer مستقل 15 ثانیه، انتشار اتمیک cache برای symbol/volume/revision، age/expiry و خواندن بدون wait، آزمون بازار کند و خطا. QS01 و QS02 با درخواست مالک در یک نشست، workstreamهای مستقل و یک writer و آزمون‌های موازی اجرا شدند. |
| QS03 | SharedCoordinator، قفل مشترک، موجودی/رزرو و ledger durable، intent/finalization دو leg، حساب مشترک و کنترل عدم تکرار و restart. |
| QS04 | اتصال coordinator و cache به Workerهای واقعی NetSwap و QuickSwap؛ adapterهای DEX/KuCoin، proof و Paper، استفاده از کنترل‌های NetSwap. QS03/QS04 در یک مرحله به هم متصل و آزمون شدند. |
| QS05 | اتصال به سرویس نصب‌شده، CLI و پنل، config schema، approval برنامه، حفاظت state، history/CSV/log/notification، safe stop و backup. ابتدا lifecycle گروهی بود؛ پس از تصمیم مالک در PR #32 به کنترل مستقل هر Worker اصلاح شد. |
| QS06 | بررسی تخصصی مشورتی سه حوزه اجرا، عملیات و منبع عمومی؛ تقویت کنترل identity، recovery، journal و gateها. مالک پس از آن مقادیر POL cap/reserve/profit، داده‌های قرارداد/fee و مدل محاسبات USDT را مشخص کرد و مطالبه گواهی بیرونی غیرضروری حذف شد. |
| QS07 | آمادگی release Dry-Run، سازگاری update/rollback، ثبت محدودیت Normal، build و gateهای offline؛ سپس رفع خطای جدی تست روی VPS نصب‌شده و فعال‌سازی موفق نسخه بررسی‌شده. |
| پس از QS07 | اصلاحات برآمده از آزمایش واقعی مالک: احراز هویت پنل، preflight start، قیمت/لاگ/اتصال، منو و lifecycle مستقل، قالب لاگ NetSwap، محاسبه نهایی DEX، depth ORBS و شکل نهایی لاگ QuickSwap. |

مراحل با نقش Agent 0 تحت Framework 2.0.0 و دامنه مشخص انجام شدند. توقف ناشی از محیط اجرایی و خطای environment_offline بدون انتشار نتیجه آزمون‌نشده مدیریت شد؛ پس از بازیابی، branch و parent از روی Git تطبیق داده شدند. بررسی‌های تخصصی QS06 مشورتی بوده‌اند، نه جایگزین شواهد واقعی VPS یا پذیرش مالک. هیچ تراکنش واقعی و هیچ استفاده از credential واقعی در تست‌های این مرحله ادعا نمی‌شود.

## 10. ثبت خطاها و درس‌های الزامی برای توسعه بعدی

| شناسه | مشکل مشاهده‌شده یا کشف‌شده | اصلاح و قاعده جلوگیری از تکرار |
| --- | --- | --- |
| F-01 | quote صحیح اما طرح unsigned از serializer واقعی عبور نمی‌کرد؛ مسائلی در gas و انتساب receipt در Polygon | آزمون serialization با ABI و کتابخانه واقعی، checksum مقصد، جداسازی فیلد RPC، فورک/گس و canonical receipt در fixture مستقل؛ صرف مقایسه دو تابع محلی کافی نیست. |
| F-02 | احتمال دوبار حساب‌کردن LP fee یا تعمیم METIS به POL؛ پیشنهاد گواهی/نرخ تبدیل زائد | مدل LP روی input و قیمت حجم دار؛ هزینه G ثابت طبق مالک، native cap مستقل، 1:1 محاسباتی بدون FX lookup، fee کوکوین USDT و نه کسر توکن پایه؛ عدم افزودن گیت خارجی خلاف تصمیم مالک. |
| F-03 | مصرف قیمت KuCoin وابسته به چرخه Worker یا انتظار برای بازار کند | producer مستقل، cache exact request، انتشار مستقل هر بازار، رد قیمت غایب/کهنه بدون wait. |
| F-04 | قفل یا lifecycle مشترک به شکل مالکیت یک Worker/اجرای گروهی باعث عدم استقلال کنترل می‌شد | coordinator-only lock و کنترل Worker مستقل با generation/ack، shared host نه shared lifecycle اجباری. آزمون start/stop/restart و mode هم‌زمان با peer فعال. |
| F-05 | VPS gate نسخه `8fff8fa...` پس از 515 تست با 15 failure و 12 error؛ دسترسی تست‌ها به `/etc/bot-dashboard-workers/general.json` و rpc-slot نصب‌شده | مشکل isolation بود نه مجوز معمول runtime. تزریق fixture، tripwire منع مسیر نصب در هر دو runner، حفظ fail-closed و permission. **chmod، خاموش‌کردن gate یا skip تست راه‌حل نیست.** نسخه اصلاحی `1352dc8...` در VPS تمام gateها را pass کرد. |
| F-06 | Verify مستقل پنج‌دقیقه‌ای بدون موافقت مالک موجب خطای Verification expired شد | PR #28: حذف timer جداگانه Verify برای نشست احراز هویت‌شده مالک؛ MFA و سیاست موجود session حفظ شد. احراز هویت یا محدودیت جدید بدون مجوز اضافه نشود. |
| F-07 | Start در حالت waiting/unverified می‌ماند، سرویس اصلاً اجرا نشده بود؛ Paper allocation موجود ولی root و service preflight FileNotFound و plan approval=NO | تفکیک کلیک از درخواست واقعی، status systemd/ack/audit و preflight هر دو identity؛ کامل‌کردن profile/پیکربندی و approval محلی لازم، بدون retry مکرر یا بازکردن دسترسی فایل‌ها. PR #30 شواهد را ثبت کرد. |
| F-08 | Live Prices خالی، QuickSwap unknown، RPC/KuCoin stale/unknown، لاگ عمومی DEX quote observed بدون جزئیات | PR #31: projection و telemetry مشترک واقعی، sampler مستقل از mutation و snapshot معتبر، نگه‌داری observation و علت stage؛ قیمت و سلامت از موتور، نه probe مجدد صفحه. پذیرش نهایی VPS همه صفحه‌ها جداست. |
| F-09 | CLI تخت و Logs فقط 50 خط؛ تغییر مستقل mode و Stop ممکن نبود | PR #32: منوی اصلی و زیرمنوها طبق مالک، کنسول `tail -n 0 -F` و log/profit مختص Worker، کنترل منطقی و mode مستقل با میزبان مشترک. |
| F-10 | NetSwap خروجی طولانی تک‌خطی و header تکراری؛ QuickSwap بدون KuCoin قیمت نهایی DEX را نشان نمی‌داد | PR #33: بازگرداندن METIS-LOG-FORMAT-001 و ترکیب routeهای هم‌چرخه، suppress header، محاسبه DEX final با G مستقل از CEX و تشخیص مرحله/علت خطای producer. |
| F-11 | ORBS metadata درست بود (base step=1، quote step=0.00001، price step=0.000001)، عمق تازه با age=0.143s و 100 ask/28 bid خوانده و تأیید شد؛ buy با `depth violates symbol price or size increments` شکست خورد | PR #34: حذف کنترل شبکه increments سفارش جدید بر هر ردیف عمق تجمیع‌شده، حفظ دقت مشاهده و کنترل واقعی limit/size و liquidity در FOK. ردیف دقیق مشکل‌دار معلوم نبود؛ تست synthetic برای size کسری/price خارج tick، نه جعل پاسخ واقعی بازار. |
| F-12 | QuickSwap در یک چرخه `dex_quote (transport_failed)` داشت، سپس قیمت و سود درست بازگشت؛ فرمت تک‌خطی QuickSwap همچنان خلاف درخواست بود | PR #35: قالب دقیق چندخطی مورد پذیرش، شروع، قیمت DEX نهایی/KuCoin، دو جهت و نتیجه؛ خطای گذرا جدا و incomplete هرگز No Arbitrage نشود. هیچ تغییر پنهان retry/RPC/slippage برای نمایش لاگ انجام نشد. |

خطای F-12 نشان نمی‌دهد تمام خطاهای transport برای همیشه برطرف شده‌اند. دلیل دقیق آن خطای گذرا از خروجی موجود معلوم نیست. معیار در Worker جدید: علت و مرحله مشخص، شکست ایمن همان چرخه و بازیابی طبق سیاست موجود، نه پنهان کردن خطا.

## 11. آزمون‌ها، دروازه انتشار و شواهد پذیرش

### 11.1 تاریخچه آزمون‌های ثبت‌شده

| مرحله | Core | Web | نتیجه و مبنا |
| --- | ---: | ---: | --- |
| QS00 | 439 | 42 | baseline؛ 481 |
| QS01 + QS02 | 476 | 42 | 518 |
| QS03 + QS04 | 492 | 42 | 534 |
| QS05 | 500 | 44 | 544 |
| QS06، قبل از تکمیل تصمیم مالک | 511 | 44 | 555 |
| QS06، پس از سیاست مالک / QS07 اولیه | 515 | 44 | 559؛ gate VPS اولیه بعداً خطا داد |
| QS07، اصلاح isolation | 517 | 44 | 561؛ همه دسته‌های gate روی VPS در نسخه 1352dc8 pass شدند |
| PR #33 | 537 | 48 | اصلاح لاگ NetSwap/تشخیص ORBS |
| PR #34 | 541 | 48 | اصلاح عمق تجمیع‌شده |
| PR #35، آزمون ثبت‌شده پیش از ادغام | 543 | 48 | 591؛ بررسی وابستگی‌ها و build frontend نیز موفق گزارش شد |

آمار مرحله‌ها تکراری‌اند و نباید با هم جمع شوند. آزمون‌های مرحله‌ای و مشورتی ممکن است subset همان suite باشند. نتایج آفلاین شواهد کد و regression هستند، نه معامله واقعی.

**بازآزمایی هنگام تهیه همین گزارش روی checkout دقیق main مرجع (2242523):** runner رسمی Core در 17.743 ثانیه، 543/543 PASS؛ runner رسمی Web در 10.852 ثانیه، 48/48 PASS. هر دو exit code برابر صفر: **591 آزمون ایزوله موفق**. هیچ تغییر tracked در checkout مرجع ایجاد نشد. این بار dependency و frontend را دوباره build نکردیم؛ نتیجه آن‌ها مربوط به gate ثبت‌شده پیش از ادغام است. این بازآزمایی صرفاً محلی و آفلاین بود.

### 11.2 مجموعه آزمون لازم برای Worker بعدی

| سطح | سناریوهای حداقل لازم |
| --- | --- |
| DEX قیمت | هر دو جهت exact حجم، اعشار متفاوت، token order معکوس، LP fee یک بار، integer rounding، quote Router در بلوک یکسان، نقدینگی ناکافی و snapshot stale/reorg |
| DEX اجرا | unsigned serialization، chain/recipient/deadline/slippage درست، gas cap/reserve، balance/allowance/nonce، revert و retry مجاز، timeout/unknown، receipt جعلی/متناقض و مقدار واقعی |
| CEX قیمت | بازار صحیح و metadata، عمق کامل و ناکافی در هر جهت، ردیف تجمیع‌شده off-grid بدون رد نادرست، tick و size نهایی سفارش، fee rounding، timestamp و cache hit/miss |
| استقلال | بازار کند/خراب و ادامه بازار دیگر، Worker غیرفعال یا فعال هم‌زمان، نبود انتظار cache، عدم وابستگی مستقیم treeهای DEX، mode و config revision متفاوت |
| هماهنگی معامله | دو فرصت هم‌زمان، کمبود منابع مشترک، رزرو worst-case، atomic journal، ثبت دقیق nonce/hash/clientOid، DEX اول، تنها یک FOK، restart هر مرحله، partial/zero fill و hold |
| Paper و Normal | ledger مشترک Paper بدون private calls، separation mode، سود تخمینی در مقابل actual، عدم trade در تست، denial مسیر Normal بدون شروط و اختیار |
| CLI و Web | 3 منوی تعیین‌شده، هر کنترل مستقل و مشاهده ack، Ctrl+C console، قالب دقیق لاگ شامل حالت غایب/خطا، live prices و Connections، scope/mode فیلتر، no regression سایر Workerها |
| Release | fixture از نصب واقعی ایزوله، مسیر host ممنوع، Core+Web، dependency و frontend، backup/restore/rollback سازگار، failure gate بدون switch، امنیت و status مشاهده‌شده |

دستورهای آزمون از root مخزن، در محیط‌های مجازی وابستگی‌های موجود:

```bash
.venv/bin/python -EsB tools/run_offline_tests.py
.web-venv/bin/python -EsB web/tests/run_offline.py
.venv/bin/python -m pip check
.web-venv/bin/python -m pip check
(cd web/frontend && npm ci && npm run build)
git diff --check
```

runner رسمی Core با seccomp ایجاد socket/socketpair و runner Web اتصال شبکه و bind/listen را منع می‌کند (socketpair محلی لازم asyncio در Web مجاز است). هر دو باید خواندن فایل‌های محیط نصب را کنترل کنند. همین runnerها، نه صرفاً unittest عادی، برای gate لازم‌اند. نصب dependency/build در محیط مجاز توسعه، نه محیط اجرای real account؛ آزمون TLS/HTTPS و پابلیک قیمت VPS در مرحله عملیاتی خواندنی جداگانه.

### 11.3 پذیرش واقعی مالک، 29 دسامبر 2026

چکیده عددی خروجی‌های پذیرفته‌شده، به‌عنوان نمونه قابل بازتولید محاسبات و فرمت (نه raw journal):

| Worker / مسیر | Sell DEX | Buy DEX | Sell KuCoin | Buy KuCoin |
| --- | ---: | ---: | ---: | ---: |
| NetSwap METIS/m.USDC | 1.71634084 | 1.73201132 | 1.73020744 | 1.76000000 |
| NetSwap METIS/m.USDT | 1.71289376 | 1.72664122 | 1.73020744 | 1.76000000 |
| QuickSwap ORBS/USDC.e | 0.0054277177 | 0.0054653584 | 0.0054124940 | 0.0054351340 |

| مسیر | جهت | هزینه کل | دریافتی کل | Profit |
| --- | --- | --- | --- | ---: |
| NetSwap m.USDC | Sell DEX / Buy CEX | 88.090000 USDT | 85.817042 m.USDC | -2.272958 |
| NetSwap m.USDC | Buy DEX / Sell CEX | 86.600566 m.USDC | 86.420372 USDT | -0.180194 |
| NetSwap m.USDT | Sell DEX / Buy CEX | 88.090000 USDT | 85.644688 m.USDT | -2.445312 |
| NetSwap m.USDT | Buy DEX / Sell CEX | 86.332061 m.USDT | 86.420372 USDT | +0.088311 |
| QuickSwap | Sell DEX / Buy CEX | 54.405700 USDT | 54.277177 USDC.e | -0.128523 |
| QuickSwap | Buy DEX / Sell CEX | 54.653584 USDC.e | 54.070810 USDT | -0.582774 |

هر دو Worker در نمونه به `No Arbitrage` رسیدند. دو سود QuickSwap منفی و کمتر از 0.2 USDT هستند. مقدار مثبت 0.088311 در مسیر NetSwap به‌خودی‌خود فرصت واجد شرایط نیست (آستانه 0.15 USDT در خروجی‌های پیشین مشاهده شده بود؛ مقدار فعلی را از روی این نمونه حدس نمی‌زنیم). در مقایسه totals به دلیل گرد کردن نمایش، اختلاف یک واحد در رقم ششم می‌تواند وجود داشته باشد؛ مقدار داخلی قبل از rounding ملاک است.

نتیجه تأیید مالک: هر دو Worker داده هر دو صرافی را پردازش کرده، دو جهت را ارزیابی کرده و به شکل مورد انتظار در کنسول نشان داده‌اند. این آخرین نتیجه در تاریخچه گفتگو مبنای گزارش است. آزمون واقعی موفقیت trade/FOK یا P&L realized از این نمونه‌ها استنتاج نمی‌شود.

## 12. استقرار و تحویل نسخه Worker جدید

قبل از توسعه، Agent 0 باید `AGENTS.md`، `DEPLOYMENT_STATUS.md`، `deploy/OWNER-UPDATE.md` و سند جاری را بخواند. SHA جدید main از Git دریافت شود و development از همان مبنا در topic کوتاه‌عمر، با تغییرات محدود و regression کامل انجام شود. مجوزهای ادغام/انتشار طبق Framework و مالک اعمال شوند. آزمون و آماده‌سازی نسخه نباید به استقرار خودکار منجر شود.

### 12.1 Runbook انتقال بعد از انتشار مجاز کد

1. Agent 0 پس از ادغام مجاز، SHA کامل main و tree دقیق آزمون‌شده را تأیید کند و به مالک **یک بلوک آماده اجرای VPS با SHA واقعی** بدهد؛ مالک نباید SHA/branch را حدس بزند. نمونه قالب زیر عمداً جای‌نگهدار SHA دارد و فرمان اجرایی نسخه جدید نیست:

```bash
(
  set -e
  cd /root/Bot-Arbitrage-web-trial
  git fetch origin main:refs/remotes/origin/main
  git checkout --detach REVIEWED_FULL_SHA
  sudo bash deploy/update-main.sh REVIEWED_FULL_SHA
)
```

2. از checkout موجود استفاده شود. clone مکرر برای هر نسخه، pull به /opt و دستکاری نسخه فعال ممنوع. gate نسخه candidate را جداگانه می‌آزماید و وضعیت واقعی میزبان را کنترل می‌کند.
3. قبل از پاسخ `ACTIVATE`، در پنل Workers هر Worker درحال اجرا را با Safe Stop متوقف و در صورت وجود گزینه Disable on boot، intent اجرای خودکارش را غیرفعال کنید؛ یا از CLI جاری به شکل cooperative توقف گروهی انجام شود و boot intent نیز مشاهده/غیرفعال گردد. صبر کنید تا وضعیت inactive و نبود عملیات حل‌نشده تأیید شود. صرفاً بستن کنسول یا مرورگر کافی نیست. اگر pending/unknown/exposure مانع stop است، force یا ادامه activation انجام نشود.
4. فقط پس از PASS واقعی core، web، dependencies و frontend و کنترل وضعیت، مالک `ACTIVATE` را وارد می‌کند. backup معتبر، جابه‌جایی اتمیک pointer و حفظ نسخه قبلی اجرا می‌شوند. شکست gate باید قبل از switch نسخه قبلی را حفظ کند. در صورت نتیجه نامعلوم، وضعیت واقعی بررسی شود، نه retry کور.
5. پس از switch، health محلی/HTTPS، unauthenticated API rejection، ورود مالک با MFA موجود، نمایش پنل، read-only workerها، Dry-Run هر دو مسیر و stop/restart مستقل بررسی شوند. transient curl بعد از switch به‌تنهایی معیار failure یا success نیست؛ نتیجه مشاهده نهایی لازم است.
6. status خواندنی به مالک داده شود و Agent 0 خروجی آن را تفسیر کند:

```bash
cd /root/Bot-Arbitrage-web-trial && sudo bash deploy/status.sh
```

7. نسخه فعال/قبلی، سلامت و پذیرش واقعی در `DEPLOYMENT_STATUS.md` ثبت شوند، نه کلیدها، journal خام یا حدس SHA. نسخه فعلی و نسخه قبلی سالم و backup حفظ شوند. بررسی cleanup فقط بعد از پذیرش و inventory و طبق مجوز مستقل؛ مسیرهای private state، TLS، Xray، credential و backup حذف نشوند. Rollback به قبل از independent control نیازمند host متوقف و disarmed است، چون نسخه قدیمی intent مستقل را نمی‌فهمد.

### 12.2 گیت Normal — مرحله‌ای جدا

طبق تصمیم مالک، تنظیم دسترسی‌ها، credential و آماده‌سازی امن Normal روی VPS در آخرین مرحله است. حساب واقعی مشترک و walletهای هر شبکه، مجوز استفاده، balances/allowances، identity، journal/recovery، preflight و plan approved باید با مسیر محلی موجود و بدون افشای secrets بررسی شوند. سپس فقط با دستور صریح مالک آماده/فعال شود؛ رفع gate Trial یا تغییر فایل امنیتی برای عبور از آزمون ممنوع. Web Start/Restart در طراحی موجود برای Dry-Run است. مالک باید تفاوت mode ذخیره‌شده و اختیار فعالیت واقعی را بداند.

در توسعه QuickSwap، این گیت در گزارش حاضر **تمام‌شده محسوب نمی‌شود**. آزمون‌های اجرای واقعی روی VPS و مجوزهای Normal در آینده باید شواهد مستقل داشته باشند؛ مطالبه اثبات بیرونی نرخ/آدرس تأییدشده مالک دوباره وارد کار نشود.

---

## 13. نقشه مسیر کد و اسناد برای Agent 0 آینده

| مسئولیت | محل اصلی در نسخه مرجع |
| --- | --- |
| تنظیم DEX، قرارداد/ABI، quote و اجرای QuickSwap | `dex/quickswap/{config.py,client.py,execution.py,receipt.py,adapter.py,proof.py,paper.py,abi/}` |
| الگوی NetSwap و الگوریتم موجود | `dex/netswap/`، `arbitrage.py`، `trade_execution.py`، `execution_journal.py`، `settlement.py` |
| استقلال Worker و read-only peer | `dex/mmfinance/`، `dex/ubeswap/`، `peer_worker.py`، `workers.py` |
| محاسبه بازار CEX، cache، سفارش اجرا | `kucoin/{config.py,client.py,transport.py,price_manager.py,cached_execution.py,orders.py,execution.py,execution_transport.py}` |
| هماهنگ‌کننده، journal، حساب/worker | `shared_execution.py`، `shared_journal.py`، `shared_runtime.py`، `shared_workers.py`، `balance_manager.py` |
| runtime، برنامه و policy | `shared_service.py`، `shared_control.py`، `shared_qualification.py`، `metis_service.py`، `configuration_schema.py`، `connection_config.py` |
| CLI، lifecycle و worker control | `owner_cli.py`، `operator_menu.py`، `operator_console.py`، `independent_worker_control.py`، `independent_worker_operator.py`، `worker_broker.py`، `shared_operator.py` |
| لاگ و مشاهده، قیمت، finance | `logging_utils.py`، `shared_projection.py`، `telemetry_{schema,writer,reader}.py`، `finance_{schema,publish,reader,history}.py`، `operations_reader.py`، `owner_pricing.py` |
| پنل و API | `web/backend/`، `web/frontend/`، `web/contracts/` |
| gate، آزمون و ابزار read-only | `tests/`، `web/tests/`، `tools/run_offline_tests.py`، `tools/offline_paths.py`، `tools/check_quickswap.py`، `tools/check_kucoin.py` |
| استقرار | `deploy/update-main.sh`، `deploy/status.sh`، `deploy/OWNER-UPDATE.md`، `deploy/OPERATOR-CLI.md`، `DEPLOYMENT_STATUS.md`، `AGENTS.md` |

این نقشه راهنمای جست‌وجو است، نه الزام به بازنویسی همه فایل‌ها؛ ابتدا قرارداد و کد فعلی خوانده شود. با ایجاد Worker جدید، از adapterها و قراردادهای مشترک استفاده شود، نه import مستقیم کد اختصاصی QuickSwap/NetSwap در DEX دیگر. در صورت اضافه‌شدن market یا network دیگر فقط افزونه ضروری و schema سازگار طراحی شود.

## 14. چک‌لیست تکرارپذیر و تحویل Worker بعدی

### 14.1 شناسنامه‌ای که Agent 0 تکمیل می‌کند

اطلاعات موجود پروژه ابتدا استخراج شود. فقط فیلد اختصاصی نامعلوم که واقعاً در تصمیم یا اجرا اثر دارد از مالک سؤال شود. این جدول از مالک انتظار ندارد جزئیات فنی قابل استخراج توسط Agent را دوباره بنویسد.

| فیلد | منبع/مقدار مورد نیاز |
| --- | --- |
| شناسه Worker، chain ID، شبکه و نام DEX | از پیکربندی موجود یا تعریف مشخص |
| نوع استخر V2/V3/دیگر، Router/Quoter/ABI و LP/Pool | از کد، منبع پروتکل و اطلاعات تأییدشده مالک |
| توکن پایه و مظنه، قرارداد، decimals، رفتار خاص توکن | مقدار واقعی و expectation مشخص |
| مسیر DEX و بازار KuCoin، حجم ثابت پایه | حفظ pair/size جاری در صورت وجود |
| LP fee و دارایی ورودی، native token و مدل gas/receipt | مختص پروتکل/شبکه |
| هزینه مدل سود، fee cap، reserve، threshold | سیاست موجود در صورت تأیید؛ اگر اختصاصی جدید است تعیین مالک. هیچ فرض پنهانی |
| interval/retry/validity/liquidity/balance/slippage/deadline | استفاده از الگوی NetSwap مگر اختلاف ضروری شبکه/تنظیم صریح مالک |
| منبع قیمت KuCoin و fee | حساب و producer مشترک طبق W-03/W-04/W-07 |
| دقت نمایش و نام ثابت route در logger | مشابه قالب تأییدشده |
| scope تغییر، baseline SHA، branch، آزمون و وضعیت واقعی میزبان | ثبت Agent 0، بدون سؤال غیرضروری از مالک |

### 14.2 مراحل استاندارد توسعه (آینده)

| Gate | خروجی لازم برای عبور |
| --- | --- |
| WD00 — baseline | main دقیق، چارچوب، دامنه کار، شناسنامه و تصمیم‌های مالک، گزارش آزمون‌های فعلی؛ هیچ تغییر دیگر |
| WD01 — DEX | quote معتبر هر دو جهت + unsigned plan + tests، execution adapter و receipt/retry آفلاین |
| WD02 — CEX | بازار/حجم جدید در producer مشترک، depth/fee/limit/cache tests، بدون تماس اضافی Worker |
| WD03 — coordinator | identity/resources، مالکیت قفل، reservation، durable intent، failure/recovery matrix |
| WD04 — اتصال Worker | Dry-Run و مسیر Normal offline، دو جهت، استقلال با peer فعال و shared inventory، عدم regression |
| WD05 — اپراتور | CLI دقیق، lifecycle/mode مستقل، Console/Logs/Profit، UI قیمت/connection/history/config صحیح |
| WD06 — بازبینی | نقشه ایرادات و fixtureهای منفی، تمام suiteها، بررسی isolation VPS، بازبینی تغییرات خارج scope و بسته‌شدن تصمیم‌های واقعی مالک |
| WD07 — release Dry-Run | نسخه دقیق تأییدشده، gate واقعی VPS، پذیرش آزمایش خواندنی/شبیه‌سازی و گزارش شواهد؛ بدون Normal |
| WD08 — Normal در صورت مجوز جدا | آماده‌سازی owner-local، access/balance/recovery/plan و تصمیم صریح مالک برای اجرای واقعی |

WD01/WD02 را می‌توان هم‌زمان انجام داد اگر write set و interface مشخص باشد. WD03/WD04 را می‌توان در یک تحویل با تعریف contract قبل از binding بررسی کرد. Agent 0 طبق چارچوب و دستور مالک تیمی/انفرادی کار کند؛ تغییرات هم‌زمان روی یک فایل مشترک کنترل شوند. Gate شکست‌خورده ثبت و رفع گردد، نه تغییر scope برای pass ظاهری.

### 14.3 معیار پذیرش نهایی هر Worker

- [ ] قیمت DEX خرید و فروش مبلغ ثابت؛ LP fee و هزینه شبکه دقیقاً یک بار و درست.
- [ ] قیمت KuCoin مستقل، full depth برای حجم، fee و limit صحیح؛ cache غایب/کهنه موجب skip بدون انتظار.
- [ ] مقایسه دو جهت، threshold، bounded exposure، موجودی/رزرو مشترک و عدم race.
- [ ] وضعیت قطعی/نامعلوم/retry/receipt/recovery بدون تکرار DEX یا CEX؛ order DEX-first سپس FOK.
- [ ] read-only، Paper و Normal جدا؛ credential و معاملات واقعی در آزمون آفلاین استفاده نشود.
- [ ] Worker مستقل است و Stop/Restart/Mode آن بدون تأثیر بی‌دلیل بر peer؛ عملیات گروهی از منوی اصلی.
- [ ] تمام گزینه‌های CLI و console زنده، لاگ چندخطی طبق قرارداد، error stage/reason واقعی، profit مستقل.
- [ ] Live Prices و Connections و Logs با داده واقعی همان Worker؛ بدون probe غیرضروری یا نمایش stale به‌عنوان current.
- [ ] لاگ و رفتار NetSwap و سایر Workerهای موجود بدون تغییر غیرمجاز؛ regressionهای F-01 تا F-12 پوشش داده شده‌اند.
- [ ] تمام runnerها و dependency/frontend و VPS test gate موفق؛ deployment با SHA دقیق و پذیرش مالک ثبت شده است.
- [ ] stop/reboot/rollback و حفظ state/credentials/backup بررسی شده‌اند؛ permission و Normal فقط در مرحله صریح مالک.

این checklist برای توسعه جدید است و به معنای علامت‌زدن موارد بدون شاهد نیست. خروجی هر مرحله باید نوع شواهد، مورد باز، علت و تصمیم مالک را روشن کند.

### 14.4 متن کوتاه ارجاع برای درخواست‌های آینده

مالک می‌تواند تنها چنین درخواست بدهد:

> Agent 0، Worker [نام Worker] را مطابق WORKER_DEVELOPMENT_STANDARD و Framework 2.0.0 توسعه بده. آخرین main را بررسی کن، سیاست‌های عمومی تأییدشده را بدون تغییر اعمال کن و فقط پارامترهای اختصاصی نامعلوم را بپرس. مرحله‌های WD را با آزمون و شواهد گزارش کن؛ اجرای Normal یا تغییر خارج از شرح کار بدون دستور من انجام نشود.

Agent 0 باید از این ارجاع بتواند ساختار CLI، لاگ، producer KuCoin، هماهنگی، هزینه‌ها، روش آزمون و release را بازیابی کند و دوباره از مالک جزئیات مشترک را طلب نکند.

---

## 15. منابع مستند و مسیر ثبت

مبنای استخراج این سند نسخه `2242523e47ffa66ead570e8144f6e1d287a02904` است. برای تثبیت تاریخچه، به‌جای اشاره نامشخص به «نسخه آخر»، از پیوندهای ثابت زیر استفاده شود:

- [درخت کد مرجع](https://github.com/elvito2808/Bot-Arbitrage/tree/2242523e47ffa66ead570e8144f6e1d287a02904)
- [QS00 تا QS07 و DEX DEVELOPMENT STANDARD](https://github.com/elvito2808/Bot-Arbitrage/tree/2242523e47ffa66ead570e8144f6e1d287a02904/project/evidence/quickswap) — فایل‌های `QS00_BASELINE.md`، `QS01_QS02_OFFLINE.md`، `QS03_QS04_OFFLINE.md`، `QS05_OFFLINE.md`، `QS06_REVIEW.md`، `QS06_OWNER_POLICY.md`، `QS07_RELEASE_READINESS.md` و `QS07_GATE_CORRECTION.md`.
- [OPERATOR-CLI.md](https://github.com/elvito2808/Bot-Arbitrage/blob/2242523e47ffa66ead570e8144f6e1d287a02904/deploy/OPERATOR-CLI.md) — منوی مستقل و فرمت نهایی.
- [DEPLOYMENT_STATUS.md](https://github.com/elvito2808/Bot-Arbitrage/blob/2242523e47ffa66ead570e8144f6e1d287a02904/DEPLOYMENT_STATUS.md) — مشاهدات مالک و اصلاحات پس از استقرار تا PR #35.
- [OWNER-UPDATE.md](https://github.com/elvito2808/Bot-Arbitrage/blob/2242523e47ffa66ead570e8144f6e1d287a02904/deploy/OWNER-UPDATE.md) و [AGENTS.md](https://github.com/elvito2808/Bot-Arbitrage/blob/2242523e47ffa66ead570e8144f6e1d287a02904/AGENTS.md) — اصول استقرار و گردش کار.
- [PR #25](https://github.com/elvito2808/Bot-Arbitrage/pull/25) ادغام QS07؛ [#26](https://github.com/elvito2808/Bot-Arbitrage/pull/26) isolation؛ [#27](https://github.com/elvito2808/Bot-Arbitrage/pull/27) مشاهده فعال‌سازی؛ [#28](https://github.com/elvito2808/Bot-Arbitrage/pull/28) نشست Verify؛ [#29](https://github.com/elvito2808/Bot-Arbitrage/pull/29) ثبت مشاهده نشست؛ [#30](https://github.com/elvito2808/Bot-Arbitrage/pull/30) preflight؛ [#31](https://github.com/elvito2808/Bot-Arbitrage/pull/31) observability؛ [#32](https://github.com/elvito2808/Bot-Arbitrage/pull/32) CLI مستقل؛ [#33](https://github.com/elvito2808/Bot-Arbitrage/pull/33) NetSwap و تشخیص ORBS؛ [#34](https://github.com/elvito2808/Bot-Arbitrage/pull/34) depth؛ [#35](https://github.com/elvito2808/Bot-Arbitrage/pull/35) فرمت QuickSwap.
- آخرین خروجی‌های NetSwap و QuickSwap و تأیید مالک در گفتگو؛ اعداد بخش 11.3 از آن استخراج شده‌اند. این شواهد در لحظه تهیه پیش‌نویس به مخزن اضافه نشده‌اند.

**ثبت سند:** مالک در 2026-12-30 سند را پذیرفت و ثبت آن را درخواست کرد. سند در `project/WORKER_DEVELOPMENT_STANDARD.md` مرجع عمومی توسعه Workerهاست؛ سند فنی قدیمی و سوابق مرحله‌ای حفظ می‌شوند. ارجاع کوتاه در `AGENTS.md` مطالعه سند را برای توسعه‌های بعدی الزامی می‌کند. این ثبت صرفاً مستنداتی است و مجوز تغییر کد، پارامتر، شبکه، CLI یا استقرار نیست.

### وضعیت نهایی پذیرش

- پذیرش مالک از آخرین لاگ‌های قیمت و آربیتراژ NetSwap و QuickSwap: ثبت‌شده.
- پذیرش سند به عنوان استاندارد توسعه: تأیید صریح مالک در 2026-12-30.
- ثبت در مخزن: با اجازه صریح مالک، از مسیر PR مستنداتی؛ شواهد انتشار در تاریخچه Git ثبت می‌شود.
- تأیید مستقل وضعیت دقیق Runtime SHA آخرین لاگ‌ها، همه قابلیت‌های نهایی پنل، stop/reboot/rollback روی VPS و فعال‌سازی Normal: جداگانه باقی مانده‌اند؛ در این گزارش تأیید نشده‌اند.

## تکمله مصوبه مالک — همسان‌سازی QuickSwap با NetSwap (2027-01-01)

پس از بررسی آزمایش ۴۸ ساعته، مالک صریحاً سه تغییر برای QuickSwap تأیید کرد:

- در مسیر managed، Chain ID و هویت قراردادها/توکن‌ها و تطبیق Router در نخستین qualification انجام می‌شود؛ چرخه عادی فقط head، ذخایر همان بلوک و hash canonical را می‌خواند (سه فراخوانی منطقی RPC). پس از خطای transport چرخه بعدی اتصال را دوباره بررسی می‌کند. قیمت آخر فقط در صورت اعتبار اصلی و تطابق pair و حجم، بدون تمدید زمان، قابل استفاده است. خطای هویت، reorg، نقدینگی صفر یا quote نامعتبر سبب استفاده از cache نمی‌شود. گزارش RPC در حالت cache باید failed باشد؛ قیمت و زمان اصلی حفظ شوند. تست تشخیصی مستقل همچنان qualification کامل دارد.
- Retry چرخه طبق همان الگوی NetSwap مشترک و تنظیم قابل تغییر موجود اجرا می‌شود؛ ارسال تکراری تراکنش و failover خودکار RPC اضافه نمی‌شود. در Normal، preflight، شبیه‌سازی، سقف gas، reserve، allowance، nonce، finality و هماهنگ‌کننده اجرای موجود حفظ می‌شوند؛ قیمت cache به‌تنهایی مجوز امضا یا ارسال نیست.
- در Dry-Run معیار پذیرش Estimated Profit (مثل NetSwap) است؛ نه Bounded Profit. کنترل موجودی، هزینه‌های تأییدشده، محدودیت‌های ورودی/خروجی، اعتبار قیمت و جلوگیری از ثبت تکراری همان observation حفظ می‌شوند. این تغییر تنها به شبیه‌سازی مربوط است و معیار Normal را تغییر نمی‌دهد.

این تکمله در بخش‌های متعارض 4.1 و 5 و سیاست Dry-Run، فقط برای Worker مدیریت‌شده QuickSwap و مطابق تصریح مالک اولویت دارد. نتیجه آزمایش آفلاین مجوز فعال‌سازی Normal نیست.

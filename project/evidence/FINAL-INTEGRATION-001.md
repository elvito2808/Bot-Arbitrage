# FINAL-INTEGRATION-001

وضعیت در ۲۰۲۶-۱۲-۰۸: اصلاحات Simulation و آزمون یکپارچه انجام شدند. معیار تکمیل کل مأموریت باز است. مبنا `6df76ca327effe77c131882790b4f723a448f85c` است. تصمیم ۸۷ در مبنا ثبت شده و تصمیمات ۸۸-A و ۸۹-A در دستور مالک این مأموریت ارجاع شده‌اند. متن مستقل دو تصمیم اخیر در مبنا ضمیمه نشده است. رفتار سود تخمینی مطابق مفاد صریح دستور مأموریت پیاده شده است.

| بخش | اصلاح و شاهد | مورد باز |
| --- | --- | --- |
| SaucerSwap / Hedera | مسیر عمومی alias استخر را تنها پس از تطبیق Factory و گزارش Mirror Node برای شناسهٔ رسمی می‌پذیرد. عضویت، Freeze و KYC در refresh موجودی مشاهده می‌شوند. ابزار مالک وضعیت برنامهٔ سفارشی HTS هر دو توکن و تخمین گس Relay را گزارش می‌کند. | بایت‌کد و ABI مستقل مستقر، اعتبارسنجی کارمزد هر عملیات HAPI و انتساب هزینه و گردش واقعی HTS برای اجرای هماهنگ. Relay همچنان تخمین تشخیصی جدا است. |
| NetSwap / Metis | آدرس استخر از CREATE2 بازتولید شد. مسیر مشاهدهٔ عمومی با بررسی هویت، کد، ذخایر، decimals و قیمت Router کار می‌کند. بررسی هش مستقل از فایل اختیاری، در صورت ارائه، همچنان اعمال می‌شود. nonce تأییدشده و pending خوانده می‌شوند. پیش از Shanghai گس شامل L1 است. از Shanghai، هزینهٔ L1 از Oracle با ورودی RLP شش‌فیلدی و بدون امضا برآورد می‌شود. | هش‌های مستقر مستقل، رفتار دقیق Relay انتخابی، کران قابل اعمال هزینهٔ L1 و ارائه‌دهندهٔ دریافت نتیجه و انتساب گردش واقعی. مسیر اجرای محافظت‌شده `quote()` همچنان هش مستقل می‌خواهد. در صورت ناممکن بودن برآورد swap پیش از approval، خروجی ناقص است. |
| KuCoin | کلاینت فقط‌خواندنی نرخ taker نماد را با مجوز General می‌خواند. نرخ در پنجرهٔ موجودی cache می‌شود. وجود مالیات اعلام‌شده با سیاست بدهکارسازی نامعلوم، جهت مربوط را ناقص می‌کند. عمق عمومی و REST fallback در حالت بدون کلید باقی‌اند. | نرخ دریافتی ارز برداشت کارمزد، گرد کردن، تخفیف و گردش حساب را اثبات نمی‌کند. اعتبارسنجی صفحه‌بندی fills و تطبیق واقعی حساب باز است. |
| سود و Workerها | سود تخمینی و مقایسهٔ آن با آستانه فیلد جدا دارند. محاسبهٔ ناقص و کفایت موجودی جدا گزارش می‌شوند. تنها وقتی هر دو سمت پوشش کران دارند رقم کران‌دار محاسبه می‌شود. یک فرمان هر دو Worker را اجرا می‌کند و نمونه‌ها تنظیمات مستقل دارند. | HBAR تا داشتن پوشش معقول هزینهٔ بومی و HTS مبلغ جزئی گزارش می‌کند. Simulation سود قطعی تحقق‌یافته ثبت نمی‌کند. |
| اجرای معاملات | تست‌های DEX-first، FOK، سقف زیان، retry، رزرو، journal، nonce و تطبیق تزریقی حفظ شده‌اند. | تولید شواهد واقعی تسویه و ارزش‌گذاری، اتصال سرتاسری ارائه‌دهندگان معاملاتی، نهایی‌سازی، انحصار بین میزبان‌ها، تعیین تکلیف journalهای قبلی و مجوز جداگانهٔ Normal بازند. |

## منابع و حدود شواهد

- نشانی‌های SaucerSwap و شناسهٔ استخر از منابع رسمی ثبت‌شده در [گزارش SaucerSwap](saucerswap/SAUCERSWAP-CORR-001.md) هستند. Mirror Node مسیرهای contract، account token relationships و token metadata را منتشر کرده است. این منابع قرارداد خواندن را توصیف می‌کنند. [Hiero Mirror OpenAPI](https://github.com/hiero-ledger/hiero-mirror-node/blob/5f7e656eaf0c7c52258b82577c9dc7f84f0647dd/rest/api/v1/openapi.yml)
- فرمول `keccak256(0xff || FACTORY || keccak256(token0 || token1) || init_code_hash)` با توکن‌های مرتب‌شده به `0x3d60afecf67e6ba950b499137a72478b2ca7c5a1` می‌رسد. پوشهٔ deploy رسمی NetSwap در این revision فقط artifactهای testnet دارد. درخواست صفحات اکسپلورر عمومی Andromeda و Metis از پروکسی محیط با ۴۰۳ مواجه شد. [NetSwap Router](https://github.com/Netswap/exchange-contracts/blob/5422a4deb405b42827120702999bd41f029d6f6b/contracts/NetSwapRouter.sol) · [منابع توکن و طراحی](netswap/NETSWAP-IMPL-001.md)
- Metis در تنظیمات Andromeda بلوک Shanghai را `18118000` مشخص کرده است. ABI Oracle و نحوهٔ شمارش هزینهٔ L1 و L2 از منابع رسمی استخراج شدند. نتیجهٔ Oracle و گس Relay برآوردند. [Chain config](https://github.com/MetisProtocol/mvm/blob/aec14aec8a8d08a19ce731ee273cb55fd9975547/go/op-program/chainconfig/chaincfg.go) · [State transition](https://github.com/MetisProtocol/mvm/blob/aec14aec8a8d08a19ce731ee273cb55fd9975547/l2geth/core/state_transition.go) · [GasPriceOracle](https://github.com/MetisProtocol/mvm/blob/aec14aec8a8d08a19ce731ee273cb55fd9975547/packages/contracts/contracts/L2/predeploys/OVM_GasPriceOracle.sol)
- مسیر `GET /api/v1/trade-fees`، پارامتر `symbols`، و ساختار پاسخ از SDK رسمی Classic Spot استخراج شده‌اند. ارز کسر کارمزد و معنای گرد کردن در این پاسخ تعیین نمی‌شوند. [KuCoin Universal SDK](https://github.com/Kucoin/kucoin-universal-sdk/tree/c2f39bdb8b7d5f31cfb3fd532f9baf2f09fd8f12/sdk/python/kucoin_universal_sdk/generate/account/fee)

## بازاجرای آفلاین

```sh
.venv/bin/python -m tools.run_offline_tests
.venv/bin/python -m pip check
git diff --check
```

۱۵۳ آزمون در مبنا و ۱۶۰ آزمون در نسخهٔ اصلاح‌شده موفق شدند. هفت آزمون افزوده‌شده مسیر واقعی فرمان و چهار جهت با ارائه‌دهندگان مصنوعی، استخر CREATE2 و جدایی مسیر اجرای محافظت‌شده، مرز Shanghai و nonce، تطبیق alias و وضعیت عضویت، برنامهٔ HTS ناقص، و مشاهدهٔ نرخ و مالیات حساب را پوشش می‌دهند. اولین اجرای آزمون CLI جدید نشان داد fixture مربوط به Hedera عبارت `latest` را برای موجودی نمی‌پذیرفت و ساعت مصنوعی بازار در حوزهٔ زمانی دیگری بود. fixture اصلاح و کل مجموعه دوباره اجرا شد.

منع ساخت `socket` و `socketpair` با Linux seccomp در آزمون‌ها فعال بود. هیچ بررسی عملی RPC، REST، WebSocket یا VPS و هیچ امضا با کلید واقعی، ثبت سفارش، Approval، تراکنش یا جابه‌جایی دارایی انجام نشد. بررسی فقط‌خواندنی عملی برای مالک باقی است.


## ادامهٔ مأموریت پس از مجوز انتشار

شاخهٔ main ابتدا با fast-forward به `cf025b06385bd921efb91b4e9fa7eac08be6f571` رسید. هر ۱۶۰ آزمون نسخهٔ اول دوباره اجرا شدند. مجموعهٔ ادامهٔ مأموریت ۱۶۵ آزمون موفق بود و بررسی وابستگی و diff موفق شدند.

- **Hedera:** پاسخ قرارداد در Mirror Node دارای `runtime_bytecode` است. ابزار فقط‌خواندنی برای Router، Factory و pool هش آن را مستقل از RPC در بلوک قیمت مقایسه می‌کند. در Simulation از `network/fees?mode=STATE` برای Association و Approval، با اندازهٔ امضای متناظر با کلید عمومی primitive و بدون ایجاد امضای معتبر، و از نرخ جاری برای تبدیل tinycent به tinybar استفاده می‌شود. تخمین گس Relay برای swap جدا از هزینهٔ پیش‌نیاز و به‌عنوان تقریب ثبت می‌شود. در صورت کامل بودن مؤلفه‌ها و عدم مشاهدهٔ هزینهٔ سفارشی HTS، سود تخمینی بدون کران ارائه می‌شود. تست رسمی Mirror برای ContractCall در حالت INTRINSIC صفر می‌دهد، بنابراین صفر به‌عنوان تخمین هزینهٔ swap HAPI پذیرفته نشده است. [Mirror schema](https://github.com/hiero-ledger/hiero-mirror-node/blob/5f7e656eaf0c7c52258b82577c9dc7f84f0647dd/rest/api/v1/openapi.yml) · [Fee tests](https://github.com/hiero-ledger/hiero-mirror-node/blob/5f7e656eaf0c7c52258b82577c9dc7f84f0647dd/rest-java/src/test/java/org/hiero/mirror/restjava/service/fee/FeeEstimationServiceTest.java)
- **Metis:** تشخیص فقط‌خواندنی رسید، hash تراکنش، بلوک canonical، بلوک finalized، sender، target، nonce و قیمت گس سازگار با تراکنش legacy زنجیرهٔ ۱۰۸۸ را می‌خواهد. هزینهٔ L1 پس از Shanghai جدا در رسید اعمال می‌شود. پیش از Shanghai دوباره به گس اضافه نمی‌شود. برآوردهای قابل محاسبه عملیات پیش‌نیاز حتی هنگام شکست برآورد swap در مبلغ جزئی باقی می‌مانند. کران تضمین‌شدهٔ L1 از `getL1Fee` به دست نمی‌آید. [Receipt implementation](https://github.com/MetisProtocol/mvm/blob/aec14aec8a8d08a19ce731ee273cb55fd9975547/l2geth/internal/ethapi/api.go)
- **KuCoin:** مطابق schema رسمی، فیلد مالیات تنها در بعضی مناطق برمی‌گردد. هماهنگ‌کننده فقط پس از اعتبارسنجی مستقل سیاست بدون مالیات، نبود فیلد را صفر تفسیر می‌کند. گزارش مالیات یا نرخ غیرصفر همچنان تطبیق خودکار را مسدود می‌کند. صفحه‌بندی fills شناسهٔ مثبت یکتا و cursor نزولی را کنترل می‌کند. اگر حساب یا API رفتار مستند را بروز ندهد، نتیجه نامعلوم باقی می‌ماند. [Classic Spot schema](https://github.com/Kucoin/kucoin-universal-sdk/blob/c2f39bdb8b7d5f31cfb3fd532f9baf2f09fd8f12/spec/rest/api/openapi-spot-order.json)
- **مرز تکمیل:** ارائه‌دهندگان مشاهدهٔ رسید در دسترس‌اند. نسبت دادن همهٔ تغییرات دارایی به عملیات، رد گردش مستقل و Held، و شواهد دقیق هزینه در journal باید پیش از تعیین تکلیف رزرو برقرار شوند. این اتصال واقعی هنوز کامل نیست. شواهد اختصاصی حساب یا کلید لازم نیست برای اجرای Simulation ارسال شوند. کنترل‌های Normal حفظ شدند و هیچ تست عملی شبکه یا عملیات معاملاتی انجام نشد.


## پیگیری گزارش VPS مالک

در اجرای گزارش‌شده روی `1529843b`، کوکوین REST و اشتراک WS هر دو نماد موفق بودند. Hedera در chain ID شکست خورد. Metis پس از اتصال در خواندن موجودی و ابزار تشخیص متوقف ماند. هیچ چرخهٔ کامل و توقف پاک مشاهده نشد.

اصلاح آفلاین نشان داد timeout سوکت برای یک خواندن، سقف کل یک عملیات چنددرخواستی یا DNS نیست. انتظار مسیرهای فقط‌خواندنی اکنون سقف مرحله و توقف مشترک دارد. برای هر RPC و Mirror تنها یک درخواست معطل می‌ماند و پس از لغو به نتیجهٔ دیررس اتکا نمی‌شود. مسیر KuCoin هم سقف درخواست‌های معطل و لغو اتصال اولیهٔ WS دارد. TLS، پروکسی urllib و کنترل ممنوعیت redirect حفظ شدند. batch به فراخوانی‌های خواندنی محدود است و کنترل هویت، بلوک و زمان اعتبار قیمت حفظ می‌شود.

۱۶۵ سناریوی مبنا و پنج سناریوی جدید شامل همبستگی پاسخ‌های batch، بازگشت تکی، پالایش خطای DNS، لغو خواندن معطل و توقف واقعی runner با RPC مصنوعی، مجموعاً ۱۷۰ آزمون با منع ساخت socket و socketpair موفق شدند. منشأ دقیق خطای Hedera در VPS و اثربخشی مهلت‌ها روی سرویس‌های انتخابی هنوز به بازآزمایی فقط‌خواندنی مالک نیاز دارند.

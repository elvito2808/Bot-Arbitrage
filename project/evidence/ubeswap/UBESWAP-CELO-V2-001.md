# Ubeswap V2 روی Celo — شواهد توسعهٔ worker

**وضعیت:** پیاده‌سازی و آزمون آفلاین تکمیل؛ صلاحیت زندهٔ شبکه و استقرار هنوز تأیید نشده است.

**چارچوب:** Adaptive Agent Framework v0.2، commit `04e86fcba71291d4d1d14edb77787f9f9b35404c`.

**مبنای پروژه:** `d785d96ba5eb9b1124d97ef8f7bd165867afece6`.
**شاخه:** `feature/celo-ubeswap-v2`.

## محدوده و تصمیم مالک

Worker مستقل برای Celo Mainnet، Ubeswap V2، خرید/فروش حجم ثابت ۱۰۰۰ CELO و فقط استخر `0xf5b1BC6C9c180b64F5711567b1d6a51A350f8422` ساخته شد. مالک تأیید کرد آدرس Quote Token داده‌شده همان قرارداد قدیمی Moola cUSD است؛ آدرس جایگزین انتخاب نشده است.

فهرست رسمی Ubeswap در commit `28fefe54bbaa0ee2324d78f52fe7640ef4566763` آدرس `0x64dEFa3544c695db8c535D289d843a189aa26b98` را `Moola cUSD DEPRECATED` با نماد `mcUSDxOLD` ثبت می‌کند و برای آن decimals درج نکرده است. بنابراین کد نماد رسمی فهرست را نمایش می‌دهد و مقدار decimals را حدس نمی‌زند؛ `decimals()` هر دو توکن در همان بلوک خوانده می‌شود و پاسخ نامعتبر/غایب موجب توقف quote می‌شود.

## منابع فنیِ نسخه‌دار

- [Ubeswap contracts](https://github.com/Ubeswap/ubeswap/tree/39908808dcd8e5e294642ebcdea024cc9218852a) در commit `39908808dcd8e5e294642ebcdea024cc9218852a`: [deployment addresses](https://github.com/Ubeswap/ubeswap/blob/39908808dcd8e5e294642ebcdea024cc9218852a/deployments/exchange.mainnet.addresses.json)، [Factory](https://github.com/Ubeswap/ubeswap/blob/39908808dcd8e5e294642ebcdea024cc9218852a/contracts/uniswapv2/UniswapV2Factory.sol)، [Pair](https://github.com/Ubeswap/ubeswap/blob/39908808dcd8e5e294642ebcdea024cc9218852a/contracts/uniswapv2/UniswapV2Pair.sol)، [Library](https://github.com/Ubeswap/ubeswap/blob/39908808dcd8e5e294642ebcdea024cc9218852a/contracts/uniswapv2/libraries/UniswapV2Library.sol) و [Router02](https://github.com/Ubeswap/ubeswap/blob/39908808dcd8e5e294642ebcdea024cc9218852a/contracts/uniswapv2/UniswapV2Router02.sol).
- [فهرست رسمی توکن Ubeswap](https://github.com/Ubeswap/default-token-list/blob/28fefe54bbaa0ee2324d78f52fe7640ef4566763/src/mainnet.tokens.json) در commit `28fefe54bbaa0ee2324d78f52fe7640ef4566763`.
- [اطلاعات شبکه Celo](https://github.com/celo-org/docs/blob/c132138e87fae45c3a763ceaed382c4c5b8499c7/build/tools/libraries-sdks/cli/network.mdx)، [کارمزد تراکنش](https://github.com/celo-org/docs/blob/c132138e87fae45c3a763ceaed382c4c5b8499c7/operate/specification/transaction-fees.mdx) و [finality](https://github.com/celo-org/docs/blob/c132138e87fae45c3a763ceaed382c4c5b8499c7/operate/specification/finality.mdx)، همگی در commit `c132138e87fae45c3a763ceaed382c4c5b8499c7`.

منابع Celo، chain ID برابر 42220، نماد بومی CELO و endpoint بهترین‌تلاش `https://forno.celo.org` را معرفی می‌کنند. Celo از EIP-1559 استفاده می‌کند و L1/operator fee را صفر پیکربندی کرده است. Forno نرخ‌محدود است؛ می‌توان endpoint را از `rpc.local.toml` جایگزین کرد.

## تصمیم‌ها و پیاده‌سازی

- Deployment رسمی در source فوق: Factory `0x62d5b84be28a183abb507e125b384122d2c25fae` و Router02 `0xe3d8bd6aed4f159bc8000a9cd47cffdb95f96121`.
- منبع Pair یک AMM از نوع V2 با ثابت حاصل‌ضرب است. Pair هنگام Swap کارمزد ورودی `3/1000` می‌گیرد؛ کارمزد `feeTo` در Factory، mint کارمزد LP هنگام رویدادهای نقدینگی است و جایگزین یا افزودهٔ جداگانه‌ای به فرمول Swap نیست. برای `B` ذخیرهٔ CELO، `Q` ذخیرهٔ Quote و `A` حجم اتمی:
  - خرید exact-output: `floor(Q × A × 1000 / ((B − A) × 997)) + 1`.
  - فروش exact-input: `floor(A × 997 × Q / (B × 1000 + A × 997))`.
- الگوریتم CREATE2 و `pairCodeHash` نسخهٔ رسمی را با دو آدرس توکن اجرا کردیم؛ نتیجه دقیقاً با استخر تعیین‌شده توسط مالک برابر است. این یک بررسی استاتیک است، نه مشاهدهٔ `getPair()` یا اثبات bytecode مستقر.
- `dex/ubeswap/client.py` هویت شبکه، وجود کد، Router/Factory/Pair، `pairCodeHash`, ترتیب توکن‌ها، decimals، ذخایر، بلوک canonical و تازگی quote را اعتبارسنجی می‌کند. قیمت reserve باید در همان بلوک با هر دو پاسخ Router برابر باشد.
- `Pair` قابل تزریق است تا جفت سازگار دیگری بدون تغییر منطق quote استفاده شود؛ آدرس‌های deployment و hash برای همین نسخهٔ Ubeswap ثابت‌اند. محاسبات اتمی فقط با Integer/Decimal انجام می‌شوند.
- ساخت Swap فقط به‌صورت unsigned است: خرید exact-output و فروش exact-input، کنترل موجودی/allowance، nonce، `eth_call` و gas estimate. Approval، امضا و broadcast پیاده‌سازی یا اجرا نشده‌اند. `dex/ubeswap/receipt.py` برای receipt نهایی، هویت تراکنش، رویداد Swap و انتقال دقیق دو توکن را بررسی می‌کند.
- اعتبار quote ده ثانیه، deadline سی ثانیه و slippage یک basis point از الگوی موجود پروژه استفاده می‌کنند؛ این‌ها تنظیمات اولیهٔ تشخیصی‌اند، نه تأیید مالک برای Production یا اجرای معامله.

## تغییرات و شواهد آزمون

- فایل‌ها: `dex/ubeswap/{__init__,config,client,receipt}.py`، چهار ABI محدود در `dex/ubeswap/abi/`، `tools/check_ubeswap.py`، `tests/test_ubeswap.py`، `tests/test_ubeswap_receipt.py` و همین گزارش/نقشه‌راه.
- آزمون‌های جدید، تماماً fixture مصنوعی و با ایجاد socket مسدودشده: ۱۵/۱۵ موفق؛ شامل vector مستقل قیمت، decimals مختلف ۱۸ و ۶، CREATE2، پاسخ‌های نادرست قرارداد/Router، freshness و reorg، calldata، slippage، موجودی/allowance، EIP-1559، finality و تطبیق receipt/logها.
- خط مبنای همان checkout پیش از تغییر: ۳۲۷ آزمون آفلاین موفق. پس از تغییر: ۳۴۲ آزمون آفلاین موفق. `pip check` و اعتبارسنجی JSON ABI نیز موفق‌اند. وابستگی یا manifest جدیدی اضافه نشد.
- Vector قیمت فوقِ ۱۸-decimal فقط fixture است: با ذخایر مصنوعی ۱٬۰۰۰٬۰۰۰ CELO و ۲٬۰۰۰٬۰۰۰ Quote برای ۱۰۰۰ CELO، BUY برابر `2008.02608024273019258` و SELL برابر `1992.013962079806432986` واحد Quote است. این اعداد quote زنده یا نقدینگی واقعی نیستند.

## موارد باز و آزمون فقط‌خواندنی مالک

هیچ اتصال RPC، آزمون آنلاین، quote زنده، تراکنش، signing یا انتقال دارایی توسط Agent انجام نشده است. وجود کد در runtime با source تأیید نشده؛ decimals واقعی، وضعیت pool/liquidity، تطبیق Router زنده، رفتار transfer دو توکن، برآورد گس، شبیه‌سازی تراکنش و مشاهدهٔ receipt در محیط واقعی هنوز تأیید نشده‌اند. نه worker در سرویس/Production ثبت شده و نه سودآوری بررسی شده است.

پس از نصب وابستگی‌های موجود پروژه، از checkout همین شاخه در محیط مجاز اجرا کنید:

```bash
python -B -m tools.check_ubeswap
```

این دستور از endpoint Celo می‌خواند و wallet نمی‌خواهد؛ signing، approval یا ارسال تراکنش انجام نمی‌دهد. خروجی لازم برای ادامه: chain ID، block/hash، decimals واقعی، وضعیت قراردادها و pool، reserves، دو مقدار BUY/SELL و تأیید برابری با Router. در صورت خطا، خروجی را بدون endpoint خصوصی یا اطلاعات حساب بفرستید. تا پیش از این مشاهده، quote و صلاحیت زندهٔ Worker پذیرفته‌شده محسوب نمی‌شوند.

برای شبیه‌سازی unsigned نیز `Ubeswap.prepare("BUY"|"SELL", public_wallet_address)` فقط پس از quote معتبر، موجودی و allowance را می‌خواند و `eth_call`/gas estimation می‌کند؛ هیچ private key نمی‌گیرد و چیزی را امضا/ارسال نمی‌کند. نتیجهٔ `receipt.finalized(...)` باید همراه `base_decimals` همان quote به کار رود. در نبود allowance، کد متوقف می‌شود و Approval خودکار ندارد.

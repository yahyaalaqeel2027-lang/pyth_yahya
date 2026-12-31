# إنشاء ملف التثبيت (Windows 10 / 11 - 64 بت)

## على جهاز البناء فقط (جهازك)

1. ثبّت Python 3.13 (64 بت) مع تفعيل Add to PATH.
2. ثبّت Inno Setup 6 (الإصدار 6.3 أو أحدث): https://jrsoftware.org/isdl.php
3. نزّل "Evergreen Standalone Installer (x64)" من https://developer.microsoft.com/microsoft-edge/webview2/ وضعه في packaging\\redist.
4. فك الضغط في مسار قصير مثل C:\\GM ثم شغّل packaging\\build_exe.bat (يحتاج إنترنت).

الناتج: packaging\\output\\GMFollowup_Setup.exe

## على بقية الأجهزة

- يُنسخ ملف التثبيت وحده ويُشغَّل (يطلب صلاحية المدير). لا يحتاج Python ولا إنترنت.
- يُثبَّت WebView2 تلقائيًا إن لم يكن موجودًا.
- قد تظهر رسالة SmartScreen لأن الملف غير موقّع: "مزيد من المعلومات" ثم "تشغيل على أي حال".
- يُفضَّل أن يكون Windows 10 محدَّثًا (الإصدار 1903 أو أحدث).

## البيانات

- تبقى في %LOCALAPPDATA%\\GMFollowup (الإعدادات في %APPDATA%\\GMFollowup)، وهو مكانها الحالي، فتظهر بياناتك السابقة كما هي.
- الترقية أو إلغاء التثبيت لا يحذفان البيانات. خذ نسخة من المجلد قبل أول ترقية.

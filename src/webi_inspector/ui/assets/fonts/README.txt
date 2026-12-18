Barlow ve Barlow Condensed ttf dosyalarını BU KLASÖRE koyun:

    Barlow-Regular.ttf
    Barlow-Medium.ttf
    Barlow-SemiBold.ttf
    BarlowCondensed-SemiBold.ttf
    BarlowCondensed-Bold.ttf

Kaynak: https://fonts.google.com/specimen/Barlow  (SIL Open Font License 1.1 —
ticari kullanım ve dağıtım serbest; LICENSE dosyasını da yanına koyun.)

theme.py bu dosyaları AddFontResourceExW(FR_PRIVATE) ile YALNIZ uygulama
sürecine yükler: font kurulumu ya da yönetici hakkı gerekmez. Klasör boşsa
uygulama Segoe UI'ya düşer ve normal çalışır.

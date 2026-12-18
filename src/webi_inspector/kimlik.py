"""Uygulamanın kimliği: adı, yazarı, iletişim bilgisi — TEK yerde.

Pencere başlığı, "Hakkında" penceresi, üretilen belgelerin "üreten" alanı ve
kurulum betikleri adı buradan alır; ad bir daha değişirse tek satır değişir.

`VERI_KLASORU` BİLEREK ESKİ ADDA kalır. Kullanıcının ayarları, kayıtlı
bağlantıları ve universe eşlemesi ``%APPDATA%\\WebiRaporAnaliz`` altında
durur; klasör adını uygulama adıyla birlikte değiştirmek bunların hepsini
sessizce sıfırlardı (kullanıcı "ayarlarım gitti" derdi, hata da çıkmazdı).
"""
from __future__ import annotations

UYGULAMA_ADI = "BI-Inspector"
VERI_KLASORU = "WebiRaporAnaliz"

YAZAR = "Oguzhan Balaban"
LINKEDIN = "https://www.linkedin.com/in/balabanoguzhan/"
EPOSTA = "ogzhnblbn41@gmail.com"
DEPO = "https://github.com/oguzhanbalaban/BI-Inspector"
TELIF = "© 2026 " + YAZAR


def hakkinda_satirlari() -> list[str]:
    """"Hakkında" penceresinde gösterilecek satırlar (boş alan basılmaz)."""
    from . import __version__
    satirlar = ["%s %s" % (UYGULAMA_ADI, __version__),
                "SAP BusinessObjects rapor çözümleme, etki analizi ve ortam göçü",
                "Geliştiren: " + YAZAR]
    if LINKEDIN:
        satirlar.append("LinkedIn: " + LINKEDIN)
    if EPOSTA:
        satirlar.append("E-posta: " + EPOSTA)
    satirlar += [DEPO, TELIF]
    return satirlar

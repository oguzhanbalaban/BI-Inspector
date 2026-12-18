"""Küçük bir `.docx` yazıcısı — yalnız stdlib.

**Neden `python-docx` değil?** Depo bugüne kadar tek bir çalışma zamanı
bağımlılığıyla (openpyxl) idare etti; exe'yi de bu sadelik küçük tutuyor.
`.docx` zaten bir ZIP içinde birkaç XML dosyasıdır ve bir veri sözlüğünün
ihtiyacı olan üç şey (başlık, paragraf, tablo) bunun en basit köşesinde
durur. Yeni bir bağımlılık, PyInstaller'da yeni bir gizli import ve yeni bir
kırılma noktası demekti.

Kapsam bilinçli olarak dardır: resim, üstbilgi, dipnot, stil özelleştirme
yoktur. Buraya bir özellik eklemek gerekirse önce "bu belge gerçekten Word'de
mi üretilmeli" diye sormak lazım — çünkü bu modül bir Word klonu değil,
devir teslim belgesi üretecek kadarıdır.
"""

from __future__ import annotations

import zipfile
from datetime import datetime, timezone
from typing import Iterable, Optional, Sequence

# XML'de kaçırılması gereken karakterler + Word'ün hiç kabul etmediği
# denetim karakterleri (0x00–0x1F, sekme ve satır sonu hariç). Kaynak metin
# CMS'ten ve .pdm'den geliyor; oralarda ne olduğunu garanti edemeyiz.
_GECERLI = {0x09, 0x0A, 0x0D}

# NOT: profilde bu işlev çok sayıda üreteç adımı gösterdiği için bir kez
# `str.translate` tablosuna çevrildi — ve ÖLÇÜNCE %20 DAHA YAVAŞ çıktı
# (2 000 çağrı: 0,028 sn → 0,035 sn). Çağrı sayısı çok, ama toplam maliyeti
# az; aşağıdaki hâli hem daha hızlı hem daha okunur. Tekrar denenmesin.
def esc(s: object) -> str:
    m = "" if s is None else str(s)
    m = "".join(c for c in m if ord(c) >= 0x20 or ord(c) in _GECERLI)
    return (m.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))


_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>"""

_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
</Relationships>"""

_DOC_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""


def _stil(kimlik: str, ad: str, boyut: int, kalin: bool,
          renk: str = "000000", once: int = 0, sonra: int = 0,
          anahat: Optional[int] = None) -> str:
    """Tek bir paragraf stili. `boyut` yarım punto (yani 20 = 10 punto)."""
    return (
        '<w:style w:type="paragraph" w:styleId="%s"><w:name w:val="%s"/>'
        '<w:basedOn w:val="Normal"/><w:qFormat/>'
        "<w:pPr>%s<w:spacing w:before=\"%d\" w:after=\"%d\"/></w:pPr>"
        '<w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/>'
        '<w:sz w:val="%d"/><w:color w:val="%s"/>%s</w:rPr></w:style>'
        % (kimlik, ad,
           '<w:outlineLvl w:val="%d"/>' % anahat if anahat is not None else "",
           once, sonra, boyut, renk, "<w:b/>" if kalin else ""))


_STYLES = ("""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:docDefaults><w:rPrDefault><w:rPr>
<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="20"/>
</w:rPr></w:rPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal">
<w:name w:val="Normal"/><w:qFormat/>
<w:pPr><w:spacing w:after="80"/></w:pPr></w:style>"""
          + _stil("Title", "Title", 56, True, "1A1A1A", 0, 240)
          + _stil("Heading1", "heading 1", 32, True, "1F3864", 320, 120, 0)
          + _stil("Heading2", "heading 2", 26, True, "2E5395", 240, 100, 1)
          + _stil("Heading3", "heading 3", 22, True, "404040", 180, 80, 2)
          + _stil("Muted", "Muted", 18, False, "595959", 0, 60)
          + """<w:style w:type="table" w:styleId="Cizgili"><w:name w:val="Table Grid"/>
<w:tblPr><w:tblBorders>
<w:top w:val="single" w:sz="4" w:color="BFBFBF"/>
<w:left w:val="single" w:sz="4" w:color="BFBFBF"/>
<w:bottom w:val="single" w:sz="4" w:color="BFBFBF"/>
<w:right w:val="single" w:sz="4" w:color="BFBFBF"/>
<w:insideH w:val="single" w:sz="4" w:color="D9D9D9"/>
<w:insideV w:val="single" w:sz="4" w:color="D9D9D9"/>
</w:tblBorders></w:tblPr></w:style>
</w:styles>""")


class Belge:
    """Sırayla başlık/paragraf/tablo eklenen bir Word belgesi."""

    def __init__(self, baslik: str = "", yatay: bool = False) -> None:
        self._parcalar: list[str] = []
        self._baslik = baslik
        self._yatay = yatay

    # ------------------------------------------------------------- içerik
    def title(self, metin: str) -> "Belge":
        return self._p(metin, "Title")

    def h1(self, metin: str) -> "Belge":
        return self._p(metin, "Heading1")

    def h2(self, metin: str) -> "Belge":
        return self._p(metin, "Heading2")

    def h3(self, metin: str) -> "Belge":
        return self._p(metin, "Heading3")

    def p(self, metin: str = "", muted: bool = False) -> "Belge":
        return self._p(metin, "Muted" if muted else "Normal")

    def bullets(self, satirlar: Iterable[str]) -> "Belge":
        for s in satirlar:
            # Gerçek liste numaralandırması `numbering.xml` ister; devir teslim
            # belgesi için görsel madde işareti yeterli ve daha az kırılgan.
            self._p("•  " + str(s), "Normal")
        return self

    def _p(self, metin: str, stil: str) -> "Belge":
        self._parcalar.append(
            '<w:p><w:pPr><w:pStyle w:val="%s"/></w:pPr>%s</w:p>'
            % (stil, self._run(metin)))
        return self

    @staticmethod
    def _run(metin: str, kalin: bool = False) -> str:
        if not metin:
            return ""
        # Satır sonlarını Word'ün anladığı <w:br/> ile ver
        parcalar = str(metin).split("\n")
        icerik = ("<w:br/>").join(
            '<w:t xml:space="preserve">%s</w:t>' % esc(p) for p in parcalar)
        return "<w:r>%s%s</w:r>" % (
            "<w:rPr><w:b/></w:rPr>" if kalin else "", icerik)

    def table(self, basliklar: Sequence[str], satirlar: Iterable[Sequence[object]],
              genislikler: Optional[Sequence[int]] = None) -> "Belge":
        """Basit tablo. `genislikler` yirmide-bir punto (dxa) cinsindendir."""
        satirlar = list(satirlar)
        n = len(basliklar)
        if genislikler is None:
            genislikler = [int(9360 / n)] * n       # A4 dikey kullanılabilir en

        grid = "".join('<w:gridCol w:w="%d"/>' % g for g in genislikler)
        parcalar = [
            '<w:tbl><w:tblPr><w:tblStyle w:val="Cizgili"/>'
            '<w:tblW w:w="0" w:type="auto"/></w:tblPr>'
            "<w:tblGrid>%s</w:tblGrid>" % grid]

        # Başlık satırı her sayfada tekrarlansın (tblHeader) — uzun sözlükte şart
        parcalar.append(
            '<w:tr><w:trPr><w:tblHeader/></w:trPr>%s</w:tr>'
            % "".join(self._hucre(b, genislikler[i], kalin=True, gri=True)
                      for i, b in enumerate(basliklar)))
        for satir in satirlar:
            hucreler = list(satir) + [""] * (n - len(satir))
            parcalar.append("<w:tr>%s</w:tr>" % "".join(
                self._hucre(h, genislikler[i]) for i, h in enumerate(hucreler[:n])))
        parcalar.append("</w:tbl>")
        # Word iki tabloyu ayırmak için aralarında paragraf ister
        parcalar.append("<w:p/>")
        self._parcalar.append("".join(parcalar))
        return self

    def _hucre(self, metin: object, genislik: int, kalin: bool = False,
               gri: bool = False) -> str:
        return (
            '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s</w:tcPr>'
            "<w:p><w:pPr><w:spacing w:after=\"0\"/></w:pPr>%s</w:p></w:tc>"
            % (genislik,
               '<w:shd w:val="clear" w:fill="EDF2F9"/>' if gri else "",
               self._run("" if metin is None else str(metin), kalin)))

    def page_break(self) -> "Belge":
        self._parcalar.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
        return self

    # -------------------------------------------------------------- yazma
    def save(self, path: str) -> None:
        en, boy = (16838, 11906) if self._yatay else (11906, 16838)
        sayfa = ('<w:sectPr><w:pgSz w:w="%d" w:h="%d"%s/>'
                 '<w:pgMar w:top="900" w:right="800" w:bottom="900" w:left="800"'
                 ' w:header="480" w:footer="480" w:gutter="0"/></w:sectPr>'
                 % (en, boy, ' w:orient="landscape"' if self._yatay else ""))
        doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               '<w:document xmlns:w="http://schemas.openxmlformats.org/'
               'wordprocessingml/2006/main"><w:body>%s%s</w:body></w:document>'
               % ("".join(self._parcalar), sayfa))
        simdi = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/'
                'package/2006/metadata/core-properties"'
                ' xmlns:dc="http://purl.org/dc/elements/1.1/"'
                ' xmlns:dcterms="http://purl.org/dc/terms/"'
                ' xmlns:dcmitype="http://purl.org/dc/dcmitype/"'
                ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                "<dc:title>%s</dc:title>"
                "<dc:creator>WebI Rapor Analiz</dc:creator>"
                "<cp:lastModifiedBy>WebI Rapor Analiz</cp:lastModifiedBy>"
                '<dcterms:created xsi:type="dcterms:W3CDTF">%s</dcterms:created>'
                '<dcterms:modified xsi:type="dcterms:W3CDTF">%s</dcterms:modified>'
                "</cp:coreProperties>" % (esc(self._baslik), simdi, simdi))

        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", _CONTENT_TYPES)
            z.writestr("_rels/.rels", _RELS)
            z.writestr("docProps/core.xml", core)
            z.writestr("word/_rels/document.xml.rels", _DOC_RELS)
            z.writestr("word/styles.xml", _STYLES)
            z.writestr("word/document.xml", doc)

"""Exe'nin Windows dosya özelliklerini (ad, sürüm, yazar, telif) üretir.

    python installer\\surum_bilgisi.py <çıktı dosyası> <ürün adı> <exe adı>

Çıktı PyInstaller'ın `--version-file` biçimidir. Bilgiler tek kaynaktan,
`webi_inspector.kimlik` ve `webi_inspector.__version__`'dan gelir; Explorer'da
exe'ye sağ tıklayıp Özellikler → Ayrıntılar'a bakan kişi uygulamanın adını,
sürümünü ve kimin geliştirdiğini görür.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))

from webi_inspector import __version__, kimlik  # noqa: E402

_SABLON = """VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={parca!r},
    prodvers={parca!r},
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,
    date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041F04B0', [
      StringStruct('CompanyName', {yazar!r}),
      StringStruct('FileDescription', {aciklama!r}),
      StringStruct('FileVersion', {surum!r}),
      StringStruct('InternalName', {urun!r}),
      StringStruct('LegalCopyright', {telif!r}),
      StringStruct('OriginalFilename', {exe!r}),
      StringStruct('ProductName', {urun!r}),
      StringStruct('ProductVersion', {surum!r})])]),
    VarFileInfo([VarStruct('Translation', [1055, 1200])])
  ]
)
"""


def surum_bilgisi(urun: str, exe: str, aciklama: str = "") -> str:
    """PyInstaller sürüm dosyasının metni."""
    parca = tuple(int(p) for p in __version__.split(".")) + (0,)
    return _SABLON.format(
        parca=parca, surum=__version__, urun=urun, exe=exe,
        yazar=kimlik.YAZAR, telif=kimlik.TELIF,
        aciklama=aciklama or "SAP BusinessObjects rapor ve göç aracı")


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    cikti, urun, exe = argv
    os.makedirs(os.path.dirname(os.path.abspath(cikti)), exist_ok=True)
    with open(cikti, "w", encoding="utf-8") as f:
        f.write(surum_bilgisi(urun, exe))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

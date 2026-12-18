"""Qt (PySide6) arayüzü — WebI Rapor Analiz'in yeni yüzü.

Eski Tkinter arayüzü `webi_inspector.ui` altında duruyor ve `--klasik`
bayrağıyla hâlâ açılabiliyor; hiçbir özellik kaybolmasın diye geçiş
boyunca ikisi yan yana yaşıyor.
"""

# Qt'ye özel metinler sözlüğe en başta eklensin: sayfalar modül düzeyinde
# t() çağırıyor, bu yüzden kayıt onlardan ÖNCE olmalı.
from . import strings as _strings  # noqa: F401,E402

__all__ = ["tokens", "style", "icons", "widgets", "app"]

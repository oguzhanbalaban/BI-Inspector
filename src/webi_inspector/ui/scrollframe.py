"""Dikey kaydırılabilir çerçeve.

NEDEN VAR: "CMS'ten İndir → 3. adım" sayfası uzun. Kısa ekranlı bir sunucuda
(canlıda görüldü: BO sunucusunun konsolu) yöntem kutusu bütün yüksekliği yiyor,
**İndir düğmesi pencerenin altına taşıyor ve ulaşılamıyor** — kaydırma çubuğu da
olmadığı için kullanıcının yapabileceği hiçbir şey kalmıyor.

Çözüm iki parçalı; ikisi de burada değil, çağıran tarafta anlam kazanıyor:

1. Uzun içerik bu çerçeveye konur, böylece **kaydırılabilir**.
2. Düğme satırı bu çerçevenin DIŞINDA, ağırlıksız (weight=0) bir grid satırında
   durur. Tk, yer daralınca yalnızca ağırlığı olan satırları küçültür; ağırlıksız
   satır asla küçülmez, dolayısıyla düğmeler her zaman ekranda kalır.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk


class ScrollFrame(ttk.Frame):
    """İçine konan her şeyi dikey kaydırmayla gösteren çerçeve.

    AZAMI_DOGAL: tuvalin isteyebileceği en büyük yükseklik. İçerik bundan
    uzunsa fazlası zaten kaydırmayla geliyor; sınır olmasaydı çok uzun bir
    içerik pencerenin kendisini şişirirdi.

    İçerik `scroll.inner` içine yerleştirilir. Kaydırma çubuğu yalnızca
    gerektiğinde görünür; içerik sığıyorsa hiç çıkmaz.
    """

    AZAMI_DOGAL = 560

    def __init__(self, parent, bg: str | None = None, **kw):
        super().__init__(parent, **kw)
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        # height=1: tuvalin "doğal" yüksekliği küçük olsun istemiyoruz — doğal
        # yükseklik içeriğe göre aşağıda ayarlanıyor. Ama bir taban değer şart,
        # yoksa Tk varsayılan ~7 satırlık yükseklik veriyor.
        self._son_istenen = -1
        self._canvas = tk.Canvas(self, height=1, highlightthickness=0,
                                 borderwidth=0, takefocus=0)
        if bg:
            self._canvas.configure(background=bg)
        self._vsb = ttk.Scrollbar(self, orient="vertical",
                                  command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=self._on_scroll_set)
        self._canvas.grid(row=0, column=0, sticky="nsew")
        # Çubuk başta gizli; gerekirse _on_scroll_set gösterir.
        self._vsb.grid(row=0, column=1, sticky="ns")
        self._vsb.grid_remove()
        self._cubuk_gorunur = False

        self.inner = ttk.Frame(self._canvas)
        self._win = self._canvas.create_window((0, 0), window=self.inner,
                                               anchor="nw")

        self.inner.bind("<Configure>", self._on_inner_configure)
        self._canvas.bind("<Configure>", self._on_canvas_configure)
        # Fare tekerleği yalnız imleç buradayken çalışsın; bind_all küresel
        # olduğu için giriş/çıkışta bağlanıp çözülüyor.
        self._canvas.bind("<Enter>", self._wheel_bind)
        self._canvas.bind("<Leave>", self._wheel_unbind)

    # --- iç işler ---------------------------------------------------------

    def _on_scroll_set(self, lo, hi):
        """Çubuğu yalnızca içerik sığmıyorsa göster."""
        gerekli = not (float(lo) <= 0.0 and float(hi) >= 1.0)
        if gerekli != self._cubuk_gorunur:
            (self._vsb.grid if gerekli else self._vsb.grid_remove)()
            self._cubuk_gorunur = gerekli
        self._vsb.set(lo, hi)

    def _on_inner_configure(self, _evt=None):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        # Tuval, içeriğin DOĞAL yüksekliğini istesin. Tk grid önce istenen
        # boyları dağıtır, artanı ağırlığa göre paylaştırır, YER YETMEZSE
        # ağırlıklı satırları kısar. Böylece geniş ekranda panel tam boy görünür
        # (çubuk hiç çıkmaz), dar ekranda kısılıp içeride kayar.
        # height=1 bırakılsaydı panel her zaman kısılır ve çubuk hep çıkardı.
        istenen = min(self.inner.winfo_reqheight(), self.AZAMI_DOGAL)
        if istenen != self._son_istenen:      # döngüye girmesin
            self._son_istenen = istenen
            self._canvas.configure(height=istenen)

    def _on_canvas_configure(self, evt):
        # İçerik tuval kadar geniş olsun: wraplength'li etiketler ve "ew" ile
        # yayılan çerçeveler ancak böyle doğru sarılır.
        self._canvas.itemconfigure(self._win, width=evt.width)

    # --- fare tekerleği ---------------------------------------------------

    def _wheel_bind(self, _evt=None):
        self._canvas.bind_all("<MouseWheel>", self._on_wheel)
        self._canvas.bind_all("<Button-4>", self._on_wheel)   # X11
        self._canvas.bind_all("<Button-5>", self._on_wheel)

    def _wheel_unbind(self, _evt=None):
        for dizi in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self._canvas.unbind_all(dizi)

    def _on_wheel(self, evt):
        if not self._cubuk_gorunur:
            return                      # sığıyorsa tekerlek sayfayı oynatmasın
        if getattr(evt, "num", None) == 4:
            adim = -1
        elif getattr(evt, "num", None) == 5:
            adim = 1
        else:
            adim = -1 if evt.delta > 0 else 1
        self._canvas.yview_scroll(adim, "units")

    # --- dışarıya açık ----------------------------------------------------

    def dogal_yukseklik(self) -> int:
        """İçeriğin istediği yükseklik (piksel)."""
        self.inner.update_idletasks()
        return self.inner.winfo_reqheight()

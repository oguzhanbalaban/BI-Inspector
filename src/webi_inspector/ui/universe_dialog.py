"""Universe içeriğini (nesne → SQL, tablo → kolon) okuma penceresi.

NEDEN CMS GEREKİYOR? — ölçülerek doğrulandı, tahmin değil:

LCMBIAR içindeki `.unx` dosyası universe'ün TÜM tanımını taşır (bu yüzden
başka bir ortama aktarılabiliyor). Ancak `.dfx`/`.blx` akışları şifrelidir ve
içlerindeki `Cipher` bloğu **anahtarın kendisini değil yalnızca bir anahtar
kimliğini** tutar (`MDCipher … LOCAL_KEY <keyId>`). Semantic Layer SDK dosyayı
açarken `SlSdkKeyProvider.retrieveKeyById()` çağırır; bu da anahtarı CMS'ten
ister. Oturum yoksa SDK şu hatayı verir:

    A session to CMS "…:6400" should be set in the service
    com.sap.sl.sdk.framework.cms.CmsSessionService. (SLS 11002)

Sonuç: **veri dosyanın içinde, anahtar CMS'te.** Bu yüzden bir CMS oturumu
şarttır — ama universe'ü yeniden İNDİRMEK gerekmez: elimizdeki `.unx` diske
çıkarılıp yerel olarak açılabilir (`mode=local`).
"""

from __future__ import annotations

import tempfile
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from .i18n import t


class UniverseContentDialog(tk.Toplevel):
    """CMS kimlik bilgisi alır, `.unx`'leri çıkarır ve içeriklerini okur."""

    def __init__(self, master, all_universes, on_done, defaults=None,
                 selected=None):
        """`all_universes` arşivdeki tümü, `selected` (varsa) seçili olan.

        Kapsam penceredeki radyo düğmesiyle seçilir; tek tek okumak zorunda
        kalmamak için varsayılan **tümü**dür.
        """
        super().__init__(master)
        self.all_universes = list(all_universes)
        self.selected = selected
        self.on_done = on_done
        self._running = False
        self._cancel = False

        self.title(t("unidlg.title"))
        self.geometry("780x580")
        self.transient(master)

        head = ttk.Frame(self, padding=(16, 14, 16, 4))
        head.pack(fill="x")
        ttk.Label(head, text=t("unidlg.header"),
                  font=("Segoe UI Semibold", 11)).pack(anchor="w")
        ttk.Label(head, style="Muted.TLabel", justify="left", wraplength=730,
                  text=t("unidlg.why")).pack(anchor="w", pady=(4, 0))

        # --- kapsam: tümü / yalnız seçili ---
        scope = ttk.LabelFrame(self, text=t("unidlg.scope"), padding=(12, 6))
        scope.pack(fill="x", padx=16, pady=(10, 2))
        self.v_scope = tk.StringVar(value="all")
        ttk.Radiobutton(
            scope, variable=self.v_scope, value="all",
            text=f"{t('unidlg.scope_all')}  ({len(self.all_universes)})"
        ).pack(anchor="w")
        rb_one = ttk.Radiobutton(
            scope, variable=self.v_scope, value="one",
            text=(f"{t('unidlg.scope_one')}:  {selected.name}"
                  if selected is not None else t("unidlg.scope_none")))
        rb_one.pack(anchor="w")
        if selected is None:
            rb_one.state(["disabled"])

        # --- kayıtlı bağlantılar: seç, yalnız parolayı gir ---
        from . import connection as conn
        self._conns = conn.list_all()
        if self._conns:
            pick = ttk.Frame(self, padding=(16, 8, 16, 0))
            pick.pack(fill="x")
            ttk.Label(pick, text=t("conn.pick")).pack(side="left")
            self.v_conn = tk.StringVar()
            self.conn_box = ttk.Combobox(pick, textvariable=self.v_conn,
                                         state="readonly", width=44,
                                         values=[conn.label(c) for c in self._conns])
            self.conn_box.pack(side="left", padx=(6, 0))
            self.conn_box.bind("<<ComboboxSelected>>", self._on_conn_pick)
            ttk.Label(pick, style="Muted.TLabel",
                      text=t("conn.pass_only")).pack(side="left", padx=(10, 0))

        form = ttk.Frame(self, padding=(16, 6))
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        d = defaults or {}
        self.v_host = tk.StringVar(value=d.get("host", ""))
        self.v_user = tk.StringVar(value=d.get("user", ""))
        self.v_pass = tk.StringVar(value=d.get("password", ""))
        self.v_auth = tk.StringVar(value=d.get("auth", "secEnterprise"))
        rows = ((t("cms.host"), self.v_host, False),
                (t("cms.user"), self.v_user, False),
                (t("cms.password"), self.v_pass, True))
        for r, (label, var, secret) in enumerate(rows):
            ttk.Label(form, text=label).grid(row=r, column=0, sticky="w",
                                             pady=3)
            ttk.Entry(form, textvariable=var,
                      show="•" if secret else "").grid(
                row=r, column=1, sticky="ew", padx=(10, 0), pady=3)
        ttk.Label(form, text=t("cms.auth")).grid(row=3, column=0, sticky="w",
                                                 pady=3)
        ttk.Combobox(form, textvariable=self.v_auth, state="readonly",
                     values=("secEnterprise", "secLDAP", "secWinAD",
                             "secSAPR3")).grid(
            row=3, column=1, sticky="w", padx=(10, 0), pady=3)

        self.v_remember = tk.BooleanVar(value=bool(d.get("password")))
        if self._conns:
            simdiki = next((c for c in self._conns
                            if c.get("host") == self.v_host.get()
                            and c.get("user") == self.v_user.get()), None)
            if simdiki is not None:
                self.v_conn.set(conn.label(simdiki))
        ttk.Checkbutton(self, variable=self.v_remember,
                        text=t("conn.remember_pass")).pack(anchor="w", padx=16,
                                                           pady=(6, 0))

        btns = ttk.Frame(self, padding=(16, 8, 16, 4))
        btns.pack(fill="x")
        self.btn_start = ttk.Button(btns, text=t("unidlg.start"),
                                    style="Accent.TButton", command=self._start)
        self.btn_start.pack(side="left")
        ttk.Button(btns, text=t("common.close"),
                   command=self._close).pack(side="right")
        self.pbar = ttk.Progressbar(btns, mode="determinate", length=240)
        self.pbar.pack(side="left", padx=(12, 0))

        log_wrap = ttk.Frame(self, padding=(16, 4, 16, 14))
        log_wrap.pack(fill="both", expand=True)
        self.log = tk.Text(log_wrap, height=10, wrap="none",
                           font=("Consolas", 9), state="disabled")
        sb = ttk.Scrollbar(log_wrap, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        self.log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        self.protocol("WM_DELETE_WINDOW", self._close)

    def _on_conn_pick(self, _e=None):
        """Kayıtlı bağlantı seçilince alanları doldurur; parola oturumdan gelir."""
        from . import connection as conn

        i = self.conn_box.current()
        if i < 0 or i >= len(self._conns):
            return
        c = self._conns[i]
        self.v_host.set(c.get("host", ""))
        self.v_user.set(c.get("user", ""))
        self.v_auth.set(c.get("auth") or "secEnterprise")
        self.v_pass.set(conn.password_for(c))
        self.v_remember.set(conn.has_password(c))
        conn.set_last(c)

    # ------------------------------------------------------------------ log
    def _write(self, msg: str):
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _post(self, msg: str):
        self.after(0, lambda m=msg: self._write(m))

    # ---------------------------------------------------------------- akış
    def _start(self):
        from ..parser import cms_download as cms

        if self._running:
            return
        host, user = self.v_host.get().strip(), self.v_user.get().strip()
        if not host or not user:
            messagebox.showinfo(t("app.title"), t("cms.need_host_user"),
                                parent=self)
            return
        ready, why = cms.universe_environment_status()
        if not ready:
            messagebox.showerror(t("app.title"), why, parent=self)
            return

        targets = self._targets()
        if not targets:
            messagebox.showinfo(t("app.title"), t("unidlg.nothing"), parent=self)
            return

        # Girilen bilgileri kalıcı ayarlara yaz (parola hariç) — bir dahakine
        # tekrar yazılmasın. Parola yalnız kutu işaretliyse oturum belleğinde.
        from . import connection as conn
        c = conn.add(host, user, self.v_auth.get())
        if self.v_remember.get():
            conn.remember_password(self.v_pass.get(), c)
        else:
            conn.forget_password(c)

        self._running, self._cancel = True, False
        self.btn_start.config(state="disabled", text=t("unidlg.running"))
        self.pbar.config(maximum=max(1, len(targets)), value=0)
        pwd, auth = self.v_pass.get(), self.v_auth.get()
        threading.Thread(target=self._work, args=(host, user, pwd, auth, targets),
                         daemon=True).start()

    def _targets(self) -> list:
        """Kapsam seçimine göre okunacak universe listesi."""
        if self.v_scope.get() == "one" and self.selected is not None:
            return [self.selected]
        return list(self.all_universes)

    def _work(self, host, user, pwd, auth, targets):
        from ..parser import biar, cms_download as cms

        try:
            # 1) .unx dosyalarını arşivden diske çıkar (SDK dosya yolu ister)
            tmp = tempfile.mkdtemp(prefix="unxread_")
            paths, order = [], []
            for u in targets:
                if not (u.archive and u.entry):
                    self._post(f"{t('unidlg.skip')}: {u.name}")
                    continue
                try:
                    p = biar.extract_universe(u.archive, u.entry, tmp, u.name)
                    paths.append(p)
                    order.append(u.name)
                except Exception as exc:  # noqa: BLE001
                    self._post(f"{t('unidlg.extract_fail')} {u.name}: {exc}")
            if not paths:
                self.after(0, lambda: self._done(None, t("unidlg.nothing")))
                return
            self._post(f"{len(paths)} {t('unidlg.extracted')} → {tmp}")

            def progress(done, total, name):
                self.after(0, lambda: self.pbar.config(maximum=total,
                                                       value=done))
                self._post(f"[{done}/{total}] {name}")

            res = cms.read_universes(
                cms=host, user=user, password=pwd, auth=auth,
                local_files=paths, progress=progress, log=self._post,
                cancel=lambda: self._cancel)
            # Java tarafı adı dosya adından türetir; gerçek adları geri yaz
            for i, st in enumerate(res.universes):
                if i < len(order):
                    st.name = order[i]
            self.after(0, lambda: self._done(res, res.message))
        except Exception as exc:  # noqa: BLE001
            self.after(0, lambda e=exc: self._done(None, str(e)))

    def _done(self, res, message: str):
        self._running = False
        self.btn_start.config(state="normal", text=t("unidlg.start"))
        self._write("--- " + (message or ""))
        if res is not None and res.ok:
            if self.on_done:
                self.on_done(res)
            messagebox.showinfo(t("app.title"), message, parent=self)
        else:
            messagebox.showerror(t("app.title"), message or t("unidlg.failed"),
                                 parent=self)

    def _close(self):
        self._cancel = True
        self.destroy()

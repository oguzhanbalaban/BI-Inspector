"""CMS bağlantı bilgilerinin tek kaynağı — birden çok kayıtlı bağlantı.

Sunucu (ip:port), kullanıcı ve kimlik doğrulama türü **kalıcı ayarlarda**
(settings.json) bir LİSTE olarak tutulur. Birden çok ortamla (canlı, test,
yedek…) çalışıldığı için tek bir bağlantı yetmiyordu; her biri ayrı kayıt.

Hem CMS indirme sihirbazı hem universe içeriği okuma penceresi buradan okur.
Böylece aynı bilgiler tekrar tekrar girilmez — **yalnızca parola sorulur.**

PAROLA HİÇBİR ZAMAN DİSKE YAZILMAZ. İstenirse yalnızca **çalışan sürecin
belleğinde**, bağlantı başına tutulur; uygulama kapanınca kaybolur.
"""

from __future__ import annotations

from ..parser import cms_download as cms
from ..parser import settings as st

_KEY = "cms_connections"        # [{host, user, auth}, …] — en son kullanılan başta
_LAST = "cms_last"              # son kullanılanın anahtarı

#: Oturum boyunca bellekte tutulan parolalar: anahtar -> parola. Diske yazılmaz.
_session_passwords: dict[str, str] = {}


def key_of(conn: dict) -> str:
    """Bir bağlantıyı benzersiz kılan anahtar."""
    return "|".join([(conn.get("host") or "").strip().lower(),
                     (conn.get("user") or "").strip().lower(),
                     conn.get("auth") or ""])


def label(conn: dict) -> str:
    """Açılır listede görünen etiket."""
    if not conn or not conn.get("host"):
        return ""
    parts = [conn.get("host", ""), conn.get("user", "") or "?"]
    auth = conn.get("auth") or ""
    if auth and auth != cms.AUTH_TYPES[0]:      # secEnterprise varsayılan, yazma
        parts.append(auth)
    return "  ·  ".join(parts)


def list_all() -> list[dict]:
    """Kayıtlı bağlantılar — en son kullanılan başta.

    Eski tekil ayar (`cms_host`/`cms_user`/`cms_auth`) varsa listeye taşınır;
    böylece önceki sürümden gelen kayıt kaybolmaz.
    """
    data = st.load()
    conns = [c for c in (data.get(_KEY) or []) if isinstance(c, dict) and c.get("host")]
    eski = (data.get("cms_host") or "").strip()
    if eski and not any(key_of(c) == key_of({"host": eski,
                                             "user": data.get("cms_user", ""),
                                             "auth": data.get("cms_auth", "")})
                        for c in conns):
        conns.insert(0, {"host": eski,
                         "user": (data.get("cms_user") or "").strip(),
                         "auth": data.get("cms_auth") or cms.AUTH_TYPES[0]})
    return conns


def add(host: str, user: str, auth: str) -> dict:
    """Bağlantıyı kaydeder (varsa günceller) ve en son kullanılan yapar."""
    conn = {"host": (host or "").strip(),
            "user": (user or "").strip(),
            "auth": auth or cms.AUTH_TYPES[0]}
    if not conn["host"]:
        return conn
    k = key_of(conn)
    conns = [c for c in list_all() if key_of(c) != k]
    conns.insert(0, conn)
    _write(conns, k)
    return conn


def remove(conn: dict) -> None:
    k = key_of(conn)
    conns = [c for c in list_all() if key_of(c) != k]
    _session_passwords.pop(k, None)
    _write(conns, key_of(conns[0]) if conns else "")


def _write(conns: list[dict], last_key: str) -> tuple[bool, str]:
    data = st.load()
    data[_KEY] = conns[:20]                 # makul bir üst sınır
    data[_LAST] = last_key
    # Eski tekil alanlar da güncel kalsın (dışarıdan okuyan bir şey olursa)
    if conns:
        data["cms_host"] = conns[0]["host"]
        data["cms_user"] = conns[0]["user"]
        data["cms_auth"] = conns[0]["auth"]
    ok, info = st.save(data)
    if ok:
        st.reload()
    return ok, info


def last() -> dict | None:
    """En son kullanılan bağlantı; hiç yoksa None."""
    conns = list_all()
    if not conns:
        return None
    k = st.get(_LAST)
    return next((c for c in conns if key_of(c) == k), conns[0])


def set_last(conn: dict) -> None:
    if conn and conn.get("host"):
        _write(list_all(), key_of(conn))


# ------------------------------------------------------------------ parola
def remember_password(password: str, conn: dict | None = None) -> None:
    """Parolayı yalnız bu oturumun belleğinde, bağlantı başına tutar."""
    c = conn or last()
    if c and c.get("host"):
        _session_passwords[key_of(c)] = password or ""


def forget_password(conn: dict | None = None) -> None:
    c = conn or last()
    if c:
        _session_passwords.pop(key_of(c), None)


def password_for(conn: dict | None = None) -> str:
    c = conn or last()
    return _session_passwords.get(key_of(c), "") if c else ""


def has_password(conn: dict | None = None) -> bool:
    return bool(password_for(conn))


# --------------------------------------------------- eski API ile uyum
def save(host: str, user: str, auth: str) -> tuple[bool, str]:
    """Geriye uyumlu: bağlantıyı kaydeder."""
    add(host, user, auth)
    return True, st.settings_path()


def load() -> dict:
    """Son kullanılan bağlantı + (varsa) oturum parolası.

    Universe okuma penceresi ve CMS sihirbazı bunu doğrudan kullanır.
    """
    c = last() or {}
    return {
        "host": c.get("host", ""),
        "user": c.get("user", ""),
        "auth": c.get("auth") or cms.AUTH_TYPES[0],
        "password": password_for(c) if c else "",
    }


def is_configured() -> bool:
    c = last()
    return bool(c and c.get("host") and c.get("user"))


def summary() -> str:
    return label(last() or {})

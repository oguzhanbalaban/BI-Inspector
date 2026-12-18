"""`lcm_cli`'ye NE konacağını belirleyen bayraklar — her biri ayrı seçenek.

Neden ayrı bir dosya: aynı bayrak kümesi dört yerde kullanılıyor (LCMBIAR
indirme, göç paketi üretme, doğrudan göç, geri yükleme). Tek bir yerde
dursun ki biri eklendiğinde ötekiler geride kalmasın.

NEDEN AYRI AYRI (17.12.2026 talebi)
-----------------------------------
Eskiden bunlar `SECURITY_FLAGS` adında **tek parça bir demetti**: ya hepsi
açıktı ya hiçbiri. Kullanıcının itirazı haklıydı — gereksiz olanı
istemeyince gerekli olan da eleniyordu. Örneğin hedefte AD kimliği henüz
kurulmamışken kullanıcı/grup taşımak istemeyip klasör yetkilerini taşımak
istemenin yolu yoktu.

DEĞERLER SUNUCUYA SORULDU, EZBERDEN YAZILMADI
---------------------------------------------
17.12.2026, laboratuvar (BI 2025), ``lcm_cli.bat -help`` çıktısı::

    -includeSecurity                    true or false
    -includeComments                    true or false
    -includeApplicationSecurity         true or false
    -includeTopLevelSecurity            true or false
    -includeFederationJobsRelationship  true or false
    -overwriteUserGroupBIPreference     true or false
    -exportDependencies                 true or false
    -selectUser                         all or none or excludeTP or onlyTP
    -selectGroup                        all or none or excludeTP or onlyTP

``TP`` = *third party*, yani kurumsal kimlik sağlayıcısından (AD / LDAP /
SAP) gelen kullanıcı ve gruplar. **`excludeTP` sahadaki `Partial Success`
sorununun doğrudan karşılığıdır:** hedefte AD kimliği kurulu değilken
`all` ile giden AD grupları taşınamıyor ve iş kısmen başarılı bitiyordu.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict

# selectUser / selectGroup için geçerli değerler (sunucudan alındı).
PRINCIPAL_MODES = ("all", "none", "excludeTP", "onlyTP")


def _normalize_mode(value: str) -> str:
    """Geçersiz bir değer `lcm_cli` tarafında sessizce yutulabilir; burada
    kesilir. Tanınmayan değer `all`a düşer (eski davranış)."""
    v = (value or "").strip()
    for m in PRINCIPAL_MODES:
        if v.lower() == m.lower():
            return m
    return "all"


@dataclass
class ContentOptions:
    """Pakete / göçe neyin dâhil olacağı. Her alan tek bir lcm_cli bayrağı.

    Varsayılanlar **eski davranışla birebir aynıdır**: bu sınıf eklenince
    hiç kimsenin göçü değişmesin diye. `federation` ve `group_bi_prefs`
    eskiden hiç yazılmıyordu, bu yüzden varsayılanları kapalı.
    """

    # Bağımlılıklar: universe, bağlantı — ve ÖLÇÜLDÜ: raporun zamanlanmış
    # örnekleri de buradan geliyor (bkz. docs/CMS-GOC.md "--zamanlamasiz
    # zamanlamaları DIŞARIDA BIRAKMAZ"). Kapatmak zamanlamaları da düşürür
    # ama universe ve bağlantıyı da düşürür.
    dependencies: bool = True
    security: bool = True            # nesne düzeyi yetkiler
    # VARSAYILAN KAPALI — ölçüldü (saha, 17.12.2026, 10:22 koşusu):
    # `includeApplicationSecurity=true` hedefteki **29 uygulama nesnesinin**
    # yetkisini kaynaktan yazdı: CMC, BI launch pad, Web Intelligence,
    # Promotion Management, Version Management, information design tool…
    # Sonuç dosyasındaki satır: `Overwritten | Committed security only`.
    # Bu, klasör göçünün istediği bir şey değil; sistem geneli bir ayardır
    # ve hedefte Promotion Management'ı kullanılamaz hâle getirebilir.
    app_security: bool = False       # uygulama (CMC / BI launch pad) yetkileri
    # VARSAYILAN KAPALI — kökten miras alınan yetkileri hedefte değiştirir;
    # kapsamı göçün dışına taşar. İsteyen onay kutusundan açar.
    top_security: bool = False       # üst düzey (kök) yetkiler
    comments: bool = True            # rapor yorumları
    users: str = "all"               # selectUser
    groups: str = "all"              # selectGroup
    # VARSAYILAN ACIK — olculdu (saha, 17.12.2026 10:22): `limitQueryBatchSize`
    # yazilmadiginda lcm_cli sorgu basina 1000 nesnede KESIYOR ve yalniz log'a
    # tek satir dusuyor: "Query 1 returned 1.265 objects, but only the first
    # 1.000 will be added to the promotion job." O kosuda 265 klasor ise HIC
    # girmedi, sonuc dosyasinda izi bile yok, paket "basarili" sayildi.
    # True = tavan KALKIK (properties'e limitQueryBatchSize=false yazilir).
    # `lcm_cli -help` ciktisiyla dogrulandi (17.12.2026, laboratuvar).
    unlimited_batch: bool = True
    # VARSAYILAN ACIK — hedefte AYNI ADLA ama farkli CUID'li bir nesne varsa
    # `Override` yetmez, is FWB 00026 ile duser. Olculdu (saha 10:22,
    # "Report Samples"): "another object with the same name and type already
    # exists under object 'Root Folder' ... Id = 14030". `forceOverride` bu
    # durumda ezer. `lcm_cli -help` ciktisiyla dogrulandi.
    force_override: bool = True
    federation: bool = False         # includeFederationJobsRelationship
    group_bi_prefs: bool = False     # overwriteUserGroupBIPreference

    def __post_init__(self) -> None:
        self.users = _normalize_mode(self.users)
        self.groups = _normalize_mode(self.groups)

    # ------------------------------------------------------------ bayraklar
    def export_lines(self, dependencies: bool | None = None,
                     force_override: bool | None = None) -> list[str]:
        """Dışa aktarma / göç properties satırları.

        `dependencies` verilirse alanın yerine geçer: yalnız-klasör ve iskelet
        paketlerinde bağımlılık İSTEMİYORUZ (amaç yapı ve yetki, içerik
        değil), bunu çağıran yer zorlar.

        `force_override` da aynı şekilde zorlanabilir. ZORLANMALI: kullanıcı
        "üzerine yazma" kutusunu KAPATMIŞSA (`Override=false`) `forceOverride`
        açık kalamaz, yoksa ad çakışmasında yine ezer ve kullanıcının açık
        tercihini deler.
        """
        bagimlilik = self.dependencies if dependencies is None else dependencies
        ez = self.force_override if force_override is None else force_override
        return [
            "exportDependencies=%s" % _b(bagimlilik),
            "includeSecurity=%s" % _b(self.security),
            "includeApplicationSecurity=%s" % _b(self.app_security),
            "includeTopLevelSecurity=%s" % _b(self.top_security),
            "includeComments=%s" % _b(self.comments),
            "selectUser=%s" % self.users,
            "selectGroup=%s" % self.groups,
            "limitQueryBatchSize=%s" % _b(not self.unlimited_batch),
            "forceOverride=%s" % _b(ez),
            "includeFederationJobsRelationship=%s" % _b(self.federation),
            "overwriteUserGroupBIPreference=%s" % _b(self.group_bi_prefs),
        ]

    def import_lines(self, force_override: bool | None = None) -> list[str]:
        """İçe aktarma (promote) properties satırları.

        `exportDependencies` ve `selectUser/Group` **dışa aktarma
        anahtarlarıdır**: pakete neyin KONDUĞUNU belirler. İçe aktarmada
        paketin içinde ne varsa odur; burada yalnız neyin UYGULANACAĞI
        seçilir.
        """
        return [
            "includeSecurity=%s" % _b(self.security),
            "includeApplicationSecurity=%s" % _b(self.app_security),
            "includeTopLevelSecurity=%s" % _b(self.top_security),
            "includeComments=%s" % _b(self.comments),
            "limitQueryBatchSize=%s" % _b(not self.unlimited_batch),
            "forceOverride=%s" % _b(self.force_override
                                    if force_override is None
                                    else force_override),
            "includeFederationJobsRelationship=%s" % _b(self.federation),
            "overwriteUserGroupBIPreference=%s" % _b(self.group_bi_prefs),
        ]

    # ------------------------------------------------------------ yardımcı
    def summary(self) -> str:
        """Rapora ve iş kaydına yazılacak tek satırlık özet.

        Varsayılandan SAPMALAR yazılır: iş kaydında "ne kapattım" sorusunun
        cevabı dursun ki altı ay sonra pakete neden yetki girmediği
        tartışılmasın.
        """
        v = ContentOptions()
        ad = {"dependencies": "bağımlılıklar", "security": "yetkiler",
              "app_security": "uygulama yetkileri",
              "top_security": "üst düzey yetkiler", "comments": "yorumlar",
              "unlimited_batch": "1000 nesne sınırı kalkık",
              "force_override": "ad çakışmasında ez",
              "federation": "federation ilişkileri",
              "group_bi_prefs": "grup BI tercihleri"}
        parca = []
        for alan, etiket in ad.items():
            simdi, baz = getattr(self, alan), getattr(v, alan)
            if simdi != baz:
                parca.append(("+" if simdi else "-") + etiket)
        if self.users != v.users:
            parca.append("kullanıcılar=%s" % self.users)
        if self.groups != v.groups:
            parca.append("gruplar=%s" % self.groups)
        # "tümü" DEME: varsayılan artık her şey açık değil. Uygulama ve
        # üst düzey yetkiler kapalı geliyor (saha 17.12.2026); iş kaydını
        # okuyan kişi bunu görmeli.
        return ", ".join(parca) if parca else (
            "varsayılan (uygulama ve üst düzey yetkiler HARİÇ)")

    def as_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, veri: dict | None) -> "ContentOptions":
        if not veri:
            return cls()
        bilinen = {k: v for k, v in veri.items()
                   if k in cls.__dataclass_fields__}
        return cls(**bilinen)


def _b(deger: bool) -> str:
    return "true" if deger else "false"

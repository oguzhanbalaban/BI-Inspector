/*
 * UniverseReader — SAP BO universe'lerinin tablo/kolon ve nesne→SQL eşlemesini okur.
 *
 * Semantic Layer Java SDK (authoring) kullanır. Universe içeriği (.dfx/.blx)
 * CMS anahtarıyla şifrelendiği için LCMBIAR'dan çıkarılan .unx tek başına
 * açılamaz; bu yüzden CANLI CMS OTURUMU gerekir. retrieveUniverse() universe'ü
 * CMS'ten çeker ve yerel geçici klasöre ŞİFRESİ ÇÖZÜLMÜŞ olarak yazar; sonrasında
 * LocalResourceService ile okunur.
 *
 * Doğrulanmış API (javap ile SDK jar'larından çıkarıldı):
 *   SlContext.create()
 *   ctx.getService(CmsSessionService.class).setSession(IEnterpriseSession)
 *   String CmsResourceService.retrieveUniverse(String cmsPath, String destFolder, boolean overwrite)
 *   SlResource LocalResourceService.load(String path)
 *   List<Table> DataFoundation.getTables();  List<Column> Table.getColumns()
 *   SQLDataType Column.getDataType()
 *   RootFolder BusinessLayer.getRootFolder();  List<BlItem> BlContainer.getChildren()
 *   String BusinessObject.getSelect() / getWhere();  DataType BusinessObject.getDataType()
 *   ProjectionFunction Measure.getProjectionFunction()
 *
 * Yapılandırma STDIN'den (parola işlem listesinde görünmesin):
 *     cms=sunucu:6400
 *     user=kullanici
 *     password=***
 *     auth=secEnterprise
 *     outfile=C:/hedef/universe_yapisi.json
 *     universes=/Universes/<Klasor>/A.unx|/Universes/<Klasor>/B.unx  (boş = tümü)
 *     mode=read            (veya: list -> yalnız universe listesini yazar)
 *
 * STDOUT olay satırları:
 *     INFO <mesaj> | UNIVERSE <cmsPath> | TOTAL <n>
 *     PROGRESS <biten> <toplam> <ad> | ERROR <mesaj> | DONE <okunan> <hatalı>
 */

import com.crystaldecisions.sdk.framework.CrystalEnterprise;
import com.crystaldecisions.sdk.framework.IEnterpriseSession;
import com.crystaldecisions.sdk.framework.ISessionMgr;
import com.crystaldecisions.sdk.occa.infostore.IInfoObject;
import com.crystaldecisions.sdk.occa.infostore.IInfoObjects;
import com.crystaldecisions.sdk.occa.infostore.IInfoStore;

import com.sap.sl.sdk.authoring.businesslayer.BlContainer;
import com.sap.sl.sdk.authoring.businesslayer.BlItem;
import com.sap.sl.sdk.authoring.businesslayer.BusinessLayer;
import com.sap.sl.sdk.authoring.businesslayer.BusinessObject;
import com.sap.sl.sdk.authoring.businesslayer.AggregateIncompatibility;
import com.sap.sl.sdk.authoring.businesslayer.Dimension;
import com.sap.sl.sdk.authoring.businesslayer.Filter;
import com.sap.sl.sdk.authoring.businesslayer.Measure;
import com.sap.sl.sdk.authoring.businesslayer.NavigationPath;
import com.sap.sl.sdk.authoring.businesslayer.RelationalBusinessLayer;
import com.sap.sl.sdk.authoring.cms.CmsResourceService;
import com.sap.sl.sdk.authoring.commons.Nameable;
import com.sap.sl.sdk.authoring.commons.SlResource;
import com.sap.sl.sdk.authoring.datafoundation.CalculatedColumn;
import com.sap.sl.sdk.authoring.datafoundation.Column;
import com.sap.sl.sdk.authoring.datafoundation.DataFoundation;
import com.sap.sl.sdk.authoring.datafoundation.DataFoundationView;
import com.sap.sl.sdk.authoring.datafoundation.TableView;
import com.sap.sl.sdk.authoring.datafoundation.AliasTable;
import com.sap.sl.sdk.authoring.datafoundation.Context;
import com.sap.sl.sdk.authoring.datafoundation.DatabaseTable;
import com.sap.sl.sdk.authoring.datafoundation.DerivedTable;
import com.sap.sl.sdk.authoring.datafoundation.Join;
import com.sap.sl.sdk.authoring.datafoundation.PrimaryKey;
import com.sap.sl.sdk.authoring.datafoundation.SQLJoin;
import com.sap.sl.sdk.authoring.datafoundation.Table;
import com.sap.sl.sdk.authoring.local.LocalResourceService;
import com.sap.sl.sdk.framework.SlContext;
import com.sap.sl.sdk.framework.cms.CmsSessionService;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.*;

public class UniverseReader {

    private static final int PAGE = 500;
    /** SL SDK repository yollarinin kokü (SLS 10006). */
    private static final String UNIVERSES_ROOT = "Universes";
    private static PrintStream out;

    /** Business layer nesnesi (dimension/measure/attribute/filter). */
    private static class ObjInfo {
        String folder = "", name = "", kind = "", select = "", where = "",
               dataType = "", projection = "";
        // --- IDT'de girilen ama daha önce okunmayan alanlar ---
        String description = "", state = "", identifier = "", accessLevel = "",
               lov = "", technical = "", mapping = "", lineage = "";
        boolean inResults = true, inConditions = true, inSort = true;
        boolean geo = false, highPrecision = false;
        boolean mandatory = false, onUniverse = false, onLov = false;
    }

    /** Universe düzeyinde tanımlı istem (prompt) / parametre. */
    private static class ParamInfo {
        String name = "", description = "", promptText = "", dataType = "",
               promptHint = "";
        boolean hidden = false, prompted = false, multiValue = false,
                keepLast = false, indexAware = false, listOnly = false;
    }

    /** Değer listesi (LOV). */
    private static class LovInfo {
        String name = "", description = "", kind = "";
        boolean hidden = false;
    }

    /** Gezinme yolu (özel hiyerarşi). */
    private static class NavInfo {
        String name = "", description = "";
        List<String> dimensions = new ArrayList<String>();
    }

    /** Toplama uyumsuzluğu: bir tablo ile bağdaşmayan nesneler. */
    private static class AggInfo {
        String table = "";
        List<String> objects = new ArrayList<String>();
    }

    /** Data foundation tablosu — diyagram kutusu. */
    private static class TableInfo {
        String name = "", kind = "", owner = "", qualifier = "",
               description = "", expression = "", aliasOf = "";
        /** Kolon/PK bilgisi alias'in kaynak tablosundan devralindi mi? */
        boolean inherited = false;
        List<String> primaryKey = new ArrayList<String>();
        List<ColInfo> columns = new ArrayList<ColInfo>();
    }

    /** Tablo kolonu ve kısıtları. */
    private static class ColInfo {
        String name = "", dataType = "", expression = "";
        boolean nullable = true, signed = false, visible = true, primaryKey = false;
        boolean calculated = false;
    }

    /** İki tablo arasındaki join — diyagram kenarı. */
    private static class JoinInfo {
        String id = "", left = "", right = "", expression = "",
               cardinality = "", outerType = "";
        boolean shortcut = false;
    }

    /** Data foundation görünümündeki bir tablo — IDT'deki KONUMUYLA.
     *
     *  TableView.getX()/getY()/getWidth() IDT'de kullanıcının tabloyu
     *  bıraktığı yeri saklar; böylece diyagramı tahmin etmeden birebir
     *  aynı yerleşimle çizebiliyoruz.
     */
    private static class TableViewInfo {
        String table = "", state = "";
        int x = 0, y = 0, width = 0;
    }

    /** Data foundation görünümü (master view ya da adlandırılmış görünüm). */
    private static class DfViewInfo {
        String name = "", description = "";
        boolean master = false;
        List<TableViewInfo> tables = new ArrayList<TableViewInfo>();
    }

    /** Context — bir data foundation içindeki ayrı yıldız şeması. */
    private static class ContextInfo {
        String name = "", description = "";
        List<String> joins = new ArrayList<String>();
    }

    /** Bir universe'ün okunmuş yapısı. */
    private static class UniInfo {
        String cmsPath = "", name = "", dataFoundation = "", error = "";
        /** "local" = arsivden cikan .unx okundu, "cms" = CMS'ten cekildi. */
        String source = "local";
        List<ObjInfo> objects = new ArrayList<ObjInfo>();
        // tablo adı -> kolonlar ("KOLON:tip")
        LinkedHashMap<String, List<String>> tables = new LinkedHashMap<String, List<String>>();
        // Şema diyagramı için zengin biçim (yukarıdaki 'tables' geriye uyum içindir)
        List<TableInfo> tableInfos = new ArrayList<TableInfo>();
        List<JoinInfo> joins = new ArrayList<JoinInfo>();
        List<ContextInfo> contexts = new ArrayList<ContextInfo>();
        List<DfViewInfo> dfViews = new ArrayList<DfViewInfo>();
        // data foundation ayarları
        boolean cartesian = false, multiSql = false, neutralJoins = false;
        // --- universe düzeyi ayarlar ve nesneler ---
        String blDescription = "";
        boolean sizeLimited = false, timeLimited = false,
                subqueries = true, combinedQueries = true, masterViewHidden = false;
        long sizeLimit = 0, timeLimit = 0;
        List<ParamInfo> parameters = new ArrayList<ParamInfo>();
        List<LovInfo> lovs = new ArrayList<LovInfo>();
        List<NavInfo> navPaths = new ArrayList<NavInfo>();
        List<AggInfo> aggregates = new ArrayList<AggInfo>();
        List<String> views = new ArrayList<String>();
    }

    public static void main(String[] args) {
        try {
            out = new PrintStream(new FileOutputStream(java.io.FileDescriptor.out), true, "UTF-8");
        } catch (java.io.UnsupportedEncodingException e) {
            out = System.out;
        }
        IEnterpriseSession session = null;
        SlContext ctx = null;
        File tempDir = null;
        try {
            Map<String, String> cfg = readConfig();
            String cms = req(cfg, "cms");
            String user = req(cfg, "user");
            String pass = cfg.containsKey("password") ? cfg.get("password") : "";
            String auth = get(cfg, "auth", "secEnterprise");
            String mode = get(cfg, "mode", "read").toLowerCase();
            String outFile = get(cfg, "outfile", "");
            List<String> wanted = splitPipe(get(cfg, "universes", ""));
            List<String> localFiles = splitPipe(get(cfg, "localfiles", ""));

            if (mode.equals("local"))
                out.println("INFO Yerel kip: " + localFiles.size() + " .unx dosyasi okunacak.");
            out.println("INFO CMS'e baglaniliyor: " + cms + " (" + auth + ")");
            ISessionMgr sm = CrystalEnterprise.getSessionMgr();
            session = sm.logon(user, pass, cms, auth);
            IInfoStore store = (IInfoStore) session.getService("InfoStore");
            out.println("INFO Baglanti basarili.");

            // 1) CMS'teki universe'leri bul (tam yol: klasör zinciri + ad)
            //    LOCAL KIPTE DE gerekli: yerel .unx acilamazsa ayni universe'u
            //    CMS'ten cekmeye (retrieveUniverse) geri duselim diye.
            List<String[]> universes = new ArrayList<String[]>();
            Map<Integer, String> fname = new HashMap<Integer, String>();
            Map<Integer, Integer> fparent = new HashMap<Integer, Integer>();
            loadFolders(store, fname, fparent);
            universes = loadUniverses(store, fname, fparent); // {cmsPath, name}
            out.println("INFO " + universes.size() + " universe bulundu.");

            // Ad -> CMS yolu (yedek yol icin). Ad benzersiz degilse ilki kalir.
            Map<String, String> pathByName = new HashMap<String, String>();
            for (String[] u : universes) {
                String key = baseName(u[1]).toLowerCase();
                if (!pathByName.containsKey(key)) pathByName.put(key, u[0]);
            }

            if (mode.equals("list")) {
                for (String[] u : universes) out.println("UNIVERSE " + u[0]);
                out.println("DONE 0 0");
                return;
            }

            // İstenen alt küme (local modda: yerel dosya yolları)
            List<String[]> targets = new ArrayList<String[]>();
            if (mode.equals("local")) {
                for (String f : localFiles) {
                    String n = new File(f).getName();
                    int dot = n.lastIndexOf('.');
                    targets.add(new String[]{f, dot > 0 ? n.substring(0, dot) : n});
                }
            } else if (wanted.isEmpty()) {
                targets.addAll(universes);
            } else {
                for (String[] u : universes)
                    if (wanted.contains(u[0])) targets.add(u);
            }
            out.println("TOTAL " + targets.size());

            // 2) Semantic Layer bağlamı — CMS oturumunu devret
            ctx = SlContext.create();
            ctx.getService(CmsSessionService.class).setSession(session);
            CmsResourceService cmsRes = ctx.getService(CmsResourceService.class);
            LocalResourceService local = ctx.getService(LocalResourceService.class);

            tempDir = Files.createTempDirectory("unxread_").toFile();
            out.println("INFO Gecici klasor: " + tempDir.getAbsolutePath());

            List<UniInfo> results = new ArrayList<UniInfo>();
            int done = 0, ok = 0, failed = 0;
            for (String[] u : targets) {
                UniInfo info = new UniInfo();
                info.cmsPath = u[0];
                info.name = u[1];
                try {
                    if (mode.equals("local")) {
                        // Once yerel .unx: yeniden indirmeye gerek kalmaz.
                        // Basarisiz olursa AYNI universe'u CMS'ten cek —
                        // retrieveUniverse() SDK'nin desteklenen yolu ve
                        // sifreyi kendisi cozer.
                        try {
                            readLocal(local, info, u[0], tempDir.getAbsolutePath());
                        } catch (Throwable localErr) {
                            String why = oneLine(rootMessage(localErr));
                            String cmsPath = pathByName.get(baseName(u[1]).toLowerCase());
                            if (cmsPath == null) {
                                out.println("ERROR " + oneLine(info.name)
                                        + ": yerel okuma basarisiz (" + why
                                        + ") ve bu universe CMS'te bulunamadi.");
                                throw localErr;
                            }
                            out.println("INFO " + oneLine(info.name)
                                    + ": yerel okuma basarisiz (" + why
                                    + ") -> CMS'ten cekiliyor: " + cmsPath);
                            info.cmsPath = cmsPath;
                            info.source = "cms";
                            readUniverse(cmsRes, local, info, tempDir.getAbsolutePath());
                        }
                    } else {
                        readUniverse(cmsRes, local, info, tempDir.getAbsolutePath());
                    }
                    ok++;
                } catch (Throwable t) {
                    failed++;
                    info.error = oneLine(rootMessage(t));
                    out.println("ERROR " + oneLine(info.name) + ": " + info.error);
                    // Tam neden zinciri: SLS 22000 gibi ust seviye mesajlar
                    // asil sebebi gizliyor (ornegin SLS 11002 = CMS oturumu yok).
                    for (String line : causeChain(t)) out.println("INFO    " + line);
                }
                results.add(info);
                out.println("PROGRESS " + (++done) + " " + targets.size() + " " + oneLine(info.name));
            }

            if (!outFile.isEmpty()) writeJson(results, outFile);
            out.println("DONE " + ok + " " + failed);

        } catch (Throwable t) {
            out.println("ERROR " + oneLine(String.valueOf(t.getMessage())));
            t.printStackTrace(System.err);
            System.exit(2);
        } finally {
            if (tempDir != null) deleteTree(tempDir);
            if (session != null) try { session.logoff(); } catch (Exception ignore) {}
        }
        System.exit(0);
    }

    // ---- Tek bir universe'ü oku -----------------------------------------

    private static void readUniverse(CmsResourceService cmsRes, LocalResourceService local,
                                     UniInfo info, String tempFolder) throws Exception {
        // CMS'ten çek — ŞİFRE BURADA ÇÖZÜLÜR; dönen değer yerel .blx yoludur
        String blxPath = cmsRes.retrieveUniverse(info.cmsPath, tempFolder, true);
        if (blxPath == null || blxPath.isEmpty())
            throw new IllegalStateException("retrieveUniverse bos yol dondurdu");

        readFromBlx(local, info, blxPath);
    }

    /** Yerel bir .unx / .blx dosyasindan okur.
     *  .unx sifreli olsa da CMS oturumu ayarliysa SDK anahtari CMS'ten alir. */
    private static void readLocal(LocalResourceService local, UniInfo info,
                                  String path, String tempFolder) throws Exception {
        File f = new File(path);
        if (!f.exists()) throw new java.io.FileNotFoundException(path);
        String blxPath = path;
        if (path.toLowerCase().endsWith(".unx")) {
            File dir = new File(tempFolder, "u" + System.nanoTime());
            if (!dir.mkdirs()) throw new java.io.IOException("gecici klasor acilamadi");
            blxPath = unzipUnx(f, dir);
            if (blxPath == null)
                throw new IllegalStateException(".unx icinde .blx bulunamadi");
        }
        readFromBlx(local, info, blxPath);
    }

    /** .unx (ZIP) icerigini klasore acar, .blx yolunu dondurur. */
    static String unzipUnx(File unx, File dir) throws Exception {   // test edilebilir
        String blx = null;
        java.util.zip.ZipFile zf = new java.util.zip.ZipFile(unx);
        try {
            Enumeration<? extends java.util.zip.ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                java.util.zip.ZipEntry ze = en.nextElement();
                if (ze.isDirectory()) continue;
                String base = new File(ze.getName().replace('\\', '/')).getName();
                File target = new File(dir, base);
                java.io.InputStream in = zf.getInputStream(ze);
                java.io.OutputStream os = new FileOutputStream(target);
                try {
                    byte[] buf = new byte[8192];
                    int n;
                    while ((n = in.read(buf)) > 0) os.write(buf, 0, n);
                } finally { os.close(); in.close(); }
                if (base.toLowerCase().endsWith(".blx")) blx = target.getAbsolutePath();
            }
        } finally { zf.close(); }
        return blx;
    }

    /** Cozulmus .blx dosyasindan nesneleri ve tablolari toplar. */
    private static void readFromBlx(LocalResourceService local, UniInfo info,
                                    String blxPath) throws Exception {
        SlResource res = local.load(blxPath);
        if (!(res instanceof BusinessLayer))
            throw new IllegalStateException("beklenen BusinessLayer degil: "
                    + res.getClass().getName());
        BusinessLayer bl = (BusinessLayer) res;

        // Business layer: nesne ağacını dolaş (nesne → SELECT ifadesi)
        collect(bl.getRootFolder(), "", info.objects);
        readBusinessLayerMeta(bl, info);

        // Data foundation: tablolar ve kolonlar
        String dfxPath = null;
        if (bl instanceof RelationalBusinessLayer)
            dfxPath = ((RelationalBusinessLayer) bl).getDataFoundationPath();
        if (dfxPath != null && !dfxPath.isEmpty()) {
            info.dataFoundation = new File(dfxPath).getName();
            File dfx = new File(dfxPath);
            if (!dfx.isAbsolute()) dfx = new File(new File(blxPath).getParent(), dfxPath);
            if (dfx.exists()) {
                SlResource dres = local.load(dfx.getAbsolutePath());
                if (dres instanceof DataFoundation) {
                    readDataFoundation((DataFoundation) dres, info);
                    try { local.close(dres); } catch (Exception ignore) {}
                }
            }
        }
        try { local.close(res); } catch (Exception ignore) {}
    }

    /** Data foundation: tablolar, kolonlar, birincil anahtarlar, join'ler, context'ler.
     *
     *  Şema diyagramı için gereken HER ŞEY burada toplanır:
     *   - tablo türü (database / derived / alias / federated), owner.qualifier
     *   - kolon: veri tipi, nullable, signed, visible, birincil anahtar mı
     *   - join: sol/sağ tablo, ifade, kardinalite (1-N vb.), outer tür, shortcut
     *   - context: hangi join'leri kapsıyor (yıldız şemaları bunlarla ayrılır)
     */
    private static void readDataFoundation(DataFoundation df, UniInfo info) {
        // Tablo nesnesi -> ad (join'lerde aynı adı kullanabilmek için)
        Map<Object, String> tname = new java.util.IdentityHashMap<Object, String>();

        for (Table tbl : df.getTables()) {
            String name = nameOf(tbl);
            tname.put(tbl, name);

            TableInfo ti = new TableInfo();
            ti.name = name;
            ti.description = nz(safeDesc(tbl));

            // Birincil anahtar kolonları (yalnız DatabaseTable'da bulunur)
            java.util.Set<String> pk = new java.util.LinkedHashSet<String>();
            Table colSource = tbl;      // alias ise kaynak tabloya kayar
            if (tbl instanceof DatabaseTable) {
                DatabaseTable dt = (DatabaseTable) tbl;
                ti.kind = "database";
                try { ti.owner = nz(dt.getOwner()); } catch (Throwable ignore) {}
                try { ti.qualifier = nz(dt.getQualifier()); } catch (Throwable ignore) {}
                try {
                    PrimaryKey k = dt.getPrimaryKey();
                    if (k != null)
                        for (Column c : k.getColumns()) pk.add(nameOf(c));
                } catch (Throwable ignore) {}
            } else if (tbl instanceof DerivedTable) {
                ti.kind = "derived";
                try { ti.expression = oneLine(nz(((DerivedTable) tbl).getExpression())); }
                catch (Throwable ignore) {}
            } else if (tbl instanceof AliasTable) {
                // ALIAS: SDK'da alias tablonun KENDİ kolonu/PK'si yoktur; hepsi
                // kaynak tabloda durur (AliasTable arayüzü yalnız
                // getAliasedTable() ekler). Devralmazsak IDT'de dolu görünen
                // tablo uygulamada bomboş çıkıyordu.
                ti.kind = "alias";
                Table src = null;
                try { src = ((AliasTable) tbl).getAliasedTable(); }
                catch (Throwable ignore) {}
                if (src != null) ti.aliasOf = nameOf(src);

                Table base = src;             // alias zinciri: alias -> alias -> tablo
                for (int g = 0; g < 8 && base instanceof AliasTable; g++) {
                    Table nx = null;
                    try { nx = ((AliasTable) base).getAliasedTable(); }
                    catch (Throwable ignore) {}
                    if (nx == null) break;
                    base = nx;
                }
                if (base instanceof DatabaseTable) {
                    DatabaseTable bt = (DatabaseTable) base;
                    try { ti.owner = nz(bt.getOwner()); } catch (Throwable ignore) {}
                    try { ti.qualifier = nz(bt.getQualifier()); }
                    catch (Throwable ignore) {}
                    try {
                        PrimaryKey k = bt.getPrimaryKey();
                        if (k != null)
                            for (Column c : k.getColumns()) pk.add(nameOf(c));
                    } catch (Throwable ignore) {}
                } else if (base instanceof DerivedTable) {
                    try {
                        ti.expression =
                            oneLine(nz(((DerivedTable) base).getExpression()));
                    } catch (Throwable ignore) {}
                }
                if (base != null) {
                    if (ti.description.isEmpty()) ti.description = nz(safeDesc(base));
                    List<Column> own = null;
                    try { own = tbl.getColumns(); } catch (Throwable ignore) {}
                    if (own == null || own.isEmpty()) {
                        colSource = base;      // kolonlar kaynak tablodan okunur
                        ti.inherited = true;
                    }
                }
            } else {
                ti.kind = simpleKind(tbl).toLowerCase();
            }
            ti.primaryKey.addAll(pk);

            List<String> flat = new ArrayList<String>();   // eski biçim (geriye uyum)
            for (Column c : colSource.getColumns()) {
                ColInfo ci = new ColInfo();
                ci.name = nameOf(c);
                try { if (c.getDataType() != null) ci.dataType = String.valueOf(c.getDataType()); }
                catch (Throwable ignore) {}
                try { ci.nullable = c.isNullable(); } catch (Throwable ignore) {}
                try { ci.signed = c.isSigned(); } catch (Throwable ignore) {}
                try { ci.visible = c.isVisible(); } catch (Throwable ignore) {}
                ci.primaryKey = pk.contains(ci.name);
                if (c instanceof CalculatedColumn) {
                    ci.calculated = true;
                    try { ci.expression = oneLine(nz(((CalculatedColumn) c).getExpression())); }
                    catch (Throwable ignore) {}
                }
                ti.columns.add(ci);
                flat.add(ci.name + (ci.dataType.isEmpty() ? "" : ":" + ci.dataType));
            }
            info.tables.put(name, flat);
            info.tableInfos.add(ti);
        }

        // Join'ler — diyagramın kenarları
        try {
            for (Join j : df.getJoins()) {
                if (!(j instanceof SQLJoin)) continue;
                SQLJoin sj = (SQLJoin) j;
                JoinInfo ji = new JoinInfo();
                try {
                    Table lt = sj.getLeftTable(), rt = sj.getRightTable();
                    ji.left = lt == null ? "" : nameOf(lt);
                    ji.right = rt == null ? "" : nameOf(rt);
                } catch (Throwable ignore) {}
                try { ji.expression = oneLine(nz(sj.getExpression())); } catch (Throwable ignore) {}
                try { if (sj.getCardinality() != null)
                          ji.cardinality = String.valueOf(sj.getCardinality()); }
                catch (Throwable ignore) {}
                try { if (sj.getOuterType() != null)
                          ji.outerType = String.valueOf(sj.getOuterType()); }
                catch (Throwable ignore) {}
                try { ji.shortcut = sj.isShortcut(); } catch (Throwable ignore) {}
                ji.id = identityOf(j);
                if (!ji.left.isEmpty() && !ji.right.isEmpty()) info.joins.add(ji);
            }
        } catch (Throwable ignore) {}

        // Data foundation ayarları
        try { info.cartesian = df.isCartesianProductAllowed(); } catch (Throwable ignore) {}
        try { info.multiSql = df.isMultipleSqlStatementsAllowed(); }
        catch (Throwable ignore) {}
        try { info.neutralJoins = df.isAllowNeutralJoins(); } catch (Throwable ignore) {}

        // Görünümler: önce master view, sonra adlandırılmış görünümler.
        // Her görünüm KENDİ tablo alt kümesini ve IDT konumlarını taşır.
        try {
            DataFoundationView mv = df.getMasterView();
            if (mv != null) {
                DfViewInfo vi = readView(mv, tname);
                vi.master = true;
                if (vi.name.isEmpty()) vi.name = "Master";
                info.dfViews.add(vi);
            }
        } catch (Throwable ignore) {}
        try {
            for (DataFoundationView v : df.getDataFoundationViews()) {
                DfViewInfo vi = readView(v, tname);
                if (!vi.master) info.dfViews.add(vi);
            }
        } catch (Throwable ignore) {}

        // Context'ler — bir data foundation'da birden çok yıldız şeması olabilir
        try {
            for (Context ctx : df.getContexts()) {
                ContextInfo ci = new ContextInfo();
                ci.name = nameOf(ctx);
                try { ci.description = nz(safeDesc(ctx)); } catch (Throwable ignore) {}
                try {
                    for (Join j : ctx.getIncludedJoins()) ci.joins.add(identityOf(j));
                } catch (Throwable ignore) {}
                info.contexts.add(ci);
            }
        } catch (Throwable ignore) {}
    }

    /** Bir görünümün tablolarını ve IDT konumlarını okur. */
    private static DfViewInfo readView(DataFoundationView v, Map<Object, String> tname) {
        DfViewInfo vi = new DfViewInfo();
        vi.name = nameOf(v);
        vi.description = oneLine(nz(safeDesc(v)));
        try {
            for (TableView tv : v.getTableViews()) {
                TableViewInfo ti = new TableViewInfo();
                try {
                    Table t = tv.getTable();
                    if (t != null) {
                        String ad = tname.get(t);
                        ti.table = ad != null ? ad : nameOf(t);
                    }
                } catch (Throwable ignore) {}
                try { ti.x = tv.getX(); } catch (Throwable ignore) {}
                try { ti.y = tv.getY(); } catch (Throwable ignore) {}
                try { ti.width = tv.getWidth(); } catch (Throwable ignore) {}
                try { if (tv.getTableState() != null)
                          ti.state = String.valueOf(tv.getTableState()); }
                catch (Throwable ignore) {}
                if (!ti.table.isEmpty()) vi.tables.add(ti);
            }
        } catch (Throwable ignore) {}
        return vi;
    }

    private static String safeDesc(Object o) {
        try {
            java.lang.reflect.Method m = o.getClass().getMethod("getDescription");
            Object v = m.invoke(o);
            return v == null ? "" : String.valueOf(v);
        } catch (Throwable t) {
            return "";
        }
    }

    /** Join kimliği — context'lerdeki join'leri eşleştirmek için. */
    private static String identityOf(Object o) {
        try {
            java.lang.reflect.Method m = o.getClass().getMethod("getIdentifier");
            Object v = m.invoke(o);
            if (v != null) return String.valueOf(v);
        } catch (Throwable ignore) {}
        return "obj" + System.identityHashCode(o);
    }

    /** Universe düzeyi ayarlar: sorgu sınırları, istemler, LOV'lar, hiyerarşiler.
     *
     *  Bunlar IDT'de "Business Layer Properties" ve ağacın kökünde tanımlanır;
     *  nesne listesinde görünmedikleri için önceden hiç okunmuyorlardı.
     */
    private static void readBusinessLayerMeta(BusinessLayer bl, UniInfo info) {
        info.blDescription = oneLine(nz(safeDesc(bl)));
        try { info.sizeLimited = bl.isResultSetSizeLimited(); } catch (Throwable ignore) {}
        try { info.sizeLimit = bl.getResultSetSizeLimit(); } catch (Throwable ignore) {}
        try { info.timeLimited = bl.isQueryExecutionTimeLimited(); } catch (Throwable ignore) {}
        try { info.timeLimit = bl.getQueryExecutionTimeLimit(); } catch (Throwable ignore) {}
        try { info.subqueries = bl.isUseOfSubqueriesAllowed(); } catch (Throwable ignore) {}
        try { info.combinedQueries = bl.isUseOfCombinedQueriesAllowed(); }
        catch (Throwable ignore) {}
        try { info.masterViewHidden = bl.isMasterViewHidden(); } catch (Throwable ignore) {}

        try {
            for (Object v : bl.getBusinessLayerViews()) info.views.add(nameOf(v));
        } catch (Throwable ignore) {}

        try {
            for (Object p : bl.getParameters()) {
                ParamInfo pi = new ParamInfo();
                pi.name = nameOf(p);
                pi.description = oneLine(nz(safeDesc(p)));
                pi.hidden = boolOf(p, "isHidden");
                pi.prompted = boolOf(p, "isUserPrompted");
                pi.multiValue = boolOf(p, "isMultipleValuesAllowed");
                pi.keepLast = boolOf(p, "isKeepLastValuesEnabled");
                pi.indexAware = boolOf(p, "isIndexAwarePrompt");
                pi.listOnly = boolOf(p, "isSelectedOnlyFromList");
                pi.promptText = oneLine(strOf(p, "getPromptText"));
                pi.promptHint = oneLine(strOf(p, "getPromptHint"));
                pi.dataType = strOf(p, "getDataType");
                info.parameters.add(pi);
            }
        } catch (Throwable ignore) {}

        try {
            for (Object l : bl.getLovs()) {
                LovInfo li = new LovInfo();
                li.name = nameOf(l);
                li.description = oneLine(nz(safeDesc(l)));
                li.hidden = boolOf(l, "isHidden");
                li.kind = simpleKind(l);
                info.lovs.add(li);
            }
        } catch (Throwable ignore) {}

        // Gezinme yolları (özel hiyerarşiler) kökün altında NavigationPath olarak durur
        try {
            collectNavPaths(bl.getRootFolder(), info);
        } catch (Throwable ignore) {}

        if (bl instanceof RelationalBusinessLayer) {
            try {
                for (AggregateIncompatibility a
                        : ((RelationalBusinessLayer) bl).getAggregateIncompatibilities()) {
                    AggInfo ai = new AggInfo();
                    ai.table = nz(a.getTableName());
                    for (BlItem it : a.getIncompatibleObjects()) ai.objects.add(nameOf(it));
                    info.aggregates.add(ai);
                }
            } catch (Throwable ignore) {}
        }
    }

    private static void collectNavPaths(BlItem item, UniInfo info) {
        if (item == null) return;
        if (item instanceof NavigationPath) {
            NavigationPath np = (NavigationPath) item;
            NavInfo ni = new NavInfo();
            ni.name = nameOf(np);
            ni.description = oneLine(nz(safeDesc(np)));
            try {
                for (Object d : np.getDimensions()) ni.dimensions.add(nameOf(d));
            } catch (Throwable ignore) {}
            info.navPaths.add(ni);
        }
        if (item instanceof BlContainer)
            for (BlItem c : ((BlContainer) item).getChildren()) collectNavPaths(c, info);
    }

    /** Yansımayla boolean getter — SDK sürümü desteklemezse false. */
    private static boolean boolOf(Object o, String metot) {
        try {
            Object v = o.getClass().getMethod(metot).invoke(o);
            return Boolean.TRUE.equals(v);
        } catch (Throwable t) {
            return false;
        }
    }

    /** Yansımayla String getter — yoksa boş. */
    private static String strOf(Object o, String metot) {
        try {
            Object v = o.getClass().getMethod(metot).invoke(o);
            return v == null ? "" : String.valueOf(v);
        } catch (Throwable t) {
            return "";
        }
    }

    /** Business layer ağacını dolaşır; her BusinessObject için SELECT'i toplar. */
    private static void collect(BlItem item, String path, List<ObjInfo> outList) {
        if (item == null) return;
        String name = nameOf(item);

        if (item instanceof BusinessObject) {
            BusinessObject bo = (BusinessObject) item;
            ObjInfo o = new ObjInfo();
            o.folder = path;
            o.name = name;
            o.kind = simpleKind(item);
            try { if (item.getState() != null) o.state = String.valueOf(item.getState()); }
            catch (Throwable ignore) {}
            o.select = nz(safeSelect(bo));
            o.where = nz(safeWhere(bo));
            try { if (bo.getDataType() != null) o.dataType = String.valueOf(bo.getDataType()); }
            catch (Throwable ignore) {}

            // IDT'de girilen ama önceden okunmayan alanlar. Her biri ayrı
            // try içinde: SDK sürümü bir getter'ı desteklemezse gerisi düşmesin.
            o.description = oneLine(nz(safeDesc(item)));
            o.identifier = identityOf(item);
            try { if (bo.getAccessLevel() != null)
                      o.accessLevel = String.valueOf(bo.getAccessLevel()); }
            catch (Throwable ignore) {}
            try { o.inResults = bo.isUsableInResults(); } catch (Throwable ignore) {}
            try { o.inConditions = bo.isUsableInConditions(); } catch (Throwable ignore) {}
            try { o.inSort = bo.isUsableInSort(); } catch (Throwable ignore) {}
            try {
                if (bo.isAssociatedLovEnabled() && bo.getAssociatedLov() != null)
                    o.lov = nameOf(bo.getAssociatedLov());
            } catch (Throwable ignore) {}
            try { o.technical = oneLine(nz(bo.getTechnicalInformation())); }
            catch (Throwable ignore) {}
            try { o.mapping = oneLine(nz(bo.getMapping())); } catch (Throwable ignore) {}
            try { o.lineage = oneLine(nz(bo.getLineage())); } catch (Throwable ignore) {}

            if (item instanceof Measure) {
                try {
                    Measure m = (Measure) item;
                    if (m.getProjectionFunction() != null)
                        o.projection = String.valueOf(m.getProjectionFunction());
                } catch (Throwable ignore) {}
                try { o.highPrecision = ((Measure) item).isHighPrecision(); }
                catch (Throwable ignore) {}
            }
            if (item instanceof Dimension) {
                try { o.geo = ((Dimension) item).isGeographicDimension(); }
                catch (Throwable ignore) {}
            }
            if (item instanceof Filter) {
                try {
                    Filter f = (Filter) item;
                    o.mandatory = f.isMandatory();
                    o.onUniverse = f.isAppliedOnUniverse();
                    o.onLov = f.isAppliedOnLOV();
                } catch (Throwable ignore) {}
            }
            outList.add(o);
        }
        // Dimension/Measure hem BusinessObject hem BlContainer olabilir (attribute'lar)
        if (item instanceof BlContainer) {
            String child = path.isEmpty() ? name : path + "/" + name;
            for (BlItem c : ((BlContainer) item).getChildren()) collect(c, child, outList);
        }
    }

    /** Uzantisiz dosya/nesne adi ("Denetim.unx" -> "Denetim"). */
    private static String baseName(String s) {
        if (s == null) return "";
        String n = new File(s).getName();
        int dot = n.lastIndexOf('.');
        return dot > 0 ? n.substring(0, dot) : n;
    }

    /** Zincirdeki EN ALTTAKI mesaj — ust seviye SLS 22000 asil sebebi gizliyor. */
    private static String rootMessage(Throwable t) {
        String best = String.valueOf(t.getMessage());
        Throwable c = t;
        java.util.Set<Throwable> seen = new java.util.HashSet<Throwable>();
        while (c != null && seen.add(c)) {
            String m = c.getMessage();
            // Sadece anlamli (ve genel olmayan) bir mesaji tercih et
            if (m != null && !m.trim().isEmpty() && !m.equals(best)
                    && !m.contains("cannot be loaded")) {
                best = m;
            }
            c = c.getCause();
        }
        return best;
    }

    /** Tum neden zinciri: "[n] SinifAdi: mesaj" satirlari + ilk yigin karesi. */
    private static List<String> causeChain(Throwable t) {
        List<String> lines = new ArrayList<String>();
        Throwable c = t;
        int i = 1;
        java.util.Set<Throwable> seen = new java.util.HashSet<Throwable>();
        while (c != null && seen.add(c) && i <= 6) {
            lines.add("[" + i + "] " + c.getClass().getName() + ": "
                    + oneLine(String.valueOf(c.getMessage())));
            StackTraceElement[] st = c.getStackTrace();
            for (int k = 0; k < st.length && k < 3; k++)
                lines.add("      at " + st[k]);
            c = c.getCause();
            i++;
        }
        return lines;
    }

    private static String safeSelect(BusinessObject bo) {
        try { return bo.getSelect(); } catch (Throwable t) { return ""; }
    }

    private static String safeWhere(BusinessObject bo) {
        try { return bo.getWhere(); } catch (Throwable t) { return ""; }
    }

    private static String simpleKind(Object o) {
        for (Class<?> i : o.getClass().getInterfaces()) {
            String n = i.getSimpleName();
            if (n.equals("Dimension") || n.equals("Measure") || n.equals("Attribute")
                    || n.equals("Filter") || n.equals("Folder")) return n;
        }
        String n = o.getClass().getSimpleName();
        int idx = n.indexOf("Impl");
        return idx > 0 ? n.substring(0, idx) : n;
    }

    private static String nameOf(Object o) {
        if (o instanceof Nameable) {
            try { return nz(((Nameable) o).getName()); } catch (Throwable ignore) {}
        }
        return "";
    }

    // ---- CMS sorguları ---------------------------------------------------

    private static void loadFolders(IInfoStore store, Map<Integer, String> names,
                                    Map<Integer, Integer> parents) throws Exception {
        int last = 0;
        while (true) {
            IInfoObjects objs = store.query(
                "SELECT TOP " + PAGE + " SI_ID, SI_NAME, SI_PARENT_ID FROM CI_APPOBJECTS"
                + " WHERE SI_KIND='Folder' AND SI_ID>" + last + " ORDER BY SI_ID ASC");
            if (objs == null || objs.isEmpty()) break;
            int n = 0;
            for (Object o : objs) {
                IInfoObject io = (IInfoObject) o;
                names.put(io.getID(), io.getTitle());
                parents.put(io.getID(), io.getParentID());
                last = Math.max(last, io.getID());
                n++;
            }
            if (n < PAGE) break;
        }
    }

    /** {cmsPath, ad} listesi. cmsPath örn: /Universes/<Klasor>/A.unx */
    private static List<String[]> loadUniverses(IInfoStore store, Map<Integer, String> fname,
                                                Map<Integer, Integer> fparent) throws Exception {
        List<String[]> list = new ArrayList<String[]>();
        int last = 0;
        while (true) {
            IInfoObjects objs = store.query(
                "SELECT TOP " + PAGE + " SI_ID, SI_NAME, SI_PARENT_ID FROM CI_APPOBJECTS"
                + " WHERE SI_KIND='DSL.Universe' AND SI_ID>" + last + " ORDER BY SI_ID ASC");
            if (objs == null || objs.isEmpty()) break;
            int n = 0;
            for (Object o : objs) {
                IInfoObject io = (IInfoObject) o;
                String folder = buildPath(io.getParentID(), fname, fparent);
                String path = toRepositoryPath(folder, io.getTitle());
                list.add(new String[]{path, io.getTitle()});
                last = Math.max(last, io.getID());
                n++;
            }
            if (n < PAGE) break;
        }
        return list;
    }

    private static String buildPath(int parentId, Map<Integer, String> names,
                                    Map<Integer, Integer> parents) {
        LinkedList<String> parts = new LinkedList<String>();
        Integer cur = parentId;
        Set<Integer> seen = new HashSet<Integer>();
        while (cur != null && cur != 0 && names.containsKey(cur) && seen.add(cur)) {
            String n = names.get(cur);
            if (n != null && !n.isEmpty() && !"Root Folder".equals(n)) parts.addFirst(n);
            cur = parents.get(cur);
        }
        return join(parts, "/");
    }

    /**
     * CMS klasör zincirini Semantic Layer SDK'nin beklediği repository yoluna
     * çevirir.
     *
     * SDK, yolun "/Universes" ile BAŞLAMASINI şart koşar; aksi hâlde
     * "Invalid repository path ... (SLS 10006)" verir. Oysa CMS'teki ana-baba
     * zinciri kökten gelir, örn. "Application Folder/Root Folder 95/Universes/Kurum".
     * Bu yüzden "Universes" segmentinden öncesi kırpılır:
     *
     *   /Application Folder/Root Folder 95/Universes/Kurum/Ornek.unx
     *     -> /Universes/Kurum/Ornek.unx
     *
     * Zincirde "Universes" segmenti hiç yoksa SDK kökü başa eklenir.
     */
    static String toRepositoryPath(String folder, String title) {
        List<String> parts = new ArrayList<String>();
        if (folder != null) {
            for (String p : folder.split("/")) {
                if (p != null && !p.isEmpty()) parts.add(p);
            }
        }
        int root = -1;
        for (int i = 0; i < parts.size(); i++) {
            if (UNIVERSES_ROOT.equalsIgnoreCase(parts.get(i))) { root = i; break; }
        }
        StringBuilder sb = new StringBuilder();
        sb.append('/').append(UNIVERSES_ROOT);   // yazımı da normalleştirir
        if (root < 0) {
            for (String p : parts) sb.append('/').append(p);
        } else {
            for (int i = root + 1; i < parts.size(); i++) sb.append('/').append(parts.get(i));
        }
        sb.append('/').append(title);
        return sb.toString();
    }

    // ---- JSON çıktısı ----------------------------------------------------

    private static void writeJson(List<UniInfo> list, String path) {
        Writer w = null;
        try {
            w = Files.newBufferedWriter(Paths.get(path), StandardCharsets.UTF_8);
            w.write("{\n \"universes\": [\n");
            for (int i = 0; i < list.size(); i++) {
                UniInfo u = list.get(i);
                w.write("  {\"name\": \"" + esc(u.name) + "\", \"cmsPath\": \"" + esc(u.cmsPath)
                        + "\", \"dataFoundation\": \"" + esc(u.dataFoundation)
                        + "\", \"source\": \"" + esc(u.source)
                        + "\", \"error\": \"" + esc(u.error) + "\",\n");
                w.write("   \"objects\": [\n");
                for (int j = 0; j < u.objects.size(); j++) {
                    ObjInfo o = u.objects.get(j);
                    w.write("    {\"folder\": \"" + esc(o.folder)
                            + "\", \"name\": \"" + esc(o.name)
                            + "\", \"kind\": \"" + esc(o.kind)
                            + "\", \"dataType\": \"" + esc(o.dataType)
                            + "\", \"projection\": \"" + esc(o.projection)
                            + "\", \"select\": \"" + esc(o.select)
                            + "\", \"where\": \"" + esc(o.where)
                            + "\", \"description\": \"" + esc(o.description)
                            + "\", \"state\": \"" + esc(o.state)
                            + "\", \"identifier\": \"" + esc(o.identifier)
                            + "\", \"accessLevel\": \"" + esc(o.accessLevel)
                            + "\", \"lov\": \"" + esc(o.lov)
                            + "\", \"technical\": \"" + esc(o.technical)
                            + "\", \"mapping\": \"" + esc(o.mapping)
                            + "\", \"lineage\": \"" + esc(o.lineage) + "\""
                            + ", \"inResults\": " + o.inResults
                            + ", \"inConditions\": " + o.inConditions
                            + ", \"inSort\": " + o.inSort
                            + ", \"geo\": " + o.geo
                            + ", \"highPrecision\": " + o.highPrecision
                            + ", \"mandatory\": " + o.mandatory
                            + ", \"onUniverse\": " + o.onUniverse
                            + ", \"onLov\": " + o.onLov + "}"
                            + (j < u.objects.size() - 1 ? "," : "") + "\n");
                }
                // --- zengin tablo bilgisi (sema diyagrami icin) ---
                w.write("   ],\n   \"tableInfos\": [\n");
                for (int j = 0; j < u.tableInfos.size(); j++) {
                    TableInfo ti = u.tableInfos.get(j);
                    w.write("    {\"name\": \"" + esc(ti.name)
                            + "\", \"kind\": \"" + esc(ti.kind)
                            + "\", \"owner\": \"" + esc(ti.owner)
                            + "\", \"qualifier\": \"" + esc(ti.qualifier)
                            + "\", \"description\": \"" + esc(ti.description)
                            + "\", \"expression\": \"" + esc(ti.expression)
                            + "\", \"aliasOf\": \"" + esc(ti.aliasOf)
                            + "\", \"inherited\": " + ti.inherited
                            + ", \"primaryKey\": [");
                    for (int k = 0; k < ti.primaryKey.size(); k++)
                        w.write((k > 0 ? ", " : "") + "\"" + esc(ti.primaryKey.get(k)) + "\"");
                    w.write("], \"columns\": [");
                    for (int k = 0; k < ti.columns.size(); k++) {
                        ColInfo c = ti.columns.get(k);
                        w.write((k > 0 ? ", " : "")
                                + "{\"name\": \"" + esc(c.name)
                                + "\", \"dataType\": \"" + esc(c.dataType)
                                + "\", \"nullable\": " + c.nullable
                                + ", \"signed\": " + c.signed
                                + ", \"visible\": " + c.visible
                                + ", \"primaryKey\": " + c.primaryKey
                                + ", \"calculated\": " + c.calculated
                                + ", \"expression\": \"" + esc(c.expression) + "\"}");
                    }
                    w.write("]}" + (j < u.tableInfos.size() - 1 ? "," : "") + "\n");
                }
                w.write("   ],\n   \"joins\": [\n");
                for (int j = 0; j < u.joins.size(); j++) {
                    JoinInfo ji = u.joins.get(j);
                    w.write("    {\"id\": \"" + esc(ji.id)
                            + "\", \"left\": \"" + esc(ji.left)
                            + "\", \"right\": \"" + esc(ji.right)
                            + "\", \"cardinality\": \"" + esc(ji.cardinality)
                            + "\", \"outerType\": \"" + esc(ji.outerType)
                            + "\", \"shortcut\": " + ji.shortcut
                            + ", \"expression\": \"" + esc(ji.expression) + "\"}"
                            + (j < u.joins.size() - 1 ? "," : "") + "\n");
                }
                w.write("   ],\n   \"contexts\": [\n");
                for (int j = 0; j < u.contexts.size(); j++) {
                    ContextInfo ci = u.contexts.get(j);
                    w.write("    {\"name\": \"" + esc(ci.name)
                            + "\", \"description\": \"" + esc(ci.description)
                            + "\", \"joins\": [");
                    for (int k = 0; k < ci.joins.size(); k++)
                        w.write((k > 0 ? ", " : "") + "\"" + esc(ci.joins.get(k)) + "\"");
                    w.write("]}" + (j < u.contexts.size() - 1 ? "," : "") + "\n");
                }
                // --- universe duzeyi ayarlar ve nesneler ---
                w.write("   ],\n   \"settings\": {\"description\": \"" + esc(u.blDescription)
                        + "\", \"sizeLimited\": " + u.sizeLimited
                        + ", \"sizeLimit\": " + u.sizeLimit
                        + ", \"timeLimited\": " + u.timeLimited
                        + ", \"timeLimit\": " + u.timeLimit
                        + ", \"subqueries\": " + u.subqueries
                        + ", \"combinedQueries\": " + u.combinedQueries
                        + ", \"masterViewHidden\": " + u.masterViewHidden
                        + ", \"views\": [");
                for (int j = 0; j < u.views.size(); j++)
                    w.write((j > 0 ? ", " : "") + "\"" + esc(u.views.get(j)) + "\"");
                w.write("]},\n   \"parameters\": [\n");
                for (int j = 0; j < u.parameters.size(); j++) {
                    ParamInfo pi = u.parameters.get(j);
                    w.write("    {\"name\": \"" + esc(pi.name)
                        + "\", \"description\": \"" + esc(pi.description)
                        + "\", \"promptText\": \"" + esc(pi.promptText)
                        + "\", \"promptHint\": \"" + esc(pi.promptHint)
                        + "\", \"dataType\": \"" + esc(pi.dataType) + "\""
                        + ", \"hidden\": " + pi.hidden
                        + ", \"prompted\": " + pi.prompted
                        + ", \"multiValue\": " + pi.multiValue
                        + ", \"keepLast\": " + pi.keepLast
                        + ", \"indexAware\": " + pi.indexAware
                        + ", \"listOnly\": " + pi.listOnly + "}"
                        + (j < u.parameters.size() - 1 ? "," : "") + "\n");
                }
                w.write("   ],\n   \"lovs\": [\n");
                for (int j = 0; j < u.lovs.size(); j++) {
                    LovInfo li = u.lovs.get(j);
                    w.write("    {\"name\": \"" + esc(li.name)
                        + "\", \"description\": \"" + esc(li.description)
                        + "\", \"kind\": \"" + esc(li.kind) + "\""
                        + ", \"hidden\": " + li.hidden + "}"
                        + (j < u.lovs.size() - 1 ? "," : "") + "\n");
                }
                w.write("   ],\n   \"navigationPaths\": [\n");
                for (int j = 0; j < u.navPaths.size(); j++) {
                    NavInfo ni = u.navPaths.get(j);
                    w.write("    {\"name\": \"" + esc(ni.name)
                        + "\", \"description\": \"" + esc(ni.description)
                        + "\", \"dimensions\": [");
                    for (int k = 0; k < ni.dimensions.size(); k++)
                        w.write((k > 0 ? ", " : "") + "\"" + esc(ni.dimensions.get(k)) + "\"");
                    w.write("]}" + (j < u.navPaths.size() - 1 ? "," : "") + "\n");
                }
                w.write("   ],\n   \"aggregates\": [\n");
                for (int j = 0; j < u.aggregates.size(); j++) {
                    AggInfo ai = u.aggregates.get(j);
                    w.write("    {\"table\": \"" + esc(ai.table)
                        + "\", \"objects\": [");
                    for (int k = 0; k < ai.objects.size(); k++)
                        w.write((k > 0 ? ", " : "") + "\"" + esc(ai.objects.get(k)) + "\"");
                    w.write("]}" + (j < u.aggregates.size() - 1 ? "," : "") + "\n");
                }
                // --- data foundation gorunumleri (IDT konumlariyla) ---
                w.write("   ],\n   \"dfSettings\": {\"cartesian\": " + u.cartesian
                        + ", \"multiSql\": " + u.multiSql
                        + ", \"neutralJoins\": " + u.neutralJoins
                        + "},\n   \"views\": [\n");
                for (int j = 0; j < u.dfViews.size(); j++) {
                    DfViewInfo vi = u.dfViews.get(j);
                    w.write("    {\"name\": \"" + esc(vi.name)
                        + "\", \"description\": \"" + esc(vi.description)
                        + "\"" + ", \"master\": " + vi.master
                        + ", \"tables\": [");
                    for (int k = 0; k < vi.tables.size(); k++) {
                        TableViewInfo ti = vi.tables.get(k);
                        w.write((k > 0 ? ", " : "")
                                + "{\"name\": \"" + esc(ti.table)
                                + "\", \"state\": \"" + esc(ti.state)
                                + "\"" + ", \"x\": " + ti.x
                                + ", \"y\": " + ti.y
                                + ", \"w\": " + ti.width + "}");
                    }
                    w.write("]}" + (j < u.dfViews.size() - 1 ? "," : "") + "\n");
                }
                w.write("   ],\n   \"tables\": {\n");
                int k = 0;
                for (Map.Entry<String, List<String>> e : u.tables.entrySet()) {
                    StringBuilder cols = new StringBuilder();
                    for (int c = 0; c < e.getValue().size(); c++) {
                        if (c > 0) cols.append(", ");
                        cols.append("\"").append(esc(e.getValue().get(c))).append("\"");
                    }
                    w.write("    \"" + esc(e.getKey()) + "\": [" + cols + "]"
                            + (++k < u.tables.size() ? "," : "") + "\n");
                }
                w.write("   }}" + (i < list.size() - 1 ? "," : "") + "\n");
            }
            w.write(" ]\n}\n");
            out.println("INFO JSON yazildi: " + path);
        } catch (Exception e) {
            out.println("ERROR JSON yazilamadi: " + oneLine(e.getMessage()));
        } finally {
            if (w != null) try { w.close(); } catch (Exception ignore) {}
        }
    }

    // ---- Yardımcılar -----------------------------------------------------

    private static Map<String, String> readConfig() throws Exception {
        Map<String, String> cfg = new HashMap<String, String>();
        BufferedReader br = new BufferedReader(
                new InputStreamReader(System.in, StandardCharsets.UTF_8));
        String line; boolean first = true;
        while ((line = br.readLine()) != null) {
            if (first) {
                if (!line.isEmpty() && line.charAt(0) == '\uFEFF') line = line.substring(1);
                first = false;
            }
            int i = line.indexOf('=');
            if (i > 0) cfg.put(line.substring(0, i).trim().toLowerCase(), line.substring(i + 1));
        }
        return cfg;
    }

    private static List<String> splitPipe(String s) {
        List<String> r = new ArrayList<String>();
        if (s == null) return r;
        for (String p : s.split("\\|")) { p = p.trim(); if (!p.isEmpty()) r.add(p); }
        return r;
    }

    private static String join(List<String> parts, String sep) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < parts.size(); i++) {
            if (i > 0) sb.append(sep);
            sb.append(parts.get(i));
        }
        return sb.toString();
    }

    private static String req(Map<String, String> cfg, String k) {
        String v = cfg.get(k);
        if (v == null || v.trim().isEmpty()) throw new IllegalArgumentException("Eksik ayar: " + k);
        return v.trim();
    }

    private static String get(Map<String, String> cfg, String k, String def) {
        String v = cfg.get(k);
        return (v == null || v.trim().isEmpty()) ? def : v.trim();
    }

    private static void deleteTree(File f) {
        File[] kids = f.listFiles();
        if (kids != null) for (File k : kids) deleteTree(k);
        f.delete();
    }

    private static String nz(String s) { return s == null ? "" : s; }

    private static String oneLine(String s) {
        return s == null ? "" : s.replaceAll("[\\r\\n]+", " ");
    }

    private static String esc(String s) {
        if (s == null) return "";
        StringBuilder sb = new StringBuilder();
        for (char c : s.toCharArray()) {
            switch (c) {
                case '\\': sb.append("\\\\"); break;
                case '"':  sb.append("\\\""); break;
                case '\n': sb.append("\\n");  break;
                case '\r': sb.append("\\r");  break;
                case '\t': sb.append("\\t");  break;
                default:
                    if (c < 0x20) sb.append(String.format("\\u%04x", (int) c));
                    else sb.append(c);
            }
        }
        return sb.toString();
    }
}

/*
 * CmsDownloader — SAP BO CMS'ten WebI raporlarını .wid olarak indirir.
 *
 * BOE Java SDK (cesession/cecore/cesearch) kullanır. Promotion Management /
 * LCMBIAR yoluna hiç girmez: her raporun SI_FILES akışındaki .wid dosyasını
 * doğrudan indirir.
 *
 * ÖNEMLİ — thread güvenliği: BOE IInfoStore/oturum THREAD-SAFE DEĞİLDİR. Bir
 * oturumu iki thread'den kullanmak sessiz bozulma üretir. Paralellik bu yüzden
 * **oturum başına bir thread** ile kurulur: 'threads=N' verilirse N AYRI
 * oturum açılır, her thread yalnız kendi oturumunu kullanır. Varsayılan
 * threads=1 — eski seri davranışın birebir aynısı.
 *
 * Paralelliğin bedeli CMS tarafında N eşzamanlı oturum ve N kat FRS yüküdür;
 * bu yüzden üst sınır düşük tutulmuştur (8). Ayrıca CMS/FRS'yi yormamak için
 * her thread kendi indirdiği 'batch' rapordan sonra 'pausems' kadar duraklar.
 *
 * Yapılandırma STDIN'den okunur (parola işlem listesinde/loglarda görünmesin):
 *     cms=sunucu:6400
 *     user=kullanici
 *     password=***
 *     auth=secEnterprise
 *     outdir=C:\hedef\klasor
 *     mode=download            (list -> klasörleri sayıp listeler;
 *                              tree -> göç için TAM klasör ağacı + nesne sayımı)
 *     folders=A/B|A/C          (yalnız bu CMS klasörleri; boşsa tümü)
 *     ids=123|456              (yalniz bu SI_ID'ler; bossa tumu)
 *     batch=25                 (kaç indirmede bir duraklasın)
 *     pausems=2000             (duraklama süresi ms)
 *     threads=1                (eşzamanlı oturum sayısı; 1 = seri, en çok 8)
 *     incremental=true
 *
 * STDOUT olay satırları (Python tarafı ayrıştırır):
 *     INFO <mesaj>
 *     FOLDER <adet> <yol>           (mode=list)
 *     TFOLDER <id> <parent> <altKlasor> <nesne> <instance> <yol> <klasorTuru>  (mode=tree)
 *     TKIND <id> <kind> <adet>      (mode=tree)
 *     TOID <id> <objId,objId,...>   (mode=tree; klasorun DOGRUDAN nesneleri)
 *     TINST <id> <instId,...>       (mode=tree; o klasordeki zamanlanmis ornekler)
 *     TTS <id> <epochMs> <tur> <ad> (mode=tree; nesnenin SON DEGISIM zamani)
 *     TAPP <id> <epochMs> <tur> <ad> (mode=tree; universe/baglanti - CI_APPOBJECTS)
 *     TOTAL <adet>
 *     PROGRESS <biten> <toplam> <ad>
 *     DEBUG <ayrıntı>               (tanılama)
 *     ERROR <mesaj>
 *     DONE <indirilen> <atlanan> <hatalı>
 */

import com.crystaldecisions.sdk.exception.SDKException;
import com.crystaldecisions.sdk.framework.CrystalEnterprise;
import com.crystaldecisions.sdk.framework.IEnterpriseSession;
import com.crystaldecisions.sdk.framework.ISessionMgr;
import com.crystaldecisions.sdk.occa.infostore.IFiles;
import com.crystaldecisions.sdk.occa.infostore.IInfoObject;
import com.crystaldecisions.sdk.occa.infostore.IInfoObjects;
import com.crystaldecisions.sdk.occa.infostore.IInfoStore;
import com.crystaldecisions.sdk.occa.infostore.IRemoteFile;

import java.io.BufferedReader;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.PrintStream;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.*;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.atomic.AtomicInteger;

public class CmsDownloader {

    private static final int PAGE = 500;    // CMS sorgu sayfalama boyutu
    private static PrintStream out;

    private static class Doc {
        int id, parentId;
        String cuid = "", name = "", updateTs = "", folderPath = "", file = "";
    }

    public static void main(String[] args) {
        try {
            out = new PrintStream(new FileOutputStream(java.io.FileDescriptor.out), true, "UTF-8");
        } catch (java.io.UnsupportedEncodingException e) {
            out = System.out;
        }
        IEnterpriseSession session = null;
        try {
            Map<String, String> cfg = readConfig();
            String cms = req(cfg, "cms");
            String user = req(cfg, "user");
            String pass = cfg.getOrDefault("password", "");
            String auth = cfg.getOrDefault("auth", "secEnterprise").trim();
            String mode = cfg.getOrDefault("mode", "download").trim().toLowerCase();
            int batch = Math.max(1, parseInt(cfg.getOrDefault("batch", "25"), 25));
            long pauseMs = Math.max(0, parseInt(cfg.getOrDefault("pausems", "2000"), 2000));
            // Üst sınır 8: her thread AYRI bir CMS oturumu demek. Daha
            // fazlası lisans oturum sayısını ve FRS yükünü gereksiz zorlar.
            int threads = Math.min(8, Math.max(1, parseInt(cfg.getOrDefault("threads", "1"), 1)));
            boolean incremental = !"false".equalsIgnoreCase(
                    cfg.getOrDefault("incremental", "true").trim());
            List<String> folderFilter = splitPipe(cfg.getOrDefault("folders", ""));

            out.println("INFO CMS'e baglaniliyor: " + cms + " (" + auth + ")");
            ISessionMgr sm = CrystalEnterprise.getSessionMgr();
            session = sm.logon(user, pass, cms, auth);
            IInfoStore store = (IInfoStore) session.getService("InfoStore");
            out.println("INFO Baglanti basarili.");

            if (mode.equals("test")) {
                // Hızlı doğrulama: oturum + basit bir sorgu (tam sayım yapmaz)
                IInfoObjects probe = store.query(
                        "SELECT TOP 1 SI_ID FROM CI_INFOOBJECTS WHERE SI_KIND='Webi'");
                int n = (probe == null) ? 0 : probe.size();
                out.println("INFO Sorgu calisti. Kullanici: " + user
                            + " | WebI erisimi: " + (n > 0 ? "var" : "sonuc yok"));
                out.println("DONE 0 0 0");
                return;
            }

            // Klasör ağacı -> tam CMS yolu
            Map<Integer, String> folderName = new HashMap<>();
            Map<Integer, Integer> folderParent = new HashMap<>();
            Map<Integer, String> folderKind = new HashMap<>();
            loadFolders(store, folderName, folderParent, folderKind);
            out.println("INFO " + folderName.size() + " klasor okundu.");

            if (mode.equals("tree")) {
                // Göç (migration) kipi: TÜM klasör ağacı + her klasördeki nesne
                // sayımı. WebI'ye özel değildir; Crystal, publication, Lumira,
                // Analysis vb. hepsi sayılır.
                emitTree(store, folderName, folderParent, folderKind);
                out.println("DONE 0 0 0");
                return;
            }

            // WebI belgeleri (zamanlanmış instance'lar hariç)
            List<Doc> docs = loadWebiDocs(store);
            for (Doc d : docs) d.folderPath = buildPath(d.parentId, folderName, folderParent);
            out.println("INFO " + docs.size() + " WebI raporu bulundu.");

            if (mode.equals("list")) {
                emitFolderList(docs, folderName, folderParent);
                out.println("DONE 0 0 0");
                return;
            }

            // Klasör filtresi
            if (!folderFilter.isEmpty()) {
                List<Doc> kept = new ArrayList<>();
                for (Doc d : docs) if (matchesFolder(d.folderPath, folderFilter)) kept.add(d);
                out.println("INFO Klasor filtresi: " + docs.size() + " -> " + kept.size() + " rapor.");
                docs = kept;
            }
            // Yalnız bu SI_ID'ler (purge öncesi yedek). Klasör filtresiyle aynı
            // yerde durur: listede olmayan kimlik sessizce indirilmiş sayılmaz.
            List<String> idFilter = splitPipe(cfg.getOrDefault("ids", ""));
            if (!idFilter.isEmpty()) {
                Set<String> wanted = new HashSet<>(idFilter);
                List<Doc> kept = new ArrayList<>();
                for (Doc d : docs) if (wanted.contains(String.valueOf(d.id))) kept.add(d);
                out.println("INFO Kimlik filtresi: " + idFilter.size() + " istendi, "
                            + kept.size() + " bulundu.");
                docs = kept;
            }
            out.println("TOTAL " + docs.size());

            Path root = Paths.get(req(cfg, "outdir"));
            Files.createDirectories(root);

            // Hedef yolları (ad çakışmalarını çöz)
            Set<String> used = new HashSet<>();
            LinkedHashMap<Doc, Path> targets = new LinkedHashMap<>();
            for (Doc d : docs) {
                Path dir = root;
                for (String seg : d.folderPath.split("/"))
                    if (!seg.isEmpty()) dir = dir.resolve(sanitize(seg));
                String base = sanitize(d.name.trim());
                if (base.isEmpty()) base = d.cuid;
                Path t = dir.resolve(base + ".wid");
                if (!used.add(t.toString().toLowerCase())) {
                    t = dir.resolve(base + "__" + d.cuid + ".wid");
                    used.add(t.toString().toLowerCase());
                }
                targets.put(d, t);
                d.file = root.relativize(t).toString().replace('\\', '/');
            }

            Map<String, String> prevTs = incremental ? readManifestTs(root) : new HashMap<>();

            final int total = docs.size();
            out.println("INFO " + (threads == 1 ? "Seri" : threads + " eszamanli oturumla")
                        + " indirme; her " + batch + " raporda " + pauseMs + " ms duraklama.");

            // İş kuyruğu: her thread sıradaki işi buradan alır. Böylece yavaş
            // bir rapor bir thread'i tutarken diğerleri boş beklemez (sabit
            // dilimlemede olurdu).
            final ConcurrentLinkedQueue<Map.Entry<Doc, Path>> kuyruk =
                    new ConcurrentLinkedQueue<>(targets.entrySet());
            final AtomicInteger done = new AtomicInteger();
            final AtomicInteger downloaded = new AtomicInteger();
            final AtomicInteger skipped = new AtomicInteger();
            final AtomicInteger failed = new AtomicInteger();
            final int fBatch = batch;
            final long fPause = pauseMs;
            final boolean fInc = incremental;
            final Map<String, String> fPrev = prevTs;

            // İlk oturum (ana) da bir işçi olarak kullanılır; ek thread'ler
            // KENDİ oturumlarını açar ve yalnız onu kullanır.
            List<IEnterpriseSession> ekOturumlar = new ArrayList<>();
            List<Thread> isciler = new ArrayList<>();
            final List<String> oturumHatalari =
                    Collections.synchronizedList(new ArrayList<String>());

            for (int i = 1; i < threads; i++) {
                IEnterpriseSession s2 = null;
                try {
                    s2 = sm.logon(user, pass, cms, auth);
                } catch (Exception e) {
                    // Oturum açılamadıysa o thread'i atla; iş kuyruğu ortak
                    // olduğu için kalanlar işi yine bitirir.
                    oturumHatalari.add(oneLine(e.toString()));
                    break;
                }
                ekOturumlar.add(s2);
            }
            if (!oturumHatalari.isEmpty()) {
                out.println("INFO Ek oturum acilamadi (" + oturumHatalari.get(0)
                            + "); " + (ekOturumlar.size() + 1) + " oturumla devam.");
            }

            List<IInfoStore> storelar = new ArrayList<>();
            storelar.add(store);
            for (IEnterpriseSession s2 : ekOturumlar)
                storelar.add((IInfoStore) s2.getService("InfoStore"));

            for (final IInfoStore st : storelar) {
                Thread t = new Thread(new Runnable() {
                    public void run() {
                        int kendi = 0;
                        Map.Entry<Doc, Path> is;
                        while ((is = kuyruk.poll()) != null) {
                            Doc d = is.getKey();
                            Path target = is.getValue();
                            try {
                                String prev = fPrev.get(d.cuid);
                                if (fInc && prev != null && !prev.isEmpty()
                                        && prev.equals(d.updateTs) && Files.exists(target)
                                        && Files.size(target) > 0) {
                                    skipped.incrementAndGet();
                                } else if (downloadWithRetry(st, d, target)) {
                                    downloaded.incrementAndGet();
                                    kendi++;
                                } else {
                                    failed.incrementAndGet();
                                    kendi++;
                                }
                            } catch (Exception e) {
                                failed.incrementAndGet();
                                out.println("ERROR " + oneLine(d.name) + ": "
                                            + oneLine(e.toString()));
                            }
                            // Tek println: satırlar birbirine karışmasın
                            out.println("PROGRESS " + done.incrementAndGet() + " " + total
                                        + " " + oneLine(d.name));
                            // Duraklama yalnız GERÇEKTEN indirilenleri sayar;
                            // atlanan raporlar CMS'i yormaz, onlar için beklemek
                            // artımlı koşuyu boşuna uzatırdı.
                            if (fPause > 0 && kendi > 0 && kendi % fBatch == 0
                                    && !kuyruk.isEmpty()) {
                                try { Thread.sleep(fPause); }
                                catch (InterruptedException ie) { return; }
                            }
                        }
                    }
                });
                isciler.add(t);
                t.start();
            }
            for (Thread t : isciler) {
                try { t.join(); } catch (InterruptedException ie) { Thread.currentThread().interrupt(); }
            }
            for (IEnterpriseSession s2 : ekOturumlar) {
                try { s2.logoff(); } catch (Exception ignore) {}
            }

            writeManifest(root, docs);
            out.println("DONE " + downloaded.get() + " " + skipped.get() + " " + failed.get());

        } catch (Throwable t) {
            out.println("ERROR " + oneLine(String.valueOf(t.getMessage())));
            t.printStackTrace(System.err);
            System.exit(2);
        } finally {
            if (session != null) try { session.logoff(); } catch (Exception ignore) {}
        }
        System.exit(0);
    }

    // ---- İndirme (seri, tekrar denemeli, taze nesne) ---------------------

    private static boolean downloadWithRetry(IInfoStore store, Doc d, Path target) {
        int attempts = 3;
        for (int i = 1; i <= attempts; i++) {
            try {
                if (downloadOnce(store, d, target)) return true;
            } catch (Exception e) {
                out.println("DEBUG " + oneLine(d.name) + " deneme " + i + " hata: "
                            + oneLine(e.toString()));
            }
            if (i < attempts) {
                try { Thread.sleep(1000L * i); } catch (InterruptedException ie) { return false; }
            }
        }
        out.println("ERROR " + oneLine(d.name) + ": " + attempts + " denemede indirilemedi.");
        return false;
    }

    private static boolean downloadOnce(IInfoStore store, Doc d, Path target) throws Exception {
        // Nesneyi SI_FILES ile TAZE sorgula (bayat handle / eksik dosya akışı olmasın)
        IInfoObjects one = store.query(
                "SELECT SI_ID, SI_NAME, SI_FILES FROM CI_INFOOBJECTS WHERE SI_ID=" + d.id);
        if (one == null || one.isEmpty()) {
            out.println("ERROR " + oneLine(d.name) + ": nesne tekrar sorgulanamadi (SI_ID="
                        + d.id + ")");
            return false;
        }
        IInfoObject io = (IInfoObject) one.get(0);
        IFiles files = io.getFiles();
        if (files == null || files.isEmpty()) {
            out.println("ERROR " + oneLine(d.name) + ": SI_FILES bos (indirilecek dosya yok)");
            return false;
        }

        // .wid ile biten dosyayı tercih et; yoksa ilk dosya
        IRemoteFile rf = null;
        for (int i = 0; i < files.size(); i++) {
            Object o = files.get(i);
            if (o instanceof IRemoteFile) {
                IRemoteFile cand = (IRemoteFile) o;
                if (rf == null) rf = cand;
                String nm = safeName(cand);
                if (nm != null && nm.toLowerCase().endsWith(".wid")) { rf = cand; break; }
            }
        }
        if (rf == null) {
            out.println("ERROR " + oneLine(d.name) + ": SI_FILES icinde indirilebilir dosya yok "
                        + "(" + files.size() + " oge)");
            return false;
        }

        Files.createDirectories(target.getParent());
        // download() dosyayı YAZMAZ, yalnız hazırlar; yazan commit()'tir.
        // Ölçüldü (laboratuvar, BI 2025, 29.12.2026): download() true döndü,
        // dosya 0 bayttı; commit() sonrası 214.499 bayt = getSize().
        // commit() çağrılmadığı için bu indirici hep boş dosya üretiyordu.
        long beklenen = rf.getSize();
        try (OutputStream os = new FileOutputStream(target.toFile())) {
            rf.download(os);
            rf.commit();
        }
        long gelen = Files.size(target);
        if (gelen > 0 && (beklenen <= 0 || gelen == beklenen)) return true;
        // Yarım dosya yedek sanılmasın.
        Files.deleteIfExists(target);
        out.println("DEBUG " + oneLine(d.name) + " eksik indi: " + gelen + " / "
                    + beklenen + " bayt");
        return false;
    }

    private static String safeName(IRemoteFile rf) {
        try { return rf.getName(); } catch (Exception e) { return null; }
    }

    // ---- mode=tree: göç için TAM klasör ağacı + nesne sayımı -------------

    /**
     * Her klasör için bir TFOLDER satırı, ayrıca dolu klasörlerin tür dökümü.
     *
     * NOT: Query Builder '&lt;&gt;' operatörünü KABUL ETMEZ (FWB 00025). Bu yüzden
     * tür ayrımı sorguda değil, burada Java tarafında yapılır.
     *
     * Satır biçimi (alanlar TAB ile ayrılır):
     *   TFOLDER &lt;id&gt; &lt;parentId&gt; &lt;altKlasor&gt; &lt;nesne&gt; &lt;instance&gt; &lt;yol&gt; &lt;klasorTuru&gt;
     *   TKIND   &lt;id&gt; &lt;kind&gt; &lt;adet&gt;
     *
     * &lt;klasorTuru&gt; 8. sütun olarak SONRADAN eklendi; eski satırları okuyan
     * kod 7 sütunla çalışmaya devam eder.
     */
    private static void emitTree(IInfoStore store, Map<Integer, String> fname,
                                 Map<Integer, Integer> fparent,
                                 Map<Integer, String> fkind) throws SDKException {
        Map<Integer, Integer> directObjs = new HashMap<>();
        Map<Integer, Integer> directInsts = new HashMap<>();  // yinelenen zamanlama
        Map<Integer, Map<String, Integer>> kinds = new HashMap<>();
        // Klasor -> dogrudan cocuk nesnelerin SI_ID'leri.
        // Bu liste export sorgusunun temelidir. Olculerek bulundu (15.12.2026):
        //   SI_PARENT_ID=<id>    -> klasor doluyken bile 0 sonuc (kullanilamaz)
        //   SI_PARENT_ID IN (..) -> yine 0 sonuc
        //   SI_ANCESTOR IN (..)  -> calisir AMA alt klasorleri de kapsar
        //   Selected_CUIDS       -> export'ta SESSIZCE YOK SAYILIR
        //   SI_ID IN (a,b,c)     -> TAM istenen nesneler  <-- kullanilan yol
        Map<Integer, List<Integer>> objIds = new HashMap<>();
        // Nesne -> klasor: instance'lari (zamanlamalari) klasore baglamak icin.
        Map<Integer, Integer> objFolder = new HashMap<>();
        // Nesne basina tur: koksuz nesneleri turleriyle bildirebilmek icin.
        Map<Integer, String> objKind = new HashMap<>();
        // Zamanlanmis ornekler: id -> ebeveyn (rapor) id
        Map<Integer, Integer> instParent = new LinkedHashMap<>();

        // 1) Nesneler (SI_INSTANCE=0). Tarihsel instance'lar bilerek DISARIDA:
        //    bir raporun yuzlerce calismis kopyasi olabilir, gocte isimize
        //    yaramaz ve taramayi gereksiz uzatir.
        int last = 0;
        int scanned = 0;
        while (true) {
            IInfoObjects objs = store.query(
                "SELECT TOP " + PAGE + " SI_ID, SI_PARENT_ID, SI_KIND,"
                + " SI_UPDATE_TS, SI_NAME"
                + " FROM CI_INFOOBJECTS WHERE SI_INSTANCE=0 AND SI_ID>" + last
                + " ORDER BY SI_ID ASC");
            if (objs == null || objs.isEmpty()) break;
            int n = 0;
            for (Object o : objs) {
                IInfoObject io = (IInfoObject) o;
                int id;
                try {
                    id = io.getID();
                } catch (Exception e) {
                    n++;
                    continue;
                }
                last = Math.max(last, id);
                n++;
                scanned++;
                String kind;
                int parent;
                try {
                    kind = io.getKind();
                    parent = io.getParentID();
                } catch (Exception e) {
                    continue;
                }
                // Klasorler DAHIL her nesnenin son degisim zamani: "yalniz
                // degisenleri tasi" kipi bununla karar verir.
                emitTs(io, id, kind);
                if ("Folder".equals(kind)) continue;
                directObjs.merge(parent, 1, Integer::sum);
                kinds.computeIfAbsent(parent, k -> new TreeMap<String, Integer>())
                     .merge(kind == null ? "?" : kind, 1, Integer::sum);
                objIds.computeIfAbsent(parent, k -> new ArrayList<Integer>()).add(id);
                objFolder.put(id, parent);
                objKind.put(id, kind == null ? "?" : kind);
            }
            if (n < PAGE) break;
        }

        // 2) YALNIZ yinelenen zamanlamalar. SI_RECURRING suzgeci 15.12.2026'da
        //    olculdu: SI_RECURRING=1 -> 0 sonuc, SI_RECURRING=0 -> 1 sonuc;
        //    laboratuvarin gercek durumuyla birebir ortustu, yani suzgec
        //    gercekten suzuyor (bos donmuyor).
        last = 0;
        int recur = 0;
        while (true) {
            IInfoObjects objs;
            try {
                objs = store.query(
                    "SELECT TOP " + PAGE + " SI_ID, SI_PARENT_ID, SI_KIND,"
                    + " SI_UPDATE_TS, SI_NAME FROM CI_INFOOBJECTS"
                    + " WHERE SI_INSTANCE=1 AND SI_RECURRING=1 AND SI_ID>" + last
                    + " ORDER BY SI_ID ASC");
            } catch (SDKException e) {
                out.println("INFO Yinelenen zamanlamalar okunamadi: " + oneLine(e.getMessage()));
                break;
            }
            if (objs == null || objs.isEmpty()) break;
            int n = 0;
            for (Object o : objs) {
                IInfoObject io = (IInfoObject) o;
                try {
                    int id = io.getID();
                    last = Math.max(last, id);
                    instParent.put(id, io.getParentID());
                    recur++;
                    String ik = null;
                    try { ik = io.getKind(); } catch (Exception ignore) { }
                    emitTs(io, id, ik);
                } catch (Exception e) {
                    // tek nesne okunamadi: digerleri etkilenmesin
                }
                n++;
            }
            if (n < PAGE) break;
        }
        out.println("INFO " + scanned + " nesne, " + recur
                    + " yinelenen zamanlama tarandi.");
        emitAppObjects(store);

        // Alt klasör sayısı: en alt (leaf) klasör tespiti bununla yapılır.
        Map<Integer, Integer> childFolders = new HashMap<>();
        for (Map.Entry<Integer, Integer> e : fparent.entrySet()) {
            if (fname.containsKey(e.getValue()))
                childFolders.merge(e.getValue(), 1, Integer::sum);
        }

        // Zamanlanmis ornekleri klasore bagla: instance'in ebeveyni RAPORDUR,
        // klasor degil. Once raporun klasorunu bul, oraya yaz.
        Map<Integer, List<Integer>> folderInsts = new HashMap<>();
        for (Map.Entry<Integer, Integer> e : instParent.entrySet()) {
            Integer owner = e.getValue();
            Integer fid = fname.containsKey(owner) ? owner : objFolder.get(owner);
            if (fid != null) {
                folderInsts.computeIfAbsent(fid, k -> new ArrayList<Integer>()).add(e.getKey());
                directInsts.merge(fid, 1, Integer::sum);
            }
        }

        Set<Integer> emitted = new HashSet<Integer>();
        for (Integer id : new TreeSet<Integer>(fname.keySet())) {
            String path = fullPathOf(id, fname, fparent);
            if (path.isEmpty()) continue;   // Root Folder'in kendisi
            int kids = childFolders.getOrDefault(id, 0);
            int nobj = directObjs.getOrDefault(id, 0);
            int nins = directInsts.getOrDefault(id, 0);
            Integer parent = fparent.get(id);
            String fk = fkind == null ? null : fkind.get(id);
            out.println("TFOLDER\t" + id + "\t" + (parent == null ? 0 : parent)
                        + "\t" + kids + "\t" + nobj + "\t" + nins + "\t" + oneLine(path)
                        + "\t" + (fk == null ? "Folder" : fk));
            Map<String, Integer> km = kinds.get(id);
            if (km != null)
                for (Map.Entry<String, Integer> e : km.entrySet())
                    out.println("TKIND\t" + id + "\t" + e.getKey() + "\t" + e.getValue());
            emitIds("TOID", id, objIds.get(id));
            emitIds("TINST", id, folderInsts.get(id));
            emitted.add(id);
        }

        // KOKSUZ NESNELER. Yukaridaki dongu yalniz YAYILAN klasorleri dolasir;
        // ebeveyni bilinen bir klasor olmayan ya da ebeveyni yol uretmeyen
        // (Root Folder'in kendisi gibi) nesneler sessizce dusuyordu.
        //
        // Olculdu (15.12.2026): laboratuvarda 162 nesne tarandi, 39 klasor
        // yayildi, klasorlere 119 nesne atandi -> 4 nesne hicbir pakete
        // girmiyordu ve hicbir yerde gorunmuyordu. Kural "hicbir rapor
        // kacmasin" oldugu icin artik tek tek bildiriliyorlar.
        for (Map.Entry<Integer, List<Integer>> e : objIds.entrySet()) {
            if (emitted.contains(e.getKey())) continue;
            for (Integer oid : e.getValue()) {
                String k = objKind.get(oid);
                out.println("TORPHAN\t" + oid + "\t" + e.getKey()
                            + "\t" + (k == null ? "?" : k));
            }
        }
    }

    /**
     * Universe ve baglantilarin son degisim zamani: TAPP satirlari.
     *
     * Bunlar CI_APPOBJECTS'te durur; yukaridaki CI_INFOOBJECTS taramasi
     * onlari HIC gormez. Tam gocte raporlarin bagimliligi olarak gelirler;
     * "yalniz degisenleri tasi" kipinde ise kendi damgalariyla
     * degerlendirilmeleri gerekir (raporu degismeyen universe degismis
     * olabilir).
     *
     * Olculdu (laboratuvar, 18.12.2026): sorguda SI_KIND='DSL.Universe' eslesen
     * UNX icin getKind() "DSL.MetaDataFile" dondurur; ikisi de listede.
     * Okunamazsa goc DURMAZ - yalniz bilgi satiri yazilir.
     */
    private static void emitAppObjects(IInfoStore store) {
        int last = 0;
        int n = 0;
        try {
            while (true) {
                IInfoObjects objs = store.query(
                    "SELECT TOP " + PAGE + " SI_ID, SI_KIND, SI_UPDATE_TS, SI_NAME"
                    + " FROM CI_APPOBJECTS WHERE SI_KIND IN ('Universe',"
                    + "'DSL.Universe','DSL.MetaDataFile','CCIS.DataConnection',"
                    + "'CommonConnection') AND SI_ID>" + last
                    + " ORDER BY SI_ID ASC");
                if (objs == null || objs.isEmpty()) break;
                int page = 0;
                for (Object o : objs) {
                    IInfoObject io = (IInfoObject) o;
                    page++;
                    try {
                        int id = io.getID();
                        last = Math.max(last, id);
                        emitLine("TAPP", io, id, io.getKind());
                        n++;
                    } catch (Exception e) {
                        // tek nesne okunamadi: digerleri etkilenmesin
                    }
                }
                if (page < PAGE) break;
            }
            out.println("INFO " + n + " universe/baglanti tarandi.");
        } catch (SDKException e) {
            out.println("INFO Universe/baglanti tarihleri okunamadi: "
                        + oneLine(e.getMessage()));
        }
    }

    /**
     * Nesnenin SON DEGISIM zamanini yazar: TTS &lt;id&gt; &lt;epochMs&gt; &lt;tur&gt; &lt;ad&gt;.
     *
     * Olculdu (laboratuvar, 18.12.2026): SI_UPDATE_TS java.util.Date olarak
     * gelir; yetki ekleme, tasima, yeniden adlandirma ve icerik degisikligi
     * onu ilerletir. Okunamazsa 0 yazilir - Python tarafi 0'i "bilinmiyor"
     * sayar ve nesneyi emniyet icin gonderir.
     */
    private static void emitTs(IInfoObject io, int id, String kind) {
        emitLine("TTS", io, id, kind);
    }

    private static void emitLine(String tag, IInfoObject io, int id, String kind) {
        long ms = 0L;
        try {
            Object v = io.properties().getProperty("SI_UPDATE_TS");
            Object val = (v instanceof com.crystaldecisions.sdk.properties.IProperty)
                    ? ((com.crystaldecisions.sdk.properties.IProperty) v).getValue() : v;
            if (val instanceof java.util.Date) ms = ((java.util.Date) val).getTime();
        } catch (Exception e) {
            // damga okunamadi: 0 kalir
        }
        String name = "";
        try { name = nz(io.getTitle()); } catch (Exception e) { name = ""; }
        out.println(tag + "\t" + id + "\t" + ms + "\t" + (kind == null ? "?" : kind)
                    + "\t" + oneLine(name).replace('\t', ' '));
    }

    // ---- mode=list: klasörleri (roll-up sayımla) listele -----------------

    private static void emitFolderList(List<Doc> docs, Map<Integer, String> fname,
                                       Map<Integer, Integer> fparent) {
        // 1) Rapor yolu ve tüm ata öneklerine roll-up sayım
        TreeMap<String, Integer> counts = new TreeMap<>();
        for (Doc d : docs) {
            String p = d.folderPath;
            if (p == null || p.isEmpty()) continue;
            String[] segs = p.split("/");
            StringBuilder sb = new StringBuilder();
            for (String s : segs) {
                if (s.isEmpty()) continue;
                if (sb.length() > 0) sb.append("/");
                sb.append(s);
                counts.merge(sb.toString(), 1, Integer::sum);
            }
        }
        // 2) Her klasörün TAM yolu -> klasör ID; rapor içerenleri (ID + sayım) yaz.
        //    (lcm_cli exportQuery'sinde si_ancestor='<id>' için ID gerekir.)
        TreeMap<String, Integer> pathToId = new TreeMap<>();
        for (Integer id : fname.keySet()) {
            String path = fullPathOf(id, fname, fparent);
            if (!path.isEmpty()) pathToId.putIfAbsent(path, id);
        }
        for (Map.Entry<String, Integer> e : pathToId.entrySet()) {
            Integer c = counts.get(e.getKey());
            if (c != null && c > 0)
                out.println("FOLDER " + c + " " + e.getValue() + " " + e.getKey());
        }
    }

    /** Uzun ID listelerini 200'luk gruplar halinde yazar. */
    private static void emitIds(String tag, int folderId, List<Integer> ids) {
        if (ids == null || ids.isEmpty()) return;
        for (int i = 0; i < ids.size(); i += 200) {
            List<Integer> part = ids.subList(i, Math.min(ids.size(), i + 200));
            StringBuilder sb = new StringBuilder();
            for (Integer v : part) {
                if (sb.length() > 0) sb.append(',');
                sb.append(v);
            }
            out.println(tag + "\t" + folderId + "\t" + sb);
        }
    }

    /** Klasörün KENDİSİ dahil tam CMS yolu. */
    private static String fullPathOf(int id, Map<Integer, String> names,
                                     Map<Integer, Integer> parents) {
        LinkedList<String> parts = new LinkedList<>();
        Integer cur = id;
        Set<Integer> seen = new HashSet<>();
        while (cur != null && cur != 0 && names.containsKey(cur) && seen.add(cur)) {
            String n = names.get(cur);
            if (n != null && !n.isEmpty() && !"Root Folder".equals(n)) parts.addFirst(n);
            cur = parents.get(cur);
        }
        return String.join("/", parts);
    }

    private static boolean matchesFolder(String folderPath, List<String> filters) {
        String p = folderPath == null ? "" : folderPath;
        for (String f : filters) {
            if (f.isEmpty()) continue;
            if (p.equals(f) || p.startsWith(f + "/")) return true;
        }
        return false;
    }

    // ---- CMS sorguları ---------------------------------------------------

    /**
     * Klasor adi/ebeveyn/tur haritalarini doldurur.
     *
     * NEDEN SADECE 'Folder' DEGIL (olculdu, laboratuvar 16.12.2026):
     *   F 5921 1009 Folder          ~WebIntelligence
     *   O 1009   18 FavoritesFolder Administrator
     * Kullanicinin kisisel klasorunun SI_KIND'i 'Folder' DEGIL,
     * 'FavoritesFolder'. Yalniz 'Folder' sorgulandiginda 1009 haritaya
     * girmiyor, fullPathOf yukari yuruyemiyor ve ~WebIntelligence'in yolu
     * tek parcaya ("~WebIntelligence") dusuyordu. Sonuc: planda ayni ada
     * sahip onlarca ayirt edilemez satir, ve kisisel klasorlerdeki her
     * nesnenin "koksuz" sayilmasi (musteride 1289 nesne).
     *
     * Kategoriler (Category / PersonalCategory) BILEREK DISARIDA: onlar
     * icerme degil etiketleme hiyerarsisidir; yola karistirilirsa ayni
     * rapor iki ayri yerde gorunur.
     */
    private static void loadFolders(IInfoStore store, Map<Integer, String> names,
                                    Map<Integer, Integer> parents) throws SDKException {
        loadFolders(store, names, parents, null);
    }

    private static void loadFolders(IInfoStore store, Map<Integer, String> names,
                                    Map<Integer, Integer> parents,
                                    Map<Integer, String> kindOf) throws SDKException {
        int last = 0;
        while (true) {
            IInfoObjects objs = store.query(
                "SELECT TOP " + PAGE + " SI_ID, SI_NAME, SI_PARENT_ID, SI_KIND"
                + " FROM CI_INFOOBJECTS"
                + " WHERE SI_KIND IN ('Folder','FavoritesFolder')"
                + " AND SI_INSTANCE=0 AND SI_ID>" + last
                + " ORDER BY SI_ID ASC");
            if (objs == null || objs.isEmpty()) break;
            int n = 0;
            for (Object o : objs) {
                IInfoObject io = (IInfoObject) o;
                names.put(io.getID(), io.getTitle());
                parents.put(io.getID(), io.getParentID());
                if (kindOf != null) kindOf.put(io.getID(), io.getKind());
                last = Math.max(last, io.getID());
                n++;
            }
            if (n < PAGE) break;
        }
    }

    private static List<Doc> loadWebiDocs(IInfoStore store) throws SDKException {
        List<Doc> docs = new ArrayList<>();
        int last = 0;
        while (true) {
            IInfoObjects objs = store.query(
                "SELECT TOP " + PAGE + " SI_ID, SI_CUID, SI_NAME, SI_PARENT_ID, SI_UPDATE_TS"
                + " FROM CI_INFOOBJECTS WHERE SI_KIND='Webi' AND SI_INSTANCE=0 AND SI_ID>" + last
                + " ORDER BY SI_ID ASC");
            if (objs == null || objs.isEmpty()) break;
            int n = 0;
            for (Object o : objs) {
                IInfoObject io = (IInfoObject) o;
                Doc d = new Doc();
                d.id = io.getID();
                d.name = nz(io.getTitle());
                d.parentId = io.getParentID();
                try { d.cuid = nz(io.getCUID()); } catch (Exception e) { d.cuid = String.valueOf(d.id); }
                d.updateTs = propAsString(io, "SI_UPDATE_TS");
                docs.add(d);
                last = Math.max(last, io.getID());
                n++;
            }
            if (n < PAGE) break;
        }
        return docs;
    }

    // ---- Manifest --------------------------------------------------------

    private static Map<String, String> readManifestTs(Path root) {
        Map<String, String> m = new HashMap<>();
        Path p = root.resolve("manifest.json");
        if (!Files.exists(p)) return m;
        try {
            String s = new String(Files.readAllBytes(p), StandardCharsets.UTF_8);
            java.util.regex.Matcher mt = java.util.regex.Pattern
                    .compile("\"cuid\"\\s*:\\s*\"([^\"]*)\".*?\"updateTs\"\\s*:\\s*\"([^\"]*)\"")
                    .matcher(s);
            while (mt.find()) m.put(mt.group(1), mt.group(2));
        } catch (Exception ignore) {}
        return m;
    }

    private static void writeManifest(Path root, List<Doc> docs) {
        try (Writer w = Files.newBufferedWriter(root.resolve("manifest.json"),
                                                StandardCharsets.UTF_8)) {
            w.write("{\n \"reports\": [\n");
            for (int i = 0; i < docs.size(); i++) {
                Doc d = docs.get(i);
                w.write("  {\"cuid\": \"" + esc(d.cuid) + "\", \"name\": \"" + esc(d.name)
                        + "\", \"folder\": \"" + esc(d.folderPath) + "\", \"file\": \""
                        + esc(d.file) + "\", \"updateTs\": \"" + esc(d.updateTs) + "\"}"
                        + (i < docs.size() - 1 ? "," : "") + "\n");
            }
            w.write(" ]\n}\n");
        } catch (Exception e) {
            out.println("ERROR manifest yazilamadi: " + oneLine(e.getMessage()));
        }
    }

    // ---- Yardımcılar -----------------------------------------------------

    private static Map<String, String> readConfig() throws Exception {
        Map<String, String> cfg = new HashMap<>();
        BufferedReader br = new BufferedReader(
                new InputStreamReader(System.in, StandardCharsets.UTF_8));
        String line; boolean first = true;
        while ((line = br.readLine()) != null) {
            if (first) {
                if (!line.isEmpty() && line.charAt(0) == '﻿') line = line.substring(1);
                first = false;
            }
            int i = line.indexOf('=');
            if (i > 0) cfg.put(line.substring(0, i).trim().toLowerCase(), line.substring(i + 1));
        }
        return cfg;
    }

    private static List<String> splitPipe(String s) {
        List<String> out = new ArrayList<>();
        if (s == null) return out;
        for (String p : s.split("\\|")) { p = p.trim(); if (!p.isEmpty()) out.add(p); }
        return out;
    }

    private static String buildPath(int parentId, Map<Integer, String> names,
                                    Map<Integer, Integer> parents) {
        LinkedList<String> parts = new LinkedList<>();
        Integer cur = parentId;
        Set<Integer> seen = new HashSet<>();
        while (cur != null && cur != 0 && names.containsKey(cur) && seen.add(cur)) {
            String n = names.get(cur);
            if (n != null && !n.isEmpty() && !"Root Folder".equals(n)) parts.addFirst(n);
            cur = parents.get(cur);
        }
        return String.join("/", parts);
    }

    private static String sanitize(String s) {
        String r = s.replaceAll("[\\\\/:*?\"<>|]", "_").trim();
        while (r.endsWith(".")) r = r.substring(0, r.length() - 1);
        return r.length() > 120 ? r.substring(0, 120) : r;
    }

    private static String propAsString(IInfoObject io, String prop) {
        try {
            Object v = io.properties().getProperty(prop);
            if (v == null) return "";
            Object val = (v instanceof com.crystaldecisions.sdk.properties.IProperty)
                    ? ((com.crystaldecisions.sdk.properties.IProperty) v).getValue() : v;
            return val == null ? "" : String.valueOf(val);
        } catch (Exception e) { return ""; }
    }

    private static String req(Map<String, String> cfg, String k) {
        String v = cfg.get(k);
        if (v == null || v.trim().isEmpty()) throw new IllegalArgumentException("Eksik ayar: " + k);
        return v.trim();
    }

    private static int parseInt(String s, int def) {
        try { return Integer.parseInt(s.trim()); } catch (Exception e) { return def; }
    }

    private static String nz(String s) { return s == null ? "" : s; }
    private static String oneLine(String s) { return s == null ? "" : s.replaceAll("[\\r\\n]+", " "); }
    private static String esc(String s) {
        return s == null ? "" : s.replace("\\", "\\\\").replace("\"", "\\\"");
    }
}

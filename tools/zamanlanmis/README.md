# Zamanlanmış sağlık işi

Uygulamayı *"birinin açması gereken bir program"*dan *"kendiliğinden haber veren
bir sistem"*e çevirir. `Saglik-Raporu.ps1` gecelik çalışır, ortak depoya tarihli
bir anlık görüntü yazar, bir öncekiyle karşılaştırır ve dikkat gerektiren bir şey
varsa **çıkış kodu 2** ile biter.

## Elle deneme

```powershell
.\Saglik-Raporu.ps1 -Kaynak "D:\arsiv" -Depo "D:\bi\lineage.db" -Cikti "D:\bi\raporlar"
echo $LASTEXITCODE      # 0 = temiz · 2 = bulgu var
```

Üretilenler:

| Dosya | İçerik |
|-------|--------|
| `lineage-denetim-<tarih>.xlsx` | 8 sayfalık tam rapor (lineage, eşleşmeyenler, ölü nesneler, kalite denetimi…) |
| `ozet-<tarih>.txt` | Tek sayfalık özet — e-postaya gövde olarak konabilir |
| `lineage.db` | Ortak depo; her çalıştırmada bir anlık görüntü daha eklenir |

## Görev Zamanlayıcı'ya kaydetmek

Yönetici PowerShell'de:

```powershell
$eylem = New-ScheduledTaskAction -Execute "powershell.exe" `
  -Argument '-NoProfile -ExecutionPolicy Bypass -File "D:\BI-Inspector\tools\zamanlanmis\Saglik-Raporu.ps1" -Kaynak "D:\arsiv" -Depo "\\sunucu\bi\lineage.db" -Cikti "\\sunucu\bi\raporlar"'
$zaman = New-ScheduledTaskTrigger -Daily -At 03:00
Register-ScheduledTask -TaskName "WebI lineage saglik" -Action $eylem -Trigger $zaman `
  -Description "Gecelik lineage anlik goruntusu + kalite denetimi"
```

> **Not:** Görevin çalıştığı hesabın hem arşive hem ortak klasöre erişimi olmalı.
> CMS'ten indirme ya da universe içeriği okuma gerekiyorsa o hesabın SAP
> istemcisine de erişmesi gerekir.

## E-posta / Teams'e bağlamak

Betik bilinçli olarak **posta göndermiyor**: her kurumda yol farklı (SMTP relay,
Graph API, Teams webhook) ve kimlik bilgisi betiğe gömülmemeli. Bağlamak için
çıkış kodunu kullanın:

```powershell
& "D:\BI-Inspector\tools\zamanlanmis\Saglik-Raporu.ps1" -Kaynak … -Depo … -Cikti "D:\bi\rapor"
if ($LASTEXITCODE -eq 2) {
    $son = Get-ChildItem "D:\bi\rapor\ozet-*.txt" | Sort-Object LastWriteTime | Select-Object -Last 1
    # Kurumunuzun yöntemiyle gönderin — gövde: (Get-Content $son.FullName -Raw)
}
```

## Geçmişi sorgulamak

Depo biriktikçe:

```powershell
python -m webi_inspector.cli gecmis --depo "\\sunucu\bi\lineage.db" --trend
python -m webi_inspector.cli sorgu  --depo "\\sunucu\bi\lineage.db" `
  "SELECT table_name, column_name, COUNT(DISTINCT report) n FROM v_lineage WHERE snapshot_id=(SELECT MAX(id) FROM snapshot) GROUP BY 1,2 ORDER BY n DESC"
```

`lineage.db` bir SQLite dosyasıdır; Power BI ve DBeaver doğrudan bağlanabilir.
`v_lineage` görünümü zincirin tamamını tek satırda verir.

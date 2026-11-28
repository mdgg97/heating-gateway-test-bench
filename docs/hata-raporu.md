# Hata raporu (v0.1.0 → v0.2.0)

Projeyi kendim baştan sona çalıştırarak test ettim: Python 3.10, 3.11, 3.12 ve 3.13'te temiz bir sanal ortamda kurulum, ruff, pytest ve coverage çalıştırdım. CI'daki demo adımlarını da elle çalıştırdım. Bozuk M-Bus çerçeveleriyle 200.000 denemelik bir fuzz testi yaptım ve kenar durumlarını tek tek denedim.

v0.1.0'daki 32 testin hepsi geçiyordu, yani bu hataları mevcut testler yakalamıyordu. Aşağıdaki 8 hatanın her biri için ilgili teste bir regresyon kontrolü ekledim. Yeni testleri eski kodla çalıştırdığımda 5 test başarısız oldu, 6 test de hata verdi. Yeni kodla 36 testin hepsi geçiyor.

| # | Ciddiyet | Modül | Hata | Nasıl bulundu | Düzeltme | Test |
|---|---|---|---|---|---|---|
| 1 | **A** | `gateway.py` | **Yanlış "donmuş sayaç" alarmı.** Düşük güçte ve kısa sorgu aralığında (116 W, 2 s) enerji sayacı 1 Wh çözünürlüğü yüzünden her sorguda artmıyor. Gateway bunu donma sanıyordu: 20 sorguda 14 yanlış alarm. | Kenar durumu denemesi | Gateway artık bir saat (`clock`) kullanıyor. Raporlanan güçle "beklenen enerji"yi topluyor. Alarm ancak hem N sorgu boyunca değişim olmazsa hem de en az 10 Wh sayılmış olması gerekirse veriliyor. Ortak simülasyon zamanı için `SimClock` eklendi. | GW-05 |
| 2 | **A** | `heat_meter.py` | **Enerji sayacı taşmasında çökme.** 99.999.999 Wh'den sonra BCD kodlaması `ValueError` fırlatıyordu ve tüm bus işlemi çöküyordu. | Kenar durumu denemesi | Sayaç gerçek cihaz gibi 8 hanede başa dönüyor. Gateway başa dönmeyi "geri sayma" alarmı sanmıyor. | WMZ-04, GW-01 |
| 3 | **B** | `heat_meter.py` | **FCB'ye uyulmuyordu (EN 13757-2).** Master aynı FCB ile tekrar sorduğunda simülatör yeni veri üretiyor ve erişim numarasını artırıyordu. Standarda göre son yanıtın aynen tekrar gönderilmesi gerekir. | Standartla karşılaştırma | Son FCB ve son yanıt saklanıyor. Tekrar gelen istekte aynı yanıt dönüyor. SND_NKE bu hafızayı sıfırlıyor. | WMZ-05, GW-03 |
| 4 | **B** | `release_gate.py` | **SemVer ön sürüm sıralaması yanlıştı.** `2.0.0-rc.10` < `2.0.0-rc.2` çıkıyordu, çünkü metin olarak karşılaştırılıyordu. | Kenar durumu denemesi | SemVer §11'e göre: sayısal kısımlar sayı olarak, metinler metin olarak karşılaştırılıyor. Sayısal kısım metinden küçük sayılıyor. | RG-04 |
| 5 | **B** | `release_gate.py` | **Manifest'teki veri tipleri kontrol edilmiyordu.** `"version": 1.5` veya `"security_version": "3"` gibi değerler CLI'da çıkış kodu 2 yerine Python traceback'i ile çöküyordu. Manifest JSON listesi olduğunda da aynı durum vardı. | Kenar durumu denemesi | Tip kontrolü eklendi: alanlar string mi, sayılar 0 veya daha büyük tam sayı mı. `bool` ayrıca reddediliyor. Hatalı manifest artık `ManifestError` ve çıkış kodu 2 veriyor. | RG-05 |
| 6 | C | `release_gate.py` | Yüklü sürüm kontrolü raporda yalnızca hata olduğunda görünüyordu. Bu izlenebilirlik açısından eksikti. | Rapor incelemesi | `installed_version` kontrolü her zaman raporda listeleniyor. | RG-01 |
| 7 | B | `bus.py` | **Adres çakışması "yanıt yok" olarak görünüyordu.** İki sayaç aynı adresle yanıt verdiğinde bus `None` döndürüyordu. Gerçekte yanıtlar üst üste biniyor ve bozuk bir çerçeve oluşuyor. HIL checklist'teki D6 maddesi de buna göre yazılmıştı. | HIL checklist ile karşılaştırma | Bus artık yanıtları bit düzeyinde birleştiriyor. M-Bus'ta "Space" (0) baskın olduğu için bu bir AND işlemi. Gateway `checksum_error` veya `frame_error` alarmı veriyor. | GW-02 |
| 8 | C | `heat_meter.py` | Ters akışta (negatif debi) hacim sayacı geriye doğru sayıyordu. | Kenar durumu denemesi | Hacim sayacı yalnızca ileri yönde sayıyor. | WMZ-04 |

Ek iyileştirmeler:
- `ruff` sürümü `>=0.16,<0.17` olarak sabitlendi. Böylece CI, ruff'ın yeni bir sürümündeki yeni kurallar yüzünden aniden kırmızıya dönmez.
- Ruff kuralları açıkça seçildi: `E, F, I, UP, B`.
- Fuzz testinde 200.000 bozuk çerçeve denendi. `MBusError` dışında hiçbir beklenmeyen exception çıkmadı.
- RL için üretilen `rl_policy.h` gcc `-Wall -Wextra -Werror` ile hatasız derlendi. C'deki tablo okuma, Python'daki stratejiyle 300 rastgele durumda karşılaştırıldı ve hiç fark çıkmadı.

Ciddiyet sınıfları [test planındaki](testplan.md#5-fehlerklassen) gibidir. A: faturalandırmayla ilgili değer yanlış veya sistem çöküyor. B: işlev kısıtlı. C: kozmetik.

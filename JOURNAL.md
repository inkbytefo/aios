# TempleHarness geliştirme günlüğü

## 2026-12-03 · 05:13 TRT · Ön kontrol

- `inkbytefo/aios` deposu yalnızca ilk README commit’iyle açıldı (`621f62f`).
- Önceki kurulumdan TempleOS 5.03 ISO’su ve 1 GiB sanal boyutlu kurulu qcow2 bulundu. Kurulu diskin SHA-256 özeti `a8159629ab43ba8bce26e069b3255d85296887c9a4d62a7d2a0babebfefc62c4`. Arşivden daha önce alınmış kopya aynı özete sahip. QEMU 10.0.13 ve `qemu-img` önceki kurulumun yerel çalışma zamanı altında bulundu. `qemu-img check` kaynak imajı hatasız buldu. KVM aygıtı bulunmadığından testler TCG kullanacak.
- Kurulu disk olduğu gibi korunacak. Daemon kurulumunu bir üst katmanda yapıp bağımsız `gen_000` imajı çıkaracağım. Her boot kanıtı için görüntü QMP’den alınacak.

## 2026-12-03 · 05:15 TRT · Kurulu imajın ilk açılışı

QEMU diski BIOS üzerinden açtı. Kurulumdan kalan TempleOS MBR menüsü C veya D seçimini bekliyor. Bu bekleme, daemon daha yüklenmeden başlatmayı durduruyor. C bölümünü bir kez QMP üzerinden seçip daemon’ı kuracağım ve sonraki açılışlar için C’yi otomatik seçen önyükleme kodu kullanacağım.

![Kurulu imajın TempleOS önyükleme menüsü](screenshots/001_tos_fresh_boot.png)

## 2026-12-03 · 05:16 TRT · Bellek gereksinimi

C bölümü, çekirdeğin 128 MiB ile açılmadığını ve en az 512 MiB istediğini VGA’da bildirdi. Karşılaştırmalardaki VM belleğini bütün nesiller için 512 MiB olarak sabitledim.

![TempleOS çekirdeğinin bellek uyarısı](screenshots/002_stock_ram_requirement.png)

## 2026-12-03 · 05:16–05:19 TRT · Etkileşimsiz önyükleme ve kurulum denemesi

512 MiB ile orijinal çekirdek C bölümünden derleyicisini yükledi. Overlay’de MBR’nin ilk 440 baytı C bölümünün önyükleme kaydına geçecek biçimde değiştirildi. Bölüm tablosu ve disk kimliği korundu. Yeni QEMU süreci herhangi bir açılış tuşu beklemeden orijinal masaüstüne ulaştı.

![C bölümünden yüklenen orijinal çekirdek](screenshots/003_stock_loading_compiler.png)

![Etkileşimsiz boot sonrası orijinal masaüstü](screenshots/004_stock_desktop.png)

QMP üzerinden tek satırda girilen ilk UART yükleyicisi TempleOS derleyicisinde sözdizimi hatasına düştü. Daemon kaynağını FAT32 bölümü üzerinden çevrimdışı yerleştirip HolyC’yi boot sırasında VM’in kendi derleyicisine yükleteceğim. COM1 ve bütün kabul testleri gerçek VM’de yürütülecek.

![Klavye yükleyicisinin TempleOS hata ayıklayıcısına düşmesi](screenshots/005_keyboard_bootstrap_failure.png)

## 2026-12-03 · 05:20 TRT · HomeSys dosya seçimi

FAT32’ye yazılan `HomeSys.HC` ve daemon masaüstünde görüldü, ancak COM1 başlama bildirimi gelmedi. TempleOS’un `#include "~/HomeSys"` çözümlemesi önce `.HC.Z` adını arıyor. Ana dizinde o adla bulunan eski betik, `/Home` altındaki sıkıştırılmamış dosyadan önce seçildi. Açılış betiğini TempleOS’un kendi arşiv başlığıyla `/Home/HomeSys.HC.Z` olarak kuracağım.

![COM1 olmadan açılan masaüstünde iki dosyanın görünmesi](screenshots/006_homesys_lookup.png)

## 2026-12-03 · 05:22 TRT · Daemon derleme otopsisi

Daemon’ı kullanıcı pencerelerinden önce yükleyince ilk gerçek HolyC derleme hatası VGA’da görünür oldu. Bellek ölçümünde `CBlkPool.mem_free_lst` bir düğüm işaretçisi. Onu yapı gibi dereference eden ifadeyi düzelttim. Tekrar deneme temiz bir kurulum overlay’inde yapılacak.

![HolyC derleyicisinde bellek listesi üye hatası](screenshots/007_daemon_compile_autopsy.png)

## 2026-12-03 · 05:24 TRT · HolyC kontrol akışı

HolyC derleyicisi C’deki `continue` anahtar sözcüğünü tanımadı. Çerçeve tarayıcısı yeni başlığa açık bir etiketle dönüyor. QMP görüntüsü derleyicinin işaret ettiği konumu koruyor.

![HolyC derleyicisinin ifade hatası](screenshots/008_daemon_holyc_continue.png)

## 2026-12-03 · 05:25 TRT · İlk COM1 el sıkışması

Temiz kurulum overlay’i, hiçbir klavye girdisi olmadan diskten açılıp CRC32 doğrulamalı `PONG` döndürdü. İlk `PONG` yaklaşık 4.49 s, en büyük kesintisiz serbest blok 366.803.456 bayt ve o andaki zamanlayıcı listesi 4 görevdi. EXEC ve derleyici isteği döndü, ancak stdout boştu. TempleOS StdOut zincirinde önce çalışan DolDoc yakalayıcısı nedeniyle izleme kancası daha düşük öncelik numarasına alınacak.

![İlk gerçek COM1 el sıkışması sonrası TempleOS](screenshots/009_com1_daemon_ready.png)

## 2026-12-03 · 05:28 TRT · COM1 üzerinden stdout ve gerçek derleyici

StdOut kancası önce çalışan zincir konumuna alındı. Gerçek VM, `EXEC` ile derlenen ifadeden `answer=42` döndürdü. TempleOS derleyicisi kendi `Compiler.PRJ.Z` projesini geçici bir disk dosyasına 12,66 saniyede, 0 hata ve 0 uyarıyla derledi. Bu prova boyunca dosya imzası ve soğuk açılış kalıcılığı henüz birlikte sınanmadı. Tam kapı şimdi bağımsız altın imaj adayında iki yeni QEMU süreciyle çalışacak.

![Standart çıktı yakalaması çalışan COM1 daemon’ı](screenshots/010_com1_stdout_ready.png)

## 2026-12-03 · 05:29 TRT · Altın imaj kurulumu

Kurulu TempleOS diski üzerinden daemon içeren kurulum katmanı açılıyor.

## 2026-12-03 · 05:29 TRT · gen_000 · İlk soğuk açılış

PID 56. İlk doğrulanmış PONG 4513.006 ms.

![gen_000 · İlk soğuk açılış](screenshots/011_gen_000_cold_boot.png)

## 2026-12-03 · 05:29 TRT · gen_000 · HolyC derleyici doğrulaması

```text
Errs:0 Warns:0 Code:2BB9F Size:2F500
COMPILER=0 SIZE=193792 VALID=1
```

![gen_000 · HolyC derleyici doğrulaması](screenshots/012_gen_000_compiler.png)

## 2026-12-03 · 05:29 TRT · gen_000 · Kalıcılık ve fitness

Yeni PID 65 ile ikinci soğuk açılış 4319.043 ms. Disk nonce değeri birebir eşleşti.

```json
{
  "cold_boot_to_ready_ms": 4513.006,
  "free_ram_bytes": 349069312,
  "com1_rtt_ms": 0.497,
  "com1_throughput_kbps": 186.651,
  "com1_write_ms": 5488.158,
  "com1_read_ms": 129.691,
  "jit_loop_ms": 257.247,
  "active_task_count": 6
}
```

![gen_000 · Kalıcılık ve fitness](screenshots/013_gen_000_fitness.png)

## 2026-12-03 · 05:29 TRT · gen_000 · Altın imaj

Doğrulanmış bağımsız qcow2 salt okunur. SHA-256 `505e4b1c9a35cb4c12ee5099e3c64bd2c8d314d3ca841c26da929eea1f02206f`.

## 2026-12-03 · 05:29 TRT · Kaos testi · infinite_loop

gen_000 üzerinden geçici bir overlay açıyorum. COM1 watchdog süresi 2 saniye.

## 2026-12-03 · 05:29 TRT · Otopsi · infinite_loop

COM1 watchdog: timed out

[Adli kayıt](autopsies/infinite_loop/event.json)

![Otopsi · infinite_loop](screenshots/014_autopsy_infinite_loop.png)

## 2026-12-03 · 05:29 TRT · Kurtarma · infinite_loop

Bozuk katman atıldı. gen_000 üzerinden yeni PID 92 4662.74 ms içinde PONG ve geçerli JIT çıktısı verdi.

![Kurtarma · infinite_loop](screenshots/015_recovered_infinite_loop.png)

## 2026-12-03 · 05:29 TRT · Kaos testi · triple_fault

gen_000 üzerinden geçici bir overlay açıyorum. COM1 watchdog süresi 2 saniye.

## 2026-12-03 · 05:30 TRT · Otopsi · triple_fault

COM1 watchdog: timed out

[Adli kayıt](autopsies/triple_fault/event.json)

![Otopsi · triple_fault](screenshots/016_autopsy_triple_fault.png)

## 2026-12-03 · 05:30 TRT · Kurtarma · triple_fault

Bozuk katman atıldı. gen_000 üzerinden yeni PID 115 4240.464 ms içinde PONG ve geçerli JIT çıktısı verdi.

![Kurtarma · triple_fault](screenshots/017_recovered_triple_fault.png)

## 2026-12-03 · 05:30 TRT · Faz 1 kabulü ve gen_001 hipotezi

Altın imaj iki ayrı QEMU sürecinde açıldı. CRC reddi, stdout’lu EXEC, MAlloc/Free, disk kalıcılığı, derleyicinin kendini derlemesi ve iki watchdog kurtarması geçti. Triple fault otopsisinde QMP `SHUTDOWN/guest-reset` kaydetti.

`gen_001` için `HomeSys` artık iki kullanıcı oturumunu ve otomatik tamamlama sözlüğünü başlatmayacak. Tanılama amacıyla oturum fonksiyonları korunacak. Beklenti boşta görev sayısının düşmesi ve daha büyük serbest bellek bloğu.

## 2026-12-03 · 05:30 TRT · gen_001 · İlk soğuk açılış

PID 28. İlk doğrulanmış PONG 4287.38 ms.

![gen_001 · İlk soğuk açılış](screenshots/018_gen_001_cold_boot.png)

## 2026-12-03 · 05:30 TRT · gen_001 · HolyC derleyici doğrulaması

```text
Errs:0 Warns:0 Code:2BB9F Size:2F500
COMPILER=0 SIZE=193792 VALID=1
```

![gen_001 · HolyC derleyici doğrulaması](screenshots/019_gen_001_compiler.png)

## 2026-12-03 · 05:30 TRT · gen_001 · Kalıcılık ve fitness

Yeni PID 37 ile ikinci soğuk açılış 4384.983 ms. Disk nonce değeri birebir eşleşti.

```json
{
  "cold_boot_to_ready_ms": 4287.38,
  "free_ram_bytes": 367397376,
  "com1_rtt_ms": 0.559,
  "com1_throughput_kbps": 426.419,
  "com1_write_ms": 2111.984,
  "com1_read_ms": 347.045,
  "jit_loop_ms": 358.479,
  "active_task_count": 3
}
```

![gen_001 · Kalıcılık ve fitness](screenshots/020_gen_001_fitness.png)

## 2026-12-03 · 05:30 TRT · gen_001 · Terfi

SHA-256 `c2f6c318ebfc1a2a18e65e3d433b2c1900b2f41db4533bd9f9180331e4fcaea5`.

## 2026-12-03 · 05:31 TRT · gen_002 · Hipotez

Pencere yöneticisi ve duvar kâğıdı kaldırılacak. Daemon VGA telemetrisini kendi boşta döngüsünde çizecek.

## 2026-12-03 · 05:32 TRT · Otopsi · gen_002_first_boot

timed out

[Adli kayıt](autopsies/gen_002_first_boot/event.json)

![Otopsi · gen_002_first_boot](screenshots/021_autopsy_gen_002_first_boot.png)

## 2026-12-03 · 05:32 TRT · gen_002 · Reddedildi

Overlay atıldı. Sağlıklı nesil gen_001.

## 2026-12-03 · 05:32 TRT · gen_002 ilk deneme otopsisi

COM1 hazır bildirimi sonrası telemetri, ilk çizimde başlatılmamış canvas işaretçisini dereference etti. VGA’da `ThDashboard+0x108` page fault ve QMP register dökümü görüldü. HolyC’de bu global değerlerin sıfırlanacağı varsayımı kaldırıldı. Canvas, sayaçlar ve callback açık başlangıç değerleri alıyor.

## 2026-12-03 · 05:32 TRT · gen_002 · Hipotez

Pencere yöneticisi ve duvar kâğıdı kaldırılacak. Daemon VGA telemetrisini kendi boşta döngüsünde çizecek.

## 2026-12-03 · 05:32 TRT · gen_002 · İlk soğuk açılış

PID 23. İlk doğrulanmış PONG 3948.079 ms.

![gen_002 · İlk soğuk açılış](screenshots/022_gen_002_cold_boot.png)

## 2026-12-03 · 05:32 TRT · gen_002 · HolyC derleyici doğrulaması

```text
Errs:0 Warns:0 Code:2BB9F Size:2F500
COMPILER=0 SIZE=193792 VALID=1
```

![gen_002 · HolyC derleyici doğrulaması](screenshots/023_gen_002_compiler.png)

## 2026-12-03 · 05:32 TRT · gen_002 · Kalıcılık ve fitness

Yeni PID 31 ile ikinci soğuk açılış 4008.463 ms. Disk nonce değeri birebir eşleşti.

```json
{
  "cold_boot_to_ready_ms": 3948.079,
  "free_ram_bytes": 367448064,
  "com1_rtt_ms": 0.366,
  "com1_throughput_kbps": 457.405,
  "com1_write_ms": 2067.915,
  "com1_read_ms": 224.533,
  "jit_loop_ms": 173.039,
  "active_task_count": 2
}
```

![gen_002 · Kalıcılık ve fitness](screenshots/024_gen_002_fitness.png)

## 2026-12-03 · 05:32 TRT · gen_002 · Terfi

gen_001 üzerinden doğrulanmış qcow2. SHA-256 `404a8c0b2813bdcfd623bdb1a89505963365c8bf1a95e373e040e7ba47ff1279`.

## 2026-12-03 · 05:33 TRT · gen_003 · Hipotez

Bir çerçevede 128 bağımsız HolyC JIT bloğuna izin vererek 100 bloklu iş yükünde seri round trip sayısını azaltacağım.

## 2026-12-03 · 05:33 TRT · gen_003 · İlk soğuk açılış

PID 21. İlk doğrulanmış PONG 4202.365 ms.

![gen_003 · İlk soğuk açılış](screenshots/025_gen_003_cold_boot.png)

## 2026-12-03 · 05:33 TRT · gen_003 · HolyC derleyici doğrulaması

```text
Errs:0 Warns:0 Code:2BB9F Size:2F500
COMPILER=0 SIZE=193792 VALID=1
```

![gen_003 · HolyC derleyici doğrulaması](screenshots/026_gen_003_compiler.png)

## 2026-12-03 · 05:33 TRT · gen_003 · Kalıcılık ve fitness

Yeni PID 29 ile ikinci soğuk açılış 4010.401 ms. Disk nonce değeri birebir eşleşti.

```json
{
  "cold_boot_to_ready_ms": 4202.365,
  "free_ram_bytes": 367440384,
  "com1_rtt_ms": 0.393,
  "com1_throughput_kbps": 480.555,
  "com1_write_ms": 2054.71,
  "com1_read_ms": 127.3,
  "jit_loop_ms": 130.19,
  "jit_transport": "batch",
  "active_task_count": 2
}
```

![gen_003 · Kalıcılık ve fitness](screenshots/027_gen_003_fitness.png)

## 2026-12-03 · 05:33 TRT · gen_003 · Terfi

gen_002 üzerinden doğrulanmış qcow2. SHA-256 `6255325f25b104ce6e3ef7bbd445c131270c2dc843b1d9b3a64aeb968966e6b7`.

## 2026-12-03 · 05:34 TRT · gen_004 · Hipotez

Çekirdeğe sorgulanabilen 8 MiB disk önbelleği bütçesi eklenecek. BootHDIns ile disk önyükleme kaydı yenilenecek.

## 2026-12-03 · 05:34 TRT · BootHDIns · Sistem derlemesi

```text
Errs:0 Warns:0 Code:2BB9F Size:2F500
PrsFun PrsGlblVarLst PrsStmt &LexStmt2Bin $RED$$BK,1$WARNING:$FG$$BK,0$ Unused var
 $LK,"FL:C:/Kernel/BlkDev/DskDirA.HC.Z,1"$ 'bd' in 'BlkDevsInitAll'
Errs:0 Warns:0 Code:29930 Size:2E4F0
Copying /Kernel/Kernel.BIN.Z to /Kernel.BIN.C
Del Kernel.BIN.Z
Modifying partition boot record.

Previous KERNEL=189808:FFFFFFFFFEDF42A3
New KERNEL=189680:FFFFFFFFC95D634B
```

![BootHDIns · Sistem derlemesi](screenshots/028_gen_004_boothdins.png)

## 2026-12-03 · 05:34 TRT · gen_004 · İlk soğuk açılış

PID 24. İlk doğrulanmış PONG 4079.961 ms.

![gen_004 · İlk soğuk açılış](screenshots/029_gen_004_cold_boot.png)

## 2026-12-03 · 05:34 TRT · gen_004 · HolyC derleyici doğrulaması

```text
Errs:0 Warns:0 Code:2BB9F Size:2F500
COMPILER=0 SIZE=193792 VALID=1
```

![gen_004 · HolyC derleyici doğrulaması](screenshots/030_gen_004_compiler.png)

## 2026-12-03 · 05:34 TRT · gen_004 · Kalıcılık ve fitness

Yeni PID 33 ile ikinci soğuk açılış 4056.549 ms. Disk nonce değeri birebir eşleşti.

```json
{
  "cold_boot_to_ready_ms": 4079.961,
  "free_ram_bytes": 493761536,
  "com1_rtt_ms": 0.433,
  "com1_throughput_kbps": 486.211,
  "com1_write_ms": 2039.578,
  "com1_read_ms": 117.051,
  "jit_loop_ms": 148.355,
  "jit_transport": "batch",
  "active_task_count": 2
}
```

![gen_004 · Kalıcılık ve fitness](screenshots/031_gen_004_fitness.png)

## 2026-12-03 · 05:34 TRT · gen_004 · Reddedildi

Overlay atıldı. Sağlıklı nesil gen_003.

## 2026-12-03 · 05:35 TRT · gen_004 sembol doğrulaması

İlk `BootHDIns` denemesi derleyiciyi ve çekirdeği yeniden derledi, bölüm önyükleme kaydını yazdı ve iki soğuk açılıştan geçti. Serbest blok 493.761.536 bayta çıktı. Üçüncü süreçteki JIT kontrolü, prototip bildirilmediği için çekirdek dışa aktarımından 8 MiB dönüş değeri yerine sembolün adresini (199.776) okudu. Overlay reddedildi. İkinci denemede guest daemon sembolü HolyC derleyicisine fonksiyon prototipiyle tanıtacak ve kanıt kodu açık çağrı yapacak.

## 2026-12-03 · 05:35 TRT · gen_004 · Hipotez

Çekirdeğe sorgulanabilen 8 MiB disk önbelleği bütçesi eklenecek. BootHDIns ile disk önyükleme kaydı yenilenecek.

## 2026-12-03 · 05:36 TRT · BootHDIns · Sistem derlemesi

```text
Errs:0 Warns:0 Code:2BB9F Size:2F500
PrsFun PrsGlblVarLst PrsStmt &LexStmt2Bin $RED$$BK,1$WARNING:$FG$$BK,0$ Unused var
 $LK,"FL:C:/Kernel/BlkDev/DskDirA.HC.Z,1"$ 'bd' in 'BlkDevsInitAll'
Errs:0 Warns:0 Code:29930 Size:2E4F0
Copying /Kernel/Kernel.BIN.Z to /Kernel.BIN.C
Del Kernel.BIN.Z
Modifying partition boot record.

Previous KERNEL=189808:FFFFFFFFFEDF42A3
New KERNEL=189680:FFFFFFFF43EF952F
```

![BootHDIns · Sistem derlemesi](screenshots/032_gen_004_boothdins.png)

## 2026-12-03 · 05:36 TRT · gen_004 · İlk soğuk açılış

PID 23. İlk doğrulanmış PONG 3965.636 ms.

![gen_004 · İlk soğuk açılış](screenshots/033_gen_004_cold_boot.png)

## 2026-12-03 · 05:36 TRT · gen_004 · HolyC derleyici doğrulaması

```text
Errs:0 Warns:0 Code:2BB9F Size:2F500
COMPILER=0 SIZE=193792 VALID=1
```

![gen_004 · HolyC derleyici doğrulaması](screenshots/034_gen_004_compiler.png)

## 2026-12-03 · 05:36 TRT · gen_004 · Kalıcılık ve fitness

Yeni PID 32 ile ikinci soğuk açılış 3968.662 ms. Disk nonce değeri birebir eşleşti.

```json
{
  "cold_boot_to_ready_ms": 3965.636,
  "free_ram_bytes": 493760512,
  "com1_rtt_ms": 0.397,
  "com1_throughput_kbps": 479.891,
  "com1_write_ms": 2063.456,
  "com1_read_ms": 121.572,
  "jit_loop_ms": 128.74,
  "jit_transport": "batch",
  "active_task_count": 2
}
```

![gen_004 · Kalıcılık ve fitness](screenshots/035_gen_004_fitness.png)

## 2026-12-03 · 05:36 TRT · gen_004 · Çekirdek sembolü

Yeni QEMU süreci, çekirdeğin ThKernelCacheBudget sembolünden 8.388.608 bayt okudu.

![gen_004 · Çekirdek sembolü](screenshots/036_gen_004_kernel_symbol.png)

## 2026-12-03 · 05:36 TRT · gen_004 · Terfi

gen_003 üzerinden doğrulanmış qcow2. SHA-256 `e0a65736da9ed4601741039e3ac03477c7ffff798756521d218e1a62b1ab0fc9`.

## 2026-12-03 · 05:36 TRT · gen_005 · Hipotez

Adla çağrılan canlı araç kayıt defteri, derlemesiz çağrı başına gecikmeyi düşürecek.

## 2026-12-03 · 05:36 TRT · gen_005 · İlk soğuk açılış

PID 72. İlk doğrulanmış PONG 4165.725 ms.

![gen_005 · İlk soğuk açılış](screenshots/037_gen_005_cold_boot.png)

## 2026-12-03 · 05:36 TRT · gen_005 · HolyC derleyici doğrulaması

```text
Errs:0 Warns:0 Code:2BB9F Size:2F500
COMPILER=0 SIZE=193792 VALID=1
```

![gen_005 · HolyC derleyici doğrulaması](screenshots/038_gen_005_compiler.png)

## 2026-12-03 · 05:36 TRT · gen_005 · Kalıcılık ve fitness

Yeni PID 80 ile ikinci soğuk açılış 4150.699 ms. Disk nonce değeri birebir eşleşti.

```json
{
  "cold_boot_to_ready_ms": 4165.725,
  "free_ram_bytes": 493743616,
  "com1_rtt_ms": 0.445,
  "com1_throughput_kbps": 451.177,
  "com1_write_ms": 2201.903,
  "com1_read_ms": 122.188,
  "jit_loop_ms": 142.952,
  "jit_transport": "batch",
  "active_task_count": 2,
  "native_tool_ms": 0.742,
  "jit_tool_ms": 2.883
}
```

![gen_005 · Kalıcılık ve fitness](screenshots/039_gen_005_fitness.png)

## 2026-12-03 · 05:36 TRT · gen_005 · Terfi

gen_004 üzerinden doğrulanmış qcow2. SHA-256 `b8096a8609f81b3a85be1d7aaadd213bf5474afe8d829a32badbd4eba5177962`.

## 2026-12-03 · 05:37 TRT · gen_005 · İlk soğuk açılış

PID 10. İlk doğrulanmış PONG 4135.05 ms.

![gen_005 · İlk soğuk açılış](screenshots/040_gen_005_cold_boot.png)

## 2026-12-03 · 05:37 TRT · gen_005 · HolyC derleyici doğrulaması

```text
Errs:0 Warns:0 Code:2BB9F Size:2F500
COMPILER=0 SIZE=193792 VALID=1
```

![gen_005 · HolyC derleyici doğrulaması](screenshots/041_gen_005_compiler.png)

## 2026-12-03 · 05:37 TRT · gen_005 · Kalıcılık ve fitness

Yeni PID 19 ile ikinci soğuk açılış 4071.861 ms. Disk nonce değeri birebir eşleşti.

```json
{
  "cold_boot_to_ready_ms": 4135.05,
  "free_ram_bytes": 493743616,
  "com1_rtt_ms": 0.421,
  "com1_throughput_kbps": 480.688,
  "com1_write_ms": 2027.72,
  "com1_read_ms": 153.689,
  "jit_loop_ms": 151.942,
  "jit_transport": "batch",
  "active_task_count": 2,
  "native_tool_ms": 0.834,
  "jit_tool_ms": 2.984
}
```

![gen_005 · Kalıcılık ve fitness](screenshots/042_gen_005_fitness.png)

## 2026-12-03 · 05:37 TRT · Kaos testi · infinite_loop

gen_005 üzerinden geçici bir overlay açıyorum. COM1 watchdog süresi 2 saniye.

## 2026-12-03 · 05:37 TRT · Otopsi · infinite_loop_2

COM1 watchdog: timed out

[Adli kayıt](autopsies/infinite_loop_2/event.json)

![Otopsi · infinite_loop_2](screenshots/043_autopsy_infinite_loop_2.png)

## 2026-12-03 · 05:37 TRT · Kurtarma · infinite_loop

Bozuk katman atıldı. gen_005 üzerinden yeni PID 42 4031.066 ms içinde PONG ve geçerli JIT çıktısı verdi.

![Kurtarma · infinite_loop](screenshots/044_recovered_infinite_loop.png)

## 2026-12-03 · 05:37 TRT · Kaos testi · triple_fault

gen_005 üzerinden geçici bir overlay açıyorum. COM1 watchdog süresi 2 saniye.

## 2026-12-03 · 05:37 TRT · Otopsi · triple_fault_2

COM1 watchdog: timed out

[Adli kayıt](autopsies/triple_fault_2/event.json)

![Otopsi · triple_fault_2](screenshots/045_autopsy_triple_fault_2.png)

## 2026-12-03 · 05:37 TRT · Kurtarma · triple_fault

Bozuk katman atıldı. gen_005 üzerinden yeni PID 65 4143.476 ms içinde PONG ve geçerli JIT çıktısı verdi.

![Kurtarma · triple_fault](screenshots/046_recovered_triple_fault.png)

## 2026-12-03 · 05:37 TRT · gen_005 · QMP snapshot

Geçici overlay üzerinde savevm/loadvm RAM durumunu 93’ten 17’ye döndürdü.

![gen_005 · QMP snapshot](screenshots/047_gen_005_qmp_snapshot.png)

## 2026-12-03 · 05:39 TRT · gen_005 · QMP system_reset

QMP isteği `SHUTDOWN/host-qmp-system-reset` üretti. `-no-reboot` ve `shutdown=pause` VM’i inceleme için bekletti.

![gen_005 · QMP system_reset](screenshots/048_gen_005_qmp_reset.png)

## 2026-12-03 · 05:39 TRT · Son doğrulama

Altı qcow2 dosyası `qemu-img check` kontrolünde hatasız. Salt okunur izinleri ve SHA-256 özetleri nesil bildirimiyle eşleşti. Son nesil yeniden kurulan iki gerçek QEMU sürecinde 4.135,050 ms ilk PONG ile kabul kapısını geçti. Sonsuz döngü ve triple fault testleri son nesilde de otomatik toparlandı. Stok masaüstü ile son VGA telemetrisi arasındaki değişen piksel oranı %96,62. Günlük 48 QMP ekran görüntüsünün tamamını içeriyor.

[Terfi ölçümleri](FITNESS.md) · [Son triple fault otopsisi](autopsies/triple_fault_2/event.json)

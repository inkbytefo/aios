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

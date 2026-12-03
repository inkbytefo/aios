# TempleHarness / Temple AI-OS

TempleOS 5.03 üzerinde COM1 ile çalışan HolyC çalışma ortamı. Host, gerçek QEMU süreçlerinden tanılama ve görüntü alır. Disk değişiklikleri qcow2 overlay’lerinde denenir. Son doğrulanmış nesil `gen_005`.

![Temple AI-OS gen_005 telemetri ekranı](screenshots/039_gen_005_fitness.png)

[Fitness tablosu](FITNESS.md) · [Kronolojik günlük](JOURNAL.md) · [Triple fault raporu](autopsies/triple_fault/event.json)

## Çalıştırma

Doğrulama Linux x86-64, Python 3.12, QEMU 10.0.13 ve TCG ile yapıldı. Hostta `qemu-system-x86_64`, `qemu-img`, `qemu-io`, GNU `as` ve `objcopy` gerekir. Farklı kurulum dizinleri için `TEMPLE_QEMU`, `TEMPLE_QEMU_IMG` ve isteğe bağlı `TEMPLE_QEMU_FIRMWARE` kullanılabilir.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

Hazır imaj arşivinin içeriğini `state/` altına çıkar. Linux’ta disk modunu ve özeti doğrula.

```sh
chmod a-w state/gen_*.qcow2
(cd state && sha256sum -c SHA256SUMS.txt)
python -m templeharness status
python -m templeharness tools gen_005
python -m templeharness tool gen_005 SYS.CACHE
python -m templeharness exec gen_005 '"answer=%d\n",6*7;'
python -m templeharness batch gen_005 '"first=%d\n",1;' '"second=%d\n",2;'
```

Yeniden üretmek için ilk FAT32 bölümü C olan kurulu TempleOS 5.03 qcow2 diski kullan. Bu çalışmada bulunan stok diskin SHA-256 özeti `a8159629ab43ba8bce26e069b3255d85296887c9a4d62a7d2a0babebfefc62c4`. Kurulum, canlı VM başlamadan önce stok diskin overlay’ine HomeSys daemon’ını ve etkileşimsiz MBR geçişini yazar.

```sh
python -m templeharness setup /path/to/TempleOS-5.03.qcow2
python -m templeharness chaos gen_000
for gen in gen_001 gen_002 gen_003 gen_004 gen_005; do
  python -m templeharness evolve "$gen" || break
done
```

Kendi adayın için `branch gen_006`, `apply gen_006 --file C:/Home/Example.HC Example.HC` ve `promote gen_006` kullanılır. `apply` da dosyayı guest’ten okuyarak yazımı doğrular. `exec`, `read`, `mem`, `batch`, `tools` ve `tool` tek kullanımlık çalışma overlay’inde çalışır. Kalıcı değişiklikler için yazılabilir aday kullanılır. `verify` seçilen nesli yeniden ölçer. `chaos` yetkili guest test diskinde iki hata enjekte eder ve sağlıklı nesilden yeni süreç açar.

## Mimari

- `vm_runtime`, bir vCPU ve 512 MiB TCG VM’i yönetir. QEMU `-net none`, `-no-reboot` ve `-display none` ile çalışır. COM1 ve QMP yalnızca `127.0.0.1` TCP soketlerine bağlanır. RAM snapshot işlemleri geçici overlay üzerinde doğrulandı. `system_reset`, `-no-reboot` altında QMP `SHUTDOWN` olayı üretip VM’i inceleme için duraklatır.
- `generation_manager`, backing dosyalarının SHA-256 özetlerini ve yazma izinlerini doğrular. Adayı ayrı süreçlerde soğuk açan kapı, başlangıçtaki PONG için 15 saniye ve ilk açılışın JIT, disk ve derleyici kabulü için toplam 30 saniye kullanır. İkinci süreç nonce değerini diskten okur. Başarısız adayın overlay’i atılır ve sağlıklı ebeveyn yeniden açılır.
- `vision`, QMP PPM dökümünü kayıpsız RGB PNG’ye çevirir ve aynı boyuttaki iki karede değişen piksel oranını hesaplar. Journal ve otopsi modülleri görüntü, register, QMP olayları ve son COM1 verisini kaydeder.
- `Session`, Python içinde standart giriş noktasıdır. Bir MCP adaptörü `execute`, `execute_batch`, `read`, `write`, `memory`, `list_tools` ve `call_tool` metotlarını kullanabilir.

### Son guest

`gen_001` iki kullanıcı oturumunu ve otomatik tamamlama sözlüğünü açılıştan çıkardı. `gen_002` pencere yöneticisini ve duvar kâğıdını kaldırdı. `gen_003` bir seri işlemde 128’e kadar bağımsız HolyC bloğu derleyip çalıştırabilir. `gen_004`, `BootHDIns` ile derlenmiş ve diskten açılan çekirdeğe sorgulanabilir, 8 MiB disk önbelleği bütçesi ekledi. Aynı nesil 640×480 framebuffer’ı COM1, bellek ve görev telemetrisi için kullanır. `gen_005` adla çağrılabilen canlı araç kayıt defterini ekledi. Açılış araçları `SYS.MEM`, `SYS.TASKS` ve `SYS.CACHE`. Guest HolyC kodu `ThRegisterTool` ile mevcut oturumda bir araç bağlayabilir.

### COM1 çerçevesi

İstek `TH`, cevap `TR` ile başlar. Ardından bir bayt opcode veya status, dört bayt uzunluk ve dört bayt IEEE CRC32 gelir. Tamsayılar little-endian. CRC opcode ve uzunluğu da kapsar. Host başlık ve en fazla 16 baytlık her istek parçasından sonra ACK bekler. Yanıt uzunluğu en fazla 131.072 bayttır. `PING` (1), `EXEC` (2), `READ` (3), `WRITE` (4), `MEM` (5), `BATCH` (6), `TOOL` (7) ve `TOOL_LIST` (8) aynı çerçeveyi kullanır. `BATCH` yanıtı blokların stdout’unu giriş sırasına göre birleştirir.

Kaynak temel sürümü Terry A. Davis’in TempleOS 5.03’üdür. Kod çalıştırma, guest içindeki ring-0 yetkisiyle gerçekleşir.

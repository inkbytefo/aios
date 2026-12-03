# TempleHarness / Temple AI-OS

TempleOS 5.03 üzerinde COM1 ile çalışan HolyC çalışma ortamı. Host, gerçek QEMU süreçlerinden tanılama ve görüntü alır. Disk değişiklikleri qcow2 overlay’lerinde denenir. Son doğrulanmış nesil `gen_010`.

![Temple AI-OS gen_010 MiniLM kokpiti](screenshots/122_gen_010_minilm.png)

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
python -m templeharness mem gen_009
python -m templeharness state-dump gen_009
python -m templeharness exec gen_009 '"answer=%d\n",6*7;' --timeout-ms 150
python -m templeharness batch gen_009 '"first=%d\n",1;' '"second=%d\n",2;'
python -m templeharness arena-info gen_009
python -m templeharness arena-reset gen_009
python -m templeharness --ram 512 mem gen_005
```

Yeniden üretmek için ilk FAT32 bölümü C olan kurulu TempleOS 5.03 qcow2 diski kullan. Bu çalışmada bulunan stok diskin SHA-256 özeti `a8159629ab43ba8bce26e069b3255d85296887c9a4d62a7d2a0babebfefc62c4`. Kurulum, canlı VM başlamadan önce stok diskin overlay’ine HomeSys daemon’ını ve etkileşimsiz MBR geçişini yazar.

```sh
python -m templeharness setup /path/to/TempleOS-5.03.qcow2
python -m templeharness chaos gen_000
for gen in gen_001 gen_002 gen_003 gen_004 gen_005 gen_006 gen_007 gen_008 gen_009; do
  python -m templeharness evolve "$gen" || break
done
```

Kendi adayın için `branch gen_011`, `apply gen_011 --file C:/Home/Example.HC Example.HC` ve `promote gen_011` kullanılır. `apply` da dosyayı guest’ten okuyarak yazımı doğrular. `exec`, `read`, `mem`, `batch`, `tools` ve `tool` tek kullanımlık çalışma overlay’inde çalışır. Kalıcı değişiklikler için yazılabilir aday kullanılır. `verify` seçilen nesli yeniden ölçer. `chaos` yetkili guest test diskinde iki hata enjekte eder ve sağlıklı nesilden yeni süreç açar.

## Mimari

- `vm_runtime`, bir vCPU ve varsayılan 2048 MiB RAM ile bir TCG VM’i yönetir. QEMU `-net none`, `-no-reboot` ve `-display none` ile çalışır. COM1 ve QMP yalnızca `127.0.0.1` TCP soketlerine bağlanır. RAM snapshot işlemleri geçici overlay üzerinde doğrulandı. `system_reset`, `-no-reboot` altında QMP `SHUTDOWN` olayı üretip VM’i inceleme için duraklatır.
- `generation_manager`, backing dosyalarının SHA-256 özetlerini ve yazma izinlerini doğrular. Adayı ayrı süreçlerde soğuk açan kapı, başlangıçtaki PONG için 15 saniye ve ilk açılışın JIT, disk ve derleyici kabulü için toplam 30 saniye kullanır. Faz 3’te iki süreçte de PING, JIT ve derleyici derlemesi doğrulanır. İkinci süreç nonce değerini diskten okur. Faz 3 imajlarının her biri `gen_005.qcow2` dosyasına doğrudan bağlıdır. Başarısız adayın overlay’i atılır ve sağlıklı ebeveyn yeniden açılır.
- `vision`, QMP PPM dökümünü kayıpsız RGB PNG’ye çevirir ve aynı boyuttaki iki karede değişen piksel oranını hesaplar. Journal ve otopsi modülleri görüntü, register, QMP olayları ve son COM1 verisini kaydeder.
- `Session`, Python içinde standart giriş noktasıdır. Bir MCP adaptörü `execute`, `execute_batch`, `read`, `write`, `memory`, `list_tools` ve `call_tool` metotlarını kullanabilir.

### Son guest

`gen_001` iki kullanıcı oturumunu ve otomatik tamamlama sözlüğünü açılıştan çıkardı. `gen_002` pencere yöneticisini ve duvar kâğıdını kaldırdı. `gen_003` bir seri işlemde 128’e kadar bağımsız HolyC bloğu derleyip çalıştırabilir. `gen_004`, `BootHDIns` ile derlenmiş ve diskten açılan çekirdeğe sorgulanabilir, 8 MiB disk önbelleği bütçesi ekledi. Aynı nesil 640×480 framebuffer’ı COM1, bellek ve görev telemetrisi için kullanır. `gen_005` adla çağrılabilen canlı araç kayıt defterini ekledi. Açılış araçları `SYS.MEM`, `SYS.TASKS` ve `SYS.CACHE`. Guest HolyC kodu `ThRegisterTool` ile mevcut oturumda bir araç bağlayabilir.

## Faz 3 çalışma zamanı

- `gen_006`, 2 GiB QEMU profiliyle açılır. `MEM` havuz kapasitesini, en büyük kesintisiz bloğu ve kullanılan sayfa havuzu baytlarını döndürür. VGA çubuğu kullanılan havuzun oranını gösterir.
- `gen_007` ile `EXEC` ayrı bir HolyC işçi görevinde çalışır. Varsayılan süre sınırı 5.000 ms. Timer IRQ’su süresi dolan işçiyi askıya alır. Daemon işçiyi `Kill` ile kaldırır, stdout yakalayıcısını temizler ve `TASK_TIMEOUT` döndürür. TempleOS timer kesmeleri çalışamazsa host COM1 süresi dolduğunda çalışma oturumu kapanır.
- `gen_008`, `RUNTIME_EXCEPT` yanıtına 64 bit hata kodunu ve mevcut çağrı adresleriyle sembolleri ekler. `STATE_DUMP`, uptime, bellek, görev listesi, araç sayısı, seri sayaçlar ve son hata alanlarını `key=value` satırlarıyla döndürür.
- `gen_009`, araç kaynağını derledikten sonra `C:/Home/Tools/<AD>.HC` dosyasına kaydeder. Dizindeki kaynaklar açılışta yüklenir. Her aracın kendi sembol tablosu vardır. Varsayılan 16 MiB arena için `evolve gen_009 --arena-mib N` kullanılabilir. HolyC’de `ThArenaAlloc(bytes)` 16 bayt hizalı bir işaretçi veya alan yetersizse `NULL` döndürür. `ARENA_RESET` tahsis işaretçisini sıfırlar ve mevcut arena işaretçilerini geçersiz kılar.

### Kalıcı araç kullanımı

Araç kaynağı parametresiz bir `I64 ToolMain()` işlevi tanımlar. Örneğin `answer.HC` dosyasına `I64 ToolMain(){return 42;}` yaz. Araç adı harf, rakam ve alt çizgi içerebilir ve en fazla 23 karakterdir. Üç sistem aracı dahil toplam 12 yuva vardır. Kalıcı değişiklikler için yazılabilir bir aday kullan.

```sh
python -m templeharness branch gen_011
python -m templeharness tool-register gen_011 answer answer.HC
python -m templeharness tool-list gen_011
python -m templeharness tool-call gen_011 answer
python -m templeharness tool-remove gen_011 answer
```

Her CLI komutu ayrı bir QEMU süreci açar. Araç kaydı ve kaldırma aday diske yazılır. Arena tahsisi ve sıfırlama birlikte ölçülecekse aynı Python `Session` içinde `execute` ve `arena(reset=True)` çağrılarını kullan.

### COM1 çerçevesi

İstek `TH`, cevap `TR` ile başlar. Ardından bir bayt opcode veya status, dört bayt uzunluk ve dört bayt IEEE CRC32 gelir. Tamsayılar little-endian. CRC opcode ve uzunluğu da kapsar. Host başlık ve en fazla 16 baytlık her istek parçasından sonra ACK bekler. Yanıt uzunluğu en fazla 131.072 bayttır. `PING` (1), `EXEC` (2), `READ` (3), `WRITE` (4), `MEM` (5), `BATCH` (6), `TOOL_CALL` (7, eski adı `TOOL`), `TOOL_LIST` (8), `EXEC_TIMED` (9), `STATE_DUMP` (10), `TOOL_REGISTER` (11), `TOOL_REMOVE` (12), `ARENA_INFO` (13) ve `ARENA_RESET` (14) aynı çerçeveyi kullanır. `EXEC_TIMED` yükü bir little-endian `U32` milisaniye sayacı ve ardından HolyC kaynağıdır. `BATCH` yanıtı blokların stdout’unu giriş sırasına göre birleştirir.

Kaynak temel sürümü Terry A. Davis’in TempleOS 5.03’üdür. Kod çalıştırma, guest içindeki ring-0 yetkisiyle gerçekleşir.

## Faz 4 · MiniLM ve MCP

`gen_010` diski `gen_009.qcow2` üzerine açılır. TempleOS, TinyStories 260K modelini
`C:/Home/Models/minilm.bin` dosyasından okur. `LLM_GENERATE` aracı araç dizininden
soğuk açılışta yüklenir. Saf HolyC motoru THLM1 satırlarını I8 ağırlık ve F64 ölçekle
işler. KV-cache ve aktivasyonlar istek sonunda Scratchpad Arena’ya geri bırakılır.

```sh
python -m templeharness generate gen_010 'Once upon a time' --max-tokens 32
python -m templeharness.mcp_server --generation gen_010
python -m templeharness.agent_bridge --provider vllm \
  --base-url http://127.0.0.1:8000/v1 --model YOUR_MODEL \
  'Run a HolyC calculation and show the result'
python -m templeharness.agent_bridge --provider gemini --model gemini-2.5-flash \
  --screenshots --max-steps 8 'Inspect the guest and capture the VGA screen'
```

Gemini için `GEMINI_API_KEY` ortam değişkenini ayarla. vLLM için seçili model ve
sunucuda function calling etkin olmalı. Köprü OpenAI uyumlu başka bir yerel
uç noktaya da aynı `--base-url` ile bağlanabilir. İstekler, araç dönüşleri ve
yanıtlar varsayılan olarak `state/agent-session.jsonl` dosyasına yazılır.

[Codex ve genel MCP yapılandırması](docs/mcp_config_examples.json).
`mcp_server` varsayılan olarak etkin nesli geçici bir session overlay’inde açar.
Soğuk açılışlar arasında değişiklikleri korumak için `--session-disk /path/session.qcow2` kullan.
Yeni dosyanın üst dizini bulunmalı. `capture_screen` MCP image içeriği ve isteğe bağlı
piksel farkı oranı, snapshot araçları QMP `savevm` ve `loadvm` kullanır.

### Modeli paketleme ve yeniden doğrulama

```sh
python tools/pack_minilm.py --source-dir /tmp/tinystories --download --output /tmp/minilm.bin
python -m templeharness evolve-model /tmp/minilm.bin
python -m templeharness verify gen_010 --model /tmp/minilm.bin
python tests/phase4_integration.py
```

`evolve-model` için etkin nesil `gen_009` olmalı. Paketleyici
[Karpathy TinyLlamas](https://huggingface.co/karpathy/tinyllamas/tree/main/stories260K)
dizinindeki legacy llama2.c checkpoint ve tokenizer’ı kullanır. Kabul kapısı
aynı THLM1 paketiyle hesaplanan Python ve HolyC token dizilerini karşılaştırır.
`tests/phase4_integration.py`, STDIO üzerinden iki nesli gerçek QEMU’da açar.
vLLM ve Gemini HTTP sözleşmelerini yerel test uçlarıyla, araç çağrılarını gerçek VM ile doğrular.

COM1 opcode 15 (`TOOL_INVOKE`) NUL ile ayrılmış araç adı ve argüman baytları alır.
Başarılı son yanıt little-endian I64 dönüş değerini ve stdout’u içerir. MiniLM’de
ara yanıtlar (`status=8`) birer `token_id` satırıdır. MiniLM argümanları iki U16
(üretim sınırı, prompt bayt sayısı), bir F64 (sıcaklık) ve UTF-8 prompt içerir.

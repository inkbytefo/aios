[English](README.md) | [Türkçe](README.tr.md)

# TempleHarness

Kamu malı TempleOS v5.03 üzerine kurulan TempleHarness, yapay zekâ odaklı bir Ring-0 yürütme ortamı ve otonom işletim sistemi evrim laboratuvarı olarak son nesilde saf HolyC Transformer ile konuk sistemin 640×480 VGA ekranında metin üretiyor.

| Stok TempleOS v5.03 · `gen_000` başlangıcı | Temple AI-OS · saf HolyC MiniLM ile `gen_010` |
| --- | --- |
| ![Etkileşim gerektiren açılış adımı kaldırıldıktan sonra stok TempleOS masaüstü](screenshots/004_stock_desktop.png) | ![Temple AI-OS ekranında MiniLM tarafından üretilen hikâye](screenshots/122_gen_010_minilm.png) |

Stok masaüstü görüntüsü COM1 daemon’ı kurulmadan önce alındı. Aşağıdaki `gen_000` ölçümleri, daemon kurulduktan sonra doğrulanan başlangıç imajına ait. [İlk kurulum ve son doğrulamalar](JOURNAL.md)

## Bir bakışta sonuçlar

| Ölçüm | `gen_000` | `gen_005` | `gen_010` |
| --- | ---: | ---: | ---: |
| Yapılandırılan RAM (MiB) | 512 | 512 | 2.048 |
| Soğuk açılıştan ilk doğrulanmış PONG’a kadar (ms) | 4.513,006 | 4.165,725 | 4.039,838 |
| En büyük kesintisiz serbest blok (bayt) | 349.069.312 | 493.743.616 | 2.087.444.480 |
| Boşta görev | 6 | 2 | 2 |
| COM1 64 KiB yazma/okuma hızı (kbps) | 186,651 | 451,177 | 481,112 |
| COM1 üzerinden yerel araç çağrısı medyanı (ms) | — | 0,742 | — |
| MiniLM üretim hızı (token/s) | — | — | 23,557 |
| Python referansıyla eşleşen üretilmiş token kimlikleri | — | — | 152/152 |

Araç gecikmesi `SYS.CACHE` çağrısına ait. MiniLM hızı 32 tokenlık koşudan alındı ve model yükleme, prompt işleme ve COM1 akışını kapsıyor. Eşleşme, aynı THLM1 ağırlıklarıyla yürütülen dört greedy koşuyu kapsıyor. Bunlardan biri 84 tokenlık koşu. Çizgi, o nesilde ölçüm kaydı bulunmadığını gösterir. [Ölçüm tanımları ve koşu sonuçları](FITNESS.md)

## Neden TempleOS?

- **Küçük ve incelenebilir çekirdek.** TempleOS tüzüğü çekirdek için 100.000 satırlık bir sınır koyuyor. Çekirdek, derleyici ve araçlar, yeterince geniş bir model bağlamında birlikte incelenebiliyor. [TempleOS tüzüğü](https://www.templeos.info/Wb/Doc/Charter.DD.HTML)
- **Doğrudan Ring-0 yürütme.** Konuk sistem HolyC’yi istek anında derler ve kodu görev, bellek ve disk API’lerini sunduğu işletim sisteminin içinde çalıştırır.
- **Ağ bağlantısı kapalı konuk.** QEMU `-net none` ile çalışır. Ana makine konuğa geri döngüdeki COM1 üzerinden ulaşır ve VM’i geri döngüdeki QMP ile yönetir.
- **Tekrarlanabilir kanıt.** Sabit 640×480 framebuffer, karşılaştırılabilir VGA görüntüleri verir. QCOW2 backing dosyaları, doğrulanmış imajları korurken her adayın yeni QEMU süreçlerinde soğuk açılış kapısından geçirilmesini sağlar.

## Sistem mimarisi

```mermaid
flowchart TB
    subgraph Host ["Ana makine"]
        Clients["Codex / Claude Code"] <-->|MCP stdio| MCP["MCP sunucusu"]
        Models["vLLM / Ollama / Gemini API"] <-->|HTTP| Bridge["Ajan köprüsü"]
        Bridge <-->|MCP stdio| MCP
    end
    MCP <-->|"QMP + COM1 · 127.0.0.1"| VM["QEMU · -net none · -no-reboot"]
    VM --> Guest["Temple AI-OS · gen_010"]
    Guest --> Runtime["Ring-0 daemon ve görev watchdog’u"]
    Guest --> Storage["Kalıcı araç kaydı ve 16 MiB scratchpad arenası"]
    Guest --> MiniLM["MiniLM.HC · token akışı ve VGA paneli"]
```

MCP sunucusu ve ajan köprüsü ana makinede çalışır. [MiniLM.HC](guest/MiniLM.HC), TinyStories ağırlıklarını konuk diskinden okuyup çıkarımı TempleOS içinde yürütür.

## Nesil evrimi

Ortak terfi kapısı, COM1’i, HolyC JIT’i, derleyicinin kendisini derlemesini ve yeni QEMU süreçleri arasında disk kalıcılığını kontrol eder. Tablo her neslin ek kanıtını gösterir.

| Nesil | Değişiklik | Kayıtlı kanıt |
| --- | --- | --- |
| `gen_000` | Etkileşimsiz açılış, COM1 daemon’ı ve stdout yakalama | CRC kontrollü PONG, JIT çıktısı ve soğuk açılıştan sonra disk nonce değeri |
| `gen_001` | Otomatik kullanıcı oturumları ve sözlük başlatma kaldırıldı | Boşta görev sayısı 6’dan 3’e düştü |
| `gen_002` | Pencere yöneticisi ve duvar kâğıdı yerine daemon’ın çizdiği telemetri geldi | İlk çizim hatası giderildi ve boşta görev sayısı 2’ye düştü |
| `gen_003` | Toplu HolyC yürütmesi eklendi | Tek istekte 100 JIT bloğunun çıktısı doğrulandı |
| `gen_004` | Çekirdek `BootHDIns` ile yeniden derlendi ve disk önbelleği bütçesi eklendi | Yeni açılışta çekirdek sembolünden 8 MiB bütçe okundu |
| `gen_005` | Adla çağrılan yerel araç kayıt defteri eklendi | Yerel `SYS.CACHE` çağrısının COM1 medyanı 0,742 ms oldu |
| `gen_006` | 2 GiB RAM profili ve COM1 ile VGA için ortak bellek hesabı eklendi | Soğuk açılış, `savevm` ve `loadvm` 512 MiB başlangıç profiliyle karşılaştırıldı |
| `gen_007` | `EXEC` için işçi görev ve timer tabanlı watchdog eklendi | 150 ms zaman aşımından sonra PING ve JIT aynı QEMU PID’inde çalıştı |
| `gen_008` | Yapılandırılmış çalışma zamanı istisnaları ve `STATE_DUMP` eklendi | `TEST` sembollü çağrı izi döndürdü ve sayaçlar VGA ile tutarlıydı |
| `gen_009` | Soğuk açılışlar arasında kalıcı araçlar ve 16 MiB scratchpad arenası eklendi | `FIB_BENCH` yeniden açılışta 6765 döndürdü ve arena kullanımı sıfıra indi |
| `gen_010` | Saf HolyC MiniLM, MCP stdio ve sağlayıcı köprüsü eklendi | 152/152 token kimliği Python referansıyla eşleşti ve iki sağlayıcı adaptörü gerçek QEMU araçlarını çağırdı |

[Terfi kayıtları ve backing imajları](generations.json) · [Kabul koşuları](JOURNAL.md)

## Görsel galeri

| Stok masaüstü | `gen_004` gerçek çekirdek derlemesi |
| --- | --- |
| ![Stok TempleOS masaüstü](screenshots/004_stock_desktop.png) | ![BootHDIns derleyici ve önyükleme kaydı çıktısı](screenshots/032_gen_004_boothdins.png) |
| Etkileşimsiz açılış kurulurken görüntülenen orijinal masaüstü. | `BootHDIns`, çekirdeği yeniden derliyor ve bölüm önyükleme kaydını yazıyor. |

| `gen_005` kokpiti | `gen_010` canlı MiniLM çıktısı |
| --- | --- |
| ![gen_005 neslinin ilk kayıtlı telemetri kokpiti](screenshots/037_gen_005_cold_boot.png) | ![gen_010 VGA panelinde MiniLM metni ve arena telemetrisi](screenshots/122_gen_010_minilm.png) |
| `gen_005` neslinin ilk kayıtlı soğuk açılışında bellek, COM1, görev ve araç bilgileri. | 2 GiB konuk, doğrulanmış 32 tokenlık koşunun metnini gösteriyor. |

## Hızlı başlangıç

### `gen_010` imajını QEMU’da görüntüle

Mevcut `TempleHarness-Faz4-QCOW2.zip` dağıtımını veya doğrulanmış imajların bulunduğu dizini kullan. QCOW2 zincirini bir arada tut. Depo kökünden dağıtımı doğrulayıp grafik destekli QEMU ile aç. `state/` imajları zaten içeriyorsa arşiv açma adımını atla.

```sh
unzip /path/to/TempleHarness-Faz4-QCOW2.zip -d state
(cd state && sha256sum -c SHA256SUMS.txt)
qemu-system-x86_64 -machine pc,accel=tcg -cpu qemu64 -smp 1 -m 2048 -vga std -net none -no-reboot -snapshot -drive file=state/gen_010.qcow2,format=qcow2,if=ide
```

Bu komut VGA kokpitini açar ve disk yazımlarını geçici bir overlay’e yönlendirir. Üretimi görmek için aşağıdaki ayrı MCP oturumunu başlat. `tool_call` aracını `name: "LLM_GENERATE"` ve `args: {"prompt": "Once upon a time", "max_tokens": 32}` ile çağır. Ardından aynı MCP oturumunda `capture_screen` çağrısı yap.

Backing dosyalarını farklı dizinlere taşıdıysan zinciri `qemu-img info --backing-chain state/gen_010.qcow2` ile incele. Taşınmış bağlantıyı [`qemu-img rebase -u`](https://www.qemu.org/docs/master/tools/qemu-img.html) ile düzeltmek için alt imajın yazılabilir bir kopyasını kullan ve manifestteki backing imajıyla **bayt düzeyinde aynı** dosyayı göster.

```sh
qemu-img rebase -u -f qcow2 -F qcow2 -b /path/to/images/gen_009.qcow2 /path/to/copies/gen_010.qcow2
```

### Codex ve Claude Code için MCP sunucusu

Depo kökünde Python bağımlılıklarını kur ve stdio sunucusunu çalıştır.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m templeharness.mcp_server --state state --generation gen_010
```

Sunucuyu Codex, Claude Code veya `mcpServers` bloğunu kabul eden bir istemciye eklemek için [MCP yapılandırma örneklerini](docs/mcp_config_examples.json) kullan. `/path/to/aios` yer tutucusunu deponun gerçek yoluyla değiştir. Sunucu varsayılan olarak geçici bir oturum overlay’i kullanır. Oturum diski yazımlarını açılışlar arasında saklamak için `--session-disk /path/to/session.qcow2` kullan.

### vLLM, Ollama ve Gemini

Komutları aynı sanal ortamda çalıştır. vLLM veya Ollama için araç çağırmayı destekleyen ve sunucuda yüklü bir model seç. Gemini, `GEMINI_API_KEY` değerini ortamdan okur.

```sh
# vLLM
python -m templeharness.agent_bridge --provider vllm --base-url http://127.0.0.1:8000/v1 \
  --model YOUR_VLLM_MODEL --generation gen_010 --max-steps 8 'Konuk sistemin durumunu oku'

# OpenAI uyumlu uç üzerinden Ollama
python -m templeharness.agent_bridge --provider vllm --base-url http://127.0.0.1:11434/v1 \
  --model YOUR_OLLAMA_MODEL --generation gen_010 --max-steps 8 'Konuk sistemin durumunu oku'

# Konuk ekran görüntüleriyle Gemini
python -m templeharness.agent_bridge --provider gemini --model gemini-2.5-flash \
  --generation gen_010 --max-steps 8 --screenshots 'Konuk sistemin durumunu oku ve VGA görüntüsünü al'
```

Köprü oturumları varsayılan olarak `state/agent-session.jsonl` dosyasına yazılır.

### 13 MCP aracı

| Araç | İşlev |
| --- | --- |
| `vm_status` | QEMU durumunu, nesli, RAM profilini ve PID’yi okur. |
| `state_dump` | Konuk belleğini, görevleri, seri sayaçları ve son istisnayı okur. |
| `exec_holyc` | HolyC’yi konuk watchdog süresiyle derler ve çalıştırır. |
| `tool_list` | Yerel ve kalıcı konuk araçlarını listeler. |
| `tool_register` | `I64 ToolMain()` derler ve oturum diskine kaydeder. |
| `tool_call` | `LLM_GENERATE` dahil kayıtlı bir aracı çağırır. |
| `tool_remove` | Kalıcı aracı oturum diskinden ve kayıttan kaldırır. |
| `arena_info` | Scratchpad kapasitesini ve ayrılmış alanı okur. |
| `arena_reset` | Scratchpad tahsisini sıfırlar ve yeni kullanımı bildirir. |
| `capture_screen` | VGA PNG’sini ve isteğe bağlı değişen piksel oranını döndürür. |
| `snapshot_save` | Adlı bir QMP bellek ve disk snapshot’ı kaydeder. |
| `snapshot_restore` | QMP snapshot’ını yükler ve COM1 bağlantısını doğrular. |
| `holyc_reference` | Gömülü HolyC ve çekirdek API kılavuzunu okur. |

## Kanıt ve doğrulama arşivi

| Kayıt | İçerik |
| --- | --- |
| [JOURNAL.md](JOURNAL.md) | Kabul koşuları, reddedilen adaylar ve kurtarmalarla birlikte görsel geliştirme günlüğü. |
| [FITNESS.md](FITNESS.md) | Ölçüm tanımları, nesil sonuçları ve MiniLM token denetimleri. |
| [Otopsiler](autopsies/) | Ham hata kayıtları, CPU durumu ve VGA görüntüleri. |
| [MCP yapılandırması](docs/mcp_config_examples.json) | Codex, Claude Code ve genel stdio istemcileri için taşınabilir örnekler. |
| [generations.json](generations.json) | Kabul edilen nesiller, backing imajları, özetler ve ölçüm sonuçları. |
| [SHA256SUMS.txt](SHA256SUMS.txt) | Dağıtımdaki QCOW2 imajlarının sağlama toplamları. |

**Konuk doğrulamalarında mock kullanılmadı.** Soğuk açılışlar, COM1 istekleri, derleyicinin kendisini derlemesi ve VGA ekran görüntüleri QEMU’da yürütüldü. MiniLM’in akış sırasında ve son yanıtta verdiği token kimlikleri Python THLM1 referansıyla karşılaştırıldı. vLLM ve Gemini testlerinde sağlayıcı yanıtları yerel HTTP test uçlarından, araç yürütmeleri gerçek MCP ve QEMU’dan geldi.

Aşağıdaki kontrolleri bir doğrulama kopyasında çalıştır. Tam kabul kapısı ve entegrasyon testi, gözlemlerini günlüğe ve ekran görüntüsü klasörüne ekler.

```sh
python -m templeharness generate gen_010 'Once upon a time' --max-tokens 32
python -m templeharness verify gen_010 --model state/minilm.bin
python tests/phase4_integration.py
python tools/check_doc_links.py
```

# Fitness sonuçları

Ölçümler Linux x86-64, QEMU 10.0.13, TCG ve tek vCPU ile alındı. İlk altı satır önceki terfilerin sonuçlarını korur. Faz 3 ve Faz 4 satırları, her adayın iki gerçek QEMU sürecinde aldığı kabul ölçümleridir. Boş değerler ilgili terfide ölçüm yapılmadığını gösterir.

| Nesil | RAM (MiB) | İlk PONG (ms) | Kesintisiz serbest bellek (bayt) | COM1 RTT (ms) | COM1 64 KiB (kbps) | 100 JIT bloğu (ms) | Boşta görev |
|---|---:|---:|---:|---:|---:|---:|---:|
| `gen_000` | 512 | 4513.006 | 349,069,312 | 0.497 | 186.651 | 257.247 | 6 |
| `gen_001` | 512 | 4287.380 | 367,397,376 | 0.559 | 426.419 | 358.479 | 3 |
| `gen_002` | 512 | 3948.079 | 367,448,064 | 0.366 | 457.405 | 173.039 | 2 |
| `gen_003` | 512 | 4202.365 | 367,440,384 | 0.393 | 480.555 | 130.190 | 2 |
| `gen_004` | 512 | 3965.636 | 493,760,512 | 0.397 | 479.891 | 128.740 | 2 |
| `gen_005` | 512 | 4165.725 | 493,743,616 | 0.445 | 451.177 | 142.952 | 2 |
| `gen_006` | 2048 | 4069.402 | 2,104,355,328 | 0.558 | 399.745 | 99.233 | 2 |
| `gen_007` | 2048 | 4093.678 | 2,104,355,840 | 0.418 | 474.205 | 122.717 | 2 |
| `gen_008` | 2048 | 4008.382 | 2,104,347,136 | 0.398 | 390.324 | 111.416 | 2 |
| `gen_009` | 2048 | 4039.183 | 2,087,542,784 | 0.614 | 426.236 | 83.279 | 2 |
| `gen_010` | 2048 | 4039.838 | 2,087,444,480 | 0.369 | 481.112 | 113.856 | 2 |

İlk beş terfide en hızlı toplu JIT `gen_004` üzerinde 128,740 ms oldu. `gen_005`, altın imaja göre 137,97 MiB daha büyük bir kesintisiz blok ve dört daha az boşta görev sağladı. Bu nesilde derlemesiz `SYS.CACHE` çağrısının medyanı 0,742 ms, eşdeğer JIT çağrısının medyanı 2,883 ms idi.

## Faz 3 ölçümleri

| Nesil | Watchdog temizleme (ms) | Timeout COM1 RTT (ms) | STATE_DUMP (ms) | Yerel araç (ms) | savevm (ms) | loadvm (ms) | Arena reset (µs) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `gen_005` | — | — | — | 0.742 | — | — | — |
| `gen_006` | — | — | — | — | 284.515 | 85.113 | — |
| `gen_007` | 0.172 | 152.098 | — | — | — | — | — |
| `gen_008` | 2.170 | 177.903 | 2.942 | — | — | — | — |
| `gen_009` | 0.293 | 151.737 | 3.480 | 0.997 | — | — | 0.000 |
| `gen_010` | 0.209 | 152.285 | 3.352 | — | — | — | — |

| Snapshot profili | İlk PONG (ms) | savevm (ms) | loadvm (ms) |
|---|---:|---:|---:|
| `gen_005` · 512 MiB | 4144.554 | 150.035 | 48.961 |
| `gen_006` · 2048 MiB | 4151.797 | 284.515 | 85.113 |

İlk PONG QEMU başlatmadan CRC32 doğrulamalı yanıta kadar geçen host süresidir. Kesintisiz bellek ve boşta görev sayısı ilk PONG’dan bir saniye sonra ölçülür. COM1 RTT 31 PING’in medyanıdır. Aktarım hızı, gerçek WRITE ve READ işlemlerinde toplam 128 KiB yararlı veriyi kapsar. JIT değeri aynı 100 HolyC bloğu, seri aktarım ve sonuç doğrulamasını içerir. `gen_000`–`gen_002` tekil istek, sonraki nesiller `BATCH` kullanır.

Watchdog temizleme süresi guest’in zaman aşımını algılamasından işçiyi ve stdout yakalayıcısını kaldırmasına kadar geçen süredir. Timeout RTT hostta 150 ms istek süresini de kapsar. Araç medyanı COM1 üzerinden 51 çağrı ile ölçüldü. `gen_005` satırında `SYS.CACHE`, `gen_009` satırında yeni QEMU sürecinde diskten yüklenen `FIB_BENCH` çağrıldı. Arena reseti guest saatinin tam mikrosaniye çözünürlüğüyle raporlandı. 0 µs, bu örnekte ölçülen aralığın bir mikrosaniyenin altında kaldığını gösterir.

`gen_009` 2,087,542,784 bayt kesintisiz serbest bellekle açıldı. Arena 16 MiB kapasiteyle 8 MiB tahsisten sonra sıfıra döndü. Ana havuzun toplam, serbest ve kullanılan değerleri aynı kaldı.

[Ham terfi verileri](FITNESS.json) · [Ekran görüntülü deney günlüğü](JOURNAL.md)


## Faz 4 · MiniLM

| Model girdisi | Eşleşen greedy token | Guest token/s | Arena bayt |
|---|---:|---:|---:|
| Once upon a time | 32/32 | 23.557 | 1,323,712 |
| One day, Lily | 24/24 | 25.199 | 1,323,712 |
| (boş prompt) | 12/12 | 28.625 | 1,323,712 |
| Once upon a time | 84/84 | 24.496 | 1,323,712 |


Dört koşuda prompt tokenları, COM1 ara token çerçeveleri, son token dizileri ve
tam UTF-8 metin Python THLM1 referansıyla birebir eşleşti. İlk üretim
hızı model yükleme, prompt işleme ve COM1 token akışını içerir. Her çağrının
öncesinde ve sonrasında arena kullanım baytı aynıydı. Model veri dosyası
301.367 bayt. [Token dizileri ve görsel kanıt](JOURNAL.md).

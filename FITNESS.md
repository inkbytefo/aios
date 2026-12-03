# Fitness sonuçları

QEMU 10.0.13, x86-64 TCG, bir vCPU ve 512 MiB RAM. Her satır ilgili neslin terfi çalışmasındaki ölçümü gösterir.

| Nesil | İlk PONG (ms) | En büyük serbest blok (bayt) | COM1 RTT (ms) | COM1 64 KiB gidiş-dönüş (kbps) | 100 JIT bloğu (ms) | Boşta görev |
|---|---:|---:|---:|---:|---:|---:|
| `gen_000` | 4513.006 | 349,069,312 | 0.497 | 186.651 | 257.247 | 6 |
| `gen_001` | 4287.380 | 367,397,376 | 0.559 | 426.419 | 358.479 | 3 |
| `gen_002` | 3948.079 | 367,448,064 | 0.366 | 457.405 | 173.039 | 2 |
| `gen_003` | 4202.365 | 367,440,384 | 0.393 | 480.555 | 130.190 | 2 |
| `gen_004` | 3965.636 | 493,760,512 | 0.397 | 479.891 | 128.740 | 2 |
| `gen_005` | 4165.725 | 493,743,616 | 0.445 | 451.177 | 142.952 | 2 |

Boot süresi QEMU başlatma çağrısından ilk CRC32 doğrulamalı PONG’a kadar geçen host monotonik süredir. Bellek, ilk PONG’dan bir saniye sonra TempleOS sayfa havuzlarındaki en büyük tek boş bloktur. Görev sayısı tek vCPU’nun zamanlayıcı listesidir.

COM1 RTT 31 PING’in medyanıdır. Aktarım hızı, gerçek disk WRITE ve ardından 64 KiB READ işleminin toplam 128 KiB yararlı verisini toplam süreye böler. 100 JIT bloğu ve çıktıları tüm nesillerde aynıdır. `gen_000`–`gen_002` tek tek COM1 isteği, `gen_003` ve sonrası tek toplu istek kullanır. Ölçüm JIT, seri aktarım ve çıktı doğrulamasını içerir.

Terfi kriteri her neslin kendi hipotezi için tanımlandı. En hızlı toplu JIT ölçümü `gen_004` için 128,740 ms oldu. `gen_005` aynı testi 142,952 ms’de bitirdi ve adla araç çağrısında kazanç sağladı.

Son nesil altın imaja göre 137.97 MiB daha büyük kesintisiz serbest blok ve 4 daha az görev sağladı. `SYS.CACHE` için 51 eşleştirilmiş ölçümde adla çağrı medyanı 0.742 ms, aynı çekirdek fonksiyonunun JIT yolu 2.883 ms.

[Ham terfi verileri](FITNESS.json) · [Ekran görüntülü deney günlüğü](JOURNAL.md)

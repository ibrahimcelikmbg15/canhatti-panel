# CANHATTI Koordinasyon Merkezi Paneli

Toplanma alanlarındaki Meshtastic düğümlerinden gelen yardım çağrılarını harita ve tablo üzerinde öncelik sırasıyla gösteren Streamlit paneli.

## Çevrimiçi deneme

Panelin simülasyon modu Streamlit Community Cloud üzerinde çalışır. Çevrimiçi sürümde mesajlar ortak bir veritabanında tutulur; aynı anda kullanan herkes aynı mesajları görür.

## Bilgisayarda kurulum

```
pip install -r requirements.txt
streamlit run app.py
```

Meshtastic (USB) modu yalnızca merkez kartı bilgisayara takılıyken, bilgisayarda çalışır. Bu mod için ek olarak:

```
pip install meshtastic pypubsub
```

## Çalışma modları

- **Simülasyon:** Kart gerekmez. Soldaki menüden rastgele mesaj üretilir ya da her 10 saniyede bir otomatik mesaj üretimi açılır.
- **Meshtastic (USB):** Meshtastic yüklü merkez kartı bilgisayara USB ile bağlanır. Port boş bırakılırsa otomatik bulunur (Windows'ta örneğin `COM3`).

## Mesaj biçimi

Düğümler mesajı tek satırlık metin olarak gönderir:

```
CH|<mesaj_id>|<dugum_id>|<durum_kodu>|<kisi_sayisi>|<not>
```

Örnek: `CH|a7f3|D1|E|2|Cumhuriyet Cd. 3. blok`

GPS'li kartlar sonuna `|enlem|boylam` ekleyebilir. Konum yoksa düğümün bilinen konumu kullanılır.

| Kod | Anlamı | Öncelik |
| --- | --- | --- |
| E | Enkaz altında | 1 |
| Y | Yaralı var | 2 |
| S | Su / ilaç gerekli | 3 |
| G | Güvendeyim | 4 |

Aynı kimlikli mesaj ikinci kez gelirse kaydedilmez (mesh ağında bir mesaj birden fazla yoldan ulaşabilir). Merkez "Onay gönder" düğmesiyle `ONAY|<mesaj_id>` mesajını ağa yayınlar.

## Düğüm konumları

`app.py` içindeki `DUGUMLER` sözlüğü düğüm kimliklerini ve konumlarını tutar. Gerçek kurulumda toplanma alanlarının koordinatları buraya yazılır.

## Sonraki adımlar

- Harita şu an internetten harita karosu indiriyor. İnternetsiz merkez için harita karoları önceden indirilip yerelden sunulmalı.
- Meshtastic modu gerçek kartlarla test edilmeli.
- Wi-Fi yardım formu (captive portal) ayrı bir ESP32 kodu olarak yazılacak; formdan gelen mesaj bu biçimde Meshtastic kartına seri port üzerinden verilecek.

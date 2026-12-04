# Su Dedektifleri – Gölet Yarışı

Sınıfça, iPad'lerden oynanan çok oyunculu gölet masa oyunu.
Sadece Python 3 gerekir (ek paket, API anahtarı, hesap yok).

## Mac'te başlatma

```bash
cd golet-yarisi
python3 server.py
```

Terminalde şöyle bir çıktı görünür:

```
  Bu bilgisayarda:  http://localhost:8000
  iPad'lerden:      http://192.168.1.23:8000
```

- Port doluysa: `python3 server.py --port 8080`
- macOS "gelen bağlantılara izin verilsin mi?" diye sorarsa **İzin Ver** seçin.
- Durdurmak için Terminal'de `Ctrl + C`.

## iPad'lerden katılma

1. Mac ve iPad'ler **aynı Wi-Fi** ağında olmalı.
2. iPad'de Safari'yi açıp terminalde yazan `http://192.168.x.x:8000` adresine gidin.
3. Bir kişi **Oda oluştur**'a basar, ekrandaki 5 harfli kodu tahtaya yazar.
4. Diğerleri **Odaya katıl** bölümüne kodu ve takma adını yazar.
5. Oda sahibi bekleme ekranında **kaç takım** olacağını seçer (− / +). Oyun oyuncuları
   bu sayıya en dengeli şekilde böler: takımlar arasındaki fark en fazla 1 kişidir
   (16 kişi ÷ 4 = 4-4-4-4, 17 ÷ 4 = 5-4-4-4, 16 ÷ 5 = 4-3-3-3-3).
6. **Oyunu başlat**'a basınca herkesin ekranında animasyonlu **takım kurası** oynar.
7. Ardından her takım kendi içinde **kaptanını oylar** (kendine oy yok, 30 sn).
   En çok oyu alan kaptan olur; eşitlikte veya hiç oy yoksa kura çekilir.

Sayfa yenilenirse aynı iPad otomatik olarak aynı oturuma döner.

## Dosyalar

| Dosya | Görev |
|---|---|
| `server.py` | Yerel HTTP sunucusu, uzun bekleyen istekle (long-poll) anlık senkron |
| `game.py` | Tek yetkili oyun durumu: takımlar, zar, hareket, etkiler, oylama, süreler |
| `board.py` | 53 karelik düğüm tabanlı harita, iki yol ayrımı, kestirme köprü |
| `questions.py` | 19 adet 9. sınıf su sorusu ve açıklamaları |
| `static/` | `index.html`, `style.css`, `app.js` (SVG harita, animasyon, panel) |
| `tests/test_game.py` | 46 otomatik test |

## Testleri çalıştırma

```bash
python3 -m unittest discover -s tests -v
```

## İnternette site olarak yayınlama (Render, ücretsiz)

1. Bu klasördeki dosyaları bir GitHub deposuna yükleyin.
2. render.com'da GitHub ile giriş yapın → **New → Web Service** → depoyu seçin.
3. Ayarlar: Runtime **Python**, Build Command `echo hazir`, Start Command `python3 server.py`, Plan **Free**.
4. Verilen `https://....onrender.com` adresini öğrencilerle paylaşın.

Ücretsiz planda site 15 dakika kullanılmazsa uyur; ilk açılış yaklaşık 1 dakika sürer.
Dersten birkaç dakika önce adresi bir kez açın.

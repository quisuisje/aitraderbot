# MetaTrader 5 Trader Bot Template (Python 3.11)

Bu repo, **Python 3.11.x** ile çalışacak ve **MetaTrader 5** terminali üzerinden emir gönderebilecek bir trader botunun ana şablonudur.

> Bu sürümde strateji tarafı hâlâ şablondur; başlangıç olarak sadece **hacim (tick volume) indikatörü** (M1/M5/M15) eklenmiştir.

## Özellikler (Şablon)

- Python 3.11 uyumlu proje yapısı
- `.env` ile yapılandırma (hesap/sunucu/işlem parametreleri)
- MetaTrader 5 bağlantı ve login akışı
- Temel bot döngüsü + hacim indikatörü (M1, M5, M15)
- Emir gönderim için servis katmanı (isteğe bağlı kullanılacak)
- Risk kontrolü için boş/genel kontrol noktaları
- Dosya + console loglama

## Kurulum

1. Python 3.11.x kur
2. Sanal ortam oluştur:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

3. Bağımlılıkları yükle:

```bash
pip install -r requirements.txt
```

4. `.env.example` dosyasını `.env` olarak kopyala ve doldur:

```bash
cp .env.example .env
```

## Çalıştırma

```bash
python -m bot.main
```

## VDS Notları (ilerisi için)

- Windows tabanlı bir VDS üzerinde MetaTrader 5 terminali kurulu olmalı.
- `MT5_TERMINAL_PATH` terminal `terminal64.exe` yoluna işaret etmeli.
- Hesap login bilgileri `.env` içinde tutulmalı; repo içine yazılmamalı.
- Botu servis olarak koşturmak için (ileride) NSSM / Task Scheduler / PM2 benzeri çözümler eklenebilir.

## Sorumluluk Reddi

Bu proje şablondur, yatırım tavsiyesi değildir. Gerçek hesapta kullanmadan önce demo ortamda test edilmelidir.

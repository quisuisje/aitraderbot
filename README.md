# MetaTrader 5 Trader Bot Template (Python 3.11)

Bu repo, **Python 3.11.x** ile çalışacak ve **MetaTrader 5** terminali üzerinden emir gönderebilecek bir trader botunun ana şablonudur.

> Bu sürümde strateji tarafı hâlâ şablondur; **hacim (tick volume) indikatörü** korunmuş, ek olarak **EMA50 (M15)** ve **HH/LL (M5)** indikatör çıktıları eklenmiştir.

## Özellikler (Şablon)

- Python 3.11 uyumlu proje yapısı
- `.env` ile yapılandırma (hesap/sunucu/işlem parametreleri)
- MetaTrader 5 bağlantı ve login akışı
- Temel bot döngüsü + hacim indikatörü (M1, M5, M15)
- Ek olarak EMA50 (M15) ve HH/LL (M5) indikatörleri
- ATR tabanlı dinamik lot önerisi (min 0.02, max 0.07)
- Zaman bazlı işlem yönetimi: 5 dk üstünde BE + TP'nin %10 seviyesinde otomatik kapama
- Emir gönderim için servis katmanı (isteğe bağlı kullanılacak)
- Risk kontrolü için boş/genel kontrol noktaları
- Dosya + console loglama
- Streamlit tabanlı Professional Control Center (ayarlar, grafik, canlı durum, pozisyon takibi)
- Flask tabanlı profesyonel Web UI (http://91.124.63.205:8085)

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


## Strateji Ayarları (.env)

Aşağıdaki indikatör ayarlarının tamamı `.env` üzerinden yönetilir:

- `IND_VOLUME_TIMEFRAMES` (örn: `M1,M5,M15`)
- `IND_EMA_PERIOD` (örn: `50`)
- `IND_EMA_TIMEFRAME` (örn: `M15`)
- `IND_STRUCTURE_LOOKBACK` (örn: `20`)
- `IND_STRUCTURE_TIMEFRAME` (örn: `M5`)

Dinamik lot ayarları:

- `LOT_ATR_PERIOD` (örn: `14`)
- `LOT_ATR_TIMEFRAME` (örn: `M15`)
- `LOT_RISK_FRACTION` (örn: `0.003`)
- Not: Bot lot değerini **0.02 ile 0.07** arasında sınırlar.

Zaman bazlı işlem yönetimi ayarları:

- `TIMED_MAX_MINUTES` (varsayılan: `5`)
- `TIMED_TP_RATIO` (varsayılan: `0.10`, yani TP'nin %10 seviyesi)

## Çalıştırma

```bash
python -m bot.main
```

## Web UI (Flask)

```bash
python -m bot.webapp
```

Varsayılan yayın ayarları:
- `WEB_HOST=0.0.0.0`
- `WEB_PORT=8085`
- `WEB_PUBLIC_URL=http://91.124.63.205:8085`

Web UI içinde:
- Tüm bot ayarları tek panelden görülür ve `.env`'ye kaydedilir.
- Bot durumu, risk, dinamik lot, açık pozisyonlar canlı izlenir.
- Mum grafiği + EMA + HH/LL seviyeleri görsel olarak sunulur.

## Dashboard (Arayüz Uygulaması)

```bash
streamlit run bot/dashboard.py
```

Dashboard içinde:
- Tüm bot ayarları sidebar üzerinden görüntülenir/değiştirilir.
- Ayarlar `.env` dosyasına kaydedilebilir.
- Canlı mum grafiği + EMA + HH/LL seviyeleri gösterilir.
- Bot durumu, risk uygunluğu, dinamik lot, açık pozisyonlar ve karar özeti tek ekrandan izlenir.

## VDS Notları (ilerisi için)

- Windows tabanlı bir VDS üzerinde MetaTrader 5 terminali kurulu olmalı.
- `MT5_TERMINAL_PATH` terminal `terminal64.exe` yoluna işaret etmeli.
- Hesap login bilgileri `.env` içinde tutulmalı; repo içine yazılmamalı.
- Botu servis olarak koşturmak için (ileride) NSSM / Task Scheduler / PM2 benzeri çözümler eklenebilir.

## Sorumluluk Reddi

Bu proje şablondur, yatırım tavsiyesi değildir. Gerçek hesapta kullanmadan önce demo ortamda test edilmelidir.

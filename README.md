# MetaTrader 5 Trader Bot Template (Python 3.11)

Bu repo, **Python 3.11.x** ile çalışacak ve **MetaTrader 5** terminali üzerinden emir gönderebilecek bir trader botunun ana şablonudur.

> Bu sürümde strateji aktiftir: **M15 EMA50 trend filtresi + M5 HH/HL - LL/LH yapı onayı + M1 tetik mumu** ile işlem sinyali üretir.

## Özellikler (Şablon)

- Python 3.11 uyumlu proje yapısı
- `.env` ile yapılandırma (hesap/sunucu/işlem parametreleri)
- MetaTrader 5 bağlantı ve login akışı
- Temel bot döngüsü + hacim indikatörü (M1, M5, M15)
- EMA50 (M15) trend filtresi + HH/LL (M5) yapı kontrolü + M1 tetikleyici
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

> Not: `MetaTrader5==5.0.45` paketi için NumPy 2.x uyumsuzluğu görülebilir. Bu nedenle requirements içinde `numpy<2` sabitlenmiştir.

4. `.env.example` dosyasını `.env` olarak kopyala ve doldur:

```bash
cp .env.example .env
```


## Strateji Mantığı

- **M15 trend filtresi**: Fiyat EMA50 üstündeyse sadece LONG, altındaysa sadece SHORT kabul edilir.
- **M5 yapı onayı**: Son 5 kapalı mum içinde son 3 mumda HH+HL (LONG) veya LL+LH (SHORT) dizilimi aranır.
- **M1 giriş tetiği**: Yapı onayından sonra son 2 kapalı mumda ters-renk mum + yön mumu görülürse piyasadan emir gönderilir.
- Aynı M1 mumunda sinyal tekrar etse bile bot tek emir gönderir (duplicate koruması).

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

## Tek Komutla Çalıştırma (Bot + 2 Arayüz)

Tüm bileşenleri (trading bot + Flask Web UI + Streamlit dashboard) tek komutla başlatmak için:

```bash
python -m bot.launcher --mode all
```

Opsiyonlar:

```bash
# Sadece trading bot
python -m bot.launcher --mode bot

# Sadece Flask Web UI
python -m bot.launcher --mode web

# Sadece Streamlit dashboard
python -m bot.launcher --mode dashboard

# Web UI'yi otomatik tarayıcıda aç
python -m bot.launcher --mode all --open-browser
```

## Çalıştırma (Tekil)

```bash
python -m bot.main
```

### Sık görülen MT5 bağlantı hatası

`RuntimeError: MT5 initialize failed: (-6, 'Terminal: Authorization failed')` hatası genellikle
yanlış hesap bilgisi/sunucu adı veya terminalde açık olan hesabın doğrulama başarısızlığı nedeniyle oluşur.

Kontrol listesi:
- `MT5_TERMINAL_PATH` doğrudan `terminal64.exe` dosyasını göstermeli.
- `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER` değerleri broker hesabınızla birebir aynı olmalı.
- MT5 terminalini manuel açıp aynı bilgilerle giriş yapabildiğinizi doğrulayın.

Not: Bot artık `BOT_DRY_RUN=true` modunda initialize/login hatası alsa bile kapanmaz; canlı veri yerine
offline simülasyon modunda çalışmaya devam eder ve log üzerinde uyarı bırakır.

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

### Arayüz nasıl çalışıyor? (kısa mimari)

- `GET /`:
  - HTML + JS panelini döner (tek sayfa arayüz).
- `GET /api/status`:
  - MT5'e bağlanır, bot ayarları + canlı durum + pozisyonlar + grafik mum verisini JSON olarak döner.
- `POST /api/settings`:
  - Panelde yapılan ayar değişikliklerini alır ve `.env` dosyasına yazar.

Özet akış:
1. Tarayıcı `GET /` ile paneli açar.
2. Panel belirli aralıklarla `GET /api/status` çağırır.
3. Kullanıcı ayar kaydederse `POST /api/settings` ile backend'e gönderilir.
4. Backend ayarları `.env`'ye yazar; sonraki status çağrılarında yeni değerler görünür.

### Web UI açılmıyorsa (hızlı kontrol)

1. Sanal ortamın aktif olduğunu doğrula:
```bash
source .venv/bin/activate
python --version
```
2. Bağımlılıkların kurulu olduğunu doğrula:
```bash
pip install -r requirements.txt
```
3. Sunucuyu local'de başlat:
```bash
python -m bot.webapp
```
4. Tarayıcıdan doğru adrese git:
   - Aynı makineden: `http://127.0.0.1:8085`
   - Sunucu/VPS dışından: `.env` içindeki `WEB_PUBLIC_URL`
5. Port gerçekten dinleniyor mu kontrol et:
```bash
ss -ltnp | rg 8085
```
6. UFW/Firewall/NAT kontrolü yap (VPS ise 8085/TCP açık olmalı).

> Not: `WEB_PUBLIC_URL` sadece arayüzde gösterilen adrestir; Flask hangi adreste/portta yayın yapacağını `WEB_HOST` ve `WEB_PORT` ile belirler.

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

## Desktop GUI (EXE Kontrol Merkezi)

Botun tamamı **tek pencereden** kontrol edilebilen modern bir masaüstü uygulama ile gelir.

```bash
python run_gui.py
```

### Özellikler
- **Tek pencere kontrolü**: Bot, Web UI ve Streamlit dashboard'ı aynı arayüzden başlat/durdur
- **Canlı status göstergesi**: LED + Süreç PID + Mod (Dry Run / Canlı) + Sembol
- **Dashboard sekmesi**: Süreç durumu, hızlı bakış, mevcut `.env` özeti
- **Ayarlar sekmesi**: 25+ ayarın tamamını 7 bölüme ayrılmış arayüzden düzenle → tek tıkla `.env` kaydet
- **Loglar sekmesi**: Alt süreçlerin (bot + web) canlı çıktısı — renkli log, otomatik kaydırma, dosyaya kaydet
- **Acil Durdur**: Tüm süreçleri tek butonla güvenli kapat
- **Tarayıcıda Aç**: Flask Web UI'yi varsayılan tarayıcıda aç
- **.env yöneticisi**: Yükle / Kaydet / Varsayılanlara Sıfırla

### Çalıştırma Modları (run_gui.py)

```bash
python run_gui.py                   # GUI kontrol merkezi (varsayılan)
python run_gui.py --mode bot        # Sadece trading bot (headless)
python run_gui.py --mode web        # Sadece Flask web arayüzü
python run_gui.py --mode dashboard  # Streamlit dashboard
python run_gui.py --mode all        # Bot + Web + Dashboard (launcher)
```

## EXE Oluşturma (Windows)

Tek dosya EXE üretmek için:

```bash
python build_exe.py
```

Çıktı:
- `dist/AITraderBot.exe`  (Windows)
- `dist/AITraderBot`       (Linux)

**Kullanım:**
```bash
AITraderBot.exe                 # GUI kontrol merkezi
AITraderBot.exe --mode bot      # Sadece bot (headless)
AITraderBot.exe --mode web      # Sadece web UI
AITraderBot.exe --mode all      # Bot + Web + Dashboard
```

EXE içinde bot, Flask web arayüzü ve masaüstü GUI birlikte paketlenir. GUI penceresinden `Bot Başlat` / `Web UI Başlat` butonlarına basıldığında, EXE kendisini uygun `--mode` argümanıyla alt süreç olarak başlatır.

`.env` dosyası EXE ile **aynı klasörde** aranır — EXE'yi taşıdığınızda `.env` dosyasını da yanına kopyalamayı unutmayın.

## Sorumluluk Reddi

Bu proje şablondur, yatırım tavsiyesi değildir. Gerçek hesapta kullanmadan önce demo ortamda test edilmelidir.

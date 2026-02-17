# AI Trader Bot - Tam Ozellik Dokumantasyonu

## Genel Bakis

AI Trader Bot, MetaTrader 5 uzerinde calisan, yapay zeka destekli, tamamen otonom calismaya
yetenekli bir algoritmik trading botudur. 83 Python modulu ve ~25.000 satir koddan olusmaktadir.
15'ten fazla AI alt sistemi, 12+ teknik gosterge, kapsamli risk yonetimi, ogrenme motoru,
gercek zamanli terminal dashboard'u ve Telegram uzaktan komut sistemi ile donatilmistir.

**Platform:** MetaTrader 5 (Windows VDS)
**Birincil Enstruman:** GOLD / XAUUSD (Altin)
**Broker:** XMGlobal
**Dil:** Python 3.10+

---

## BOLUM 1: TEKNIK GOSTERGELER VE SINYAL TESPITI

### 1.1 Fair Value Gap (FVG)
- 3 mumlu geri bakis ile fiyat bosluklarini tespit eder
- Piyasadaki likidite dengesizliklerini yakalar
- `fvg_bullish` ve `fvg_bearish` sinyalleri uretir
- Konfigurasyon: `features.use_fvg: true/false`

### 1.2 Stochastic Osilatoru
- K% ve D% cizgileri (14/3 periyot)
- Asiri satim (<20) ve asiri alim (>80) bolgelerini belirler
- `stochastic` (asiri satim) ve `stochastic_overbought` sinyalleri uretir
- Konfigurasyon: `features.use_stochastic: true/false`

### 1.3 Bollinger Bantlari
- 20 periyotluk SMA +/- 2 standart sapma
- Alt bant temasi ve ust bant temasi tespiti
- Ortalamaya donus (mean reversion) ve bant kirisi stratejileri
- `bollinger` (alt bant) ve `bollinger_upper` (ust bant) sinyalleri
- Konfigurasyon: `features.use_bollinger: true/false`

### 1.4 Hacim Analizi
- Tick hacmi bazli trend tespiti
- 20 mumlu ortalamaya gore hacim gucu hesaplaması
- Hacim trendi: Yukselis (Rising) / Dusus (Falling) / Sabit (Stable)
- Trend onay mekanizmasi olarak kullanilir
- Konfigurasyon: `features.use_volume: true/false`

### 1.5 Kirilim (Breakout) Tespiti
- 50 mumlu yuksek/dusuk seviyelerden kirilim algilama
- Hacim onayi ile sahte kirilim filtresi
- Kirilim yonu ve guc seviyesi belirleme
- Konfigurasyon: `features.use_breakout: true/false`

### 1.6 ATR (Average True Range)
- 14 periyotluk volatilite olcumu
- TP/SL mesafesi hesaplamalarinda temel referans
- Dinamik lot buyuklugu ayarinda kullanim
- Yuksek ATR esigi asildinda lot kucultme (`atr_high_threshold`, `atr_lot_reduction`)

### 1.7 EMA (Ustel Hareketli Ortalama)
- EMA 9, 20, 50, 200 periyot hesaplamalari
- EMA 20/50 kesisimi ile trend yonu tespiti
- Fiyat-EMA mesafesi analizi ile trend gucu olcumu

### 1.8 MACD (Moving Average Convergence Divergence)
- Sinyal cizgisi kesisim tespiti
- Histogram analizi (pozitif/negatif momentum)
- Momentum degisim erken uyarisi

### 1.9 RSI (Relative Strength Index)
- 14 periyotluk RSI degeri hesaplama
- Asiri alim (>70) ve asiri satim (<30) tespiti
- Trend dogrulama icin yonu ve seviyesi kullanilir

### 1.10 ADX (Average Directional Index)
- Trend gucu olcumu (0-100 skala)
- Guclu trend: ADX > 30
- Zayif/yatay piyasa: ADX < 20
- Trend varliginda strateji agresiflik ayari

### 1.11 VWAP (Volume Weighted Average Price)
- Hacim agirlikli ortalama fiyat hesaplama
- Kurumsal seviye hizalamasi tespiti
- Fiyatin VWAP ustunde/altinda konumu analizi

### 1.12 Williams %R
- Alternatif asiri alim/satim osilatoru
- -80 altinda asiri satim, -20 ustunde asiri alim
- Stochastic ile birlikte konfluans onay mekanizmasi

### 1.13 Ichimoku Bulutu
- Tenkan-sen / Kijun-sen kesisim sinyalleri
- Bulut (Kumo) ustunde/altinda fiyat pozisyonu
- Coklu zaman dilimi trend onaylama

### 1.14 OBV (On-Balance Volume)
- Kumulatif hacim gosterge hesaplama
- OBV diverjans tespiti (fiyat-hacim uyumsuzlugu)
- Trend dogrulama ve erken donus uyarisi

---

## BOLUM 2: PIYASA REJIMI TESPITI

### 2.1 Trend Rejimi
- EMA 20/50 kesisimi + ATR ortalamanin uzerinde = Trend piyasasi
- Trend gucune gore strateji parametreleri ayarlanir
- Daha agresif TP hedefleri ve genis SL

### 2.2 Yatay (Range) Rejim
- EMA yakinsamasi + ATR sabit/dusuk = Yatay piyasa
- Muhafazakar islem parametreleri otomatik uygulanir
- Dar TP, siki SL, dusuk lot

### 2.3 Notr Rejim
- Belirsiz piyasa kosullari (trend ve range arasinda)
- Islem skorlari daha dusuk hesaplanir
- Daha secici filtreleme uygulanir

### 2.4 Rejim Bazli Parametre Ayarlama
- Her rejim icin bagimsiz TP/SL carpanlari
- Lot buyuklugu rejime gore otomatik ayarlanir
- Sinyal agirliklari rejime gore degisir

---

## BOLUM 3: GUVEN VE SKOR SISTEMI

### 3.1 Guven Skoru (Confidence Score) — 0-100
- Aktif sinyal sayisi (her biri +20 puan)
- ATR karaliligi (+15 puan)
- Dusuk spread (<1.5 pip = +10 puan)
- Trend hizalamasi (+20 puan)
- Yuksek likidite saati (Londra/NY = +10 puan)
- Minimum esik: `filters.min_confidence_score` (varsayilan: 40)

### 3.2 Toplam Skor (Total Score) — 0-100
- Sinyal skoru: 0-25 (aktif sinyal sayisi ve kalitesi)
- Zaman kalitesi: 0-10 (islem saati performansi)
- Trend gucu: 0-20 (EMA mesafesi, yon tutarliligi, RSI)
- Mum yapisi: 0-10 (desen kalitesi)
- Spread skoru: 0-10 (dusuk spread = yuksek skor)
- Hacim skoru: 0-10 (hacim gucu ve trendi)
- TP bileseni: 0-25 (TP ulasilabilirlik puani)
- **Islem acma esigi: Toplam Skor >= 85**
- Minimum esik: `filters.min_signal_score` (varsayilan: 30)

### 3.3 Trend Gucu — 0-100
- EMA mesafesi (0-35 puan)
- Son 10 mumda yon tutarliligi (0-35 puan)
- RSI seviyesi (0-30 puan)

### 3.4 Islem Guc Endeksi (Trade Power Index) — 0-10
- Sinyal gucu, ATR, hacim ve trend faktorlerinden bilesik hesaplama
- Dashboard'da gorsel cubuk olarak gosterilir
- Hizli bakista islem kalitesi degerlendirmesi

---

## BOLUM 4: TP (TAKE PROFIT) YONETIM SISTEMI

### 4.1 TP Skor (TP Feasibility Score) — 0-100
- ATR-mesafe uyumu (+25 puan)
- Aktif sinyaller (her biri +10 puan)
- Yuksek performansli sinyal kombinasyonlari (+15 puan)
- Trend hizalamasi (+15 puan)
- Optimal islem saati 10-17 UTC (+10 puan)
- Hacim momentumu (+10 puan)
- Dusuk spread (+5 puan)
- Minimum esik: `filters.min_tp_score` (varsayilan: 8.0)

### 4.2 TP Guven Skoru (TP Confidence Score)
- Aktif sinyal sayisi, ATR karaliligi, EMA hizalamasi
- Spread, mum rengi, optimal saat (12-17h UTC) faktorleri
- Esik degerinin altindaysa islem atlanir

### 4.3 TP Kilit Sistemi (TP Lock)
Detayli TP kalite degerlendirmesi:
- Sinyal sayisi (2+ sinyal = +15/25 puan)
- Sinyal kombinasyon basari orani (>=%85 = +20 puan)
- EMA hizalamasi (+10 puan)
- ATR beklenen TP araliginda (+10 puan)
- Optimal UTC saat 10-17 (+10 puan)
- Mum deseni (Marubozu/Engulfing = +10 puan)
- Dusuk spread (<1.5 pip = +5 puan)

### 4.4 TP Ulasilabilirlik Kontrolu
- Ortalama ATR >= TP mesafesi x 0.75 ise TP ulasilabilir
- Degilse islem atlanir ve sebep loglanir

### 4.5 TP Sure Tahmini
- Formul: `(TP mesafesi / ortalama ATR) x 5 dakika`
- `max_tp_minutes` esiginin uzerindeyse islem atlanir (varsayilan: 20 dk)

### 4.6 TP Olasilik Motoru
- Son 1000 mumda benzer piyasa kosullarini arar
- Eslestirme kriterleri: RSI +-5, MACD egimi, trend, ATR +-20%, desen
- Tarihi benzerlik bazli basari olasiligi hesaplar
- Minimum olasilik: `filters.min_tp_success_likelihood` (varsayilan: 0.45)

### 4.7 TP Sure Simulasyonu
- Son 12 mumda TP vuruslarini simule eder
- Ortalama TP suresi tahmini cikarir

### 4.8 Dinamik TP/SL Hesaplama
- **Trend-Bilinçli:** Guclu trend (>%80) = 2x ATR TP; zayif trend (<%40) = 1x ATR TP
- **Seans-Bilinçli:** Londra/NY overlap = 1.15x carpan; Asya saatleri = 0.85x
- **ATR-Bazli:** Birincil TP/SL deger 14 periyot ATR'den turetilir
- **Min/Maks Kisitlama:** `min_tp_pips` (400) ve `max_tp_pips` (1500)
- **Risk/Odul Zorunlulugu:** Minimum RR orani 1.2 (ayarlanabilir 1.5-5.0)

### 4.9 Trailing Stop Stratejisi
- **Kar Bozulma Korumasi:** Tepe >%30 ve mevcut <%10 ise kar kilitle
- **Kademeli Kilitleme:** %15→%12 kilitle, %25→%22, ..., %95→%93
- **Breakeven Hareketi:** %15-25 karda SL'yi girise cek + %3 tampon
- **Tepe Ilerleme Takibi:** En yuksek ilerlemeyi hafizada tutar

### 4.10 Akilli Trailing TP
- Fiyat TP mesafesinin %70'ine ulasinca TP yukari kaydirilir
- Garantili kar kilitlenir
- "Geri verme" onlenir

---

## BOLUM 5: RISK YONETIMI

### 5.1 Dinamik Lot Hesaplama
- ATR degerine gore lot buyuklugu ayarlama
- Spread yuksekse lot otomatik kucultme
- ATR esik degerini asarsa lot azaltma (`atr_lot_reduction`: 0.3)
- Toparlanma modunda lot %60'a dusurulur
- AI Brain 0.3x-2.0x carpan araligi ile override edebilir
- Temel lot: `risk.lot_size` (varsayilan: 0.01)

### 5.2 Risk Isisi Skoru (Risk Heat Score) — 0-10
- **Volatilite:** ATR orani (mevcut/ortalama)
- **Spread:** Kalite degerlendirmesi (0-2 pip = en iyi)
- **Likidite:** Hacim orani (mevcut/ortalama)
- **Haber Etkisi:** Takvim olaylari algilama
- **Gun Ici Saat:** Seans risk profili
- **Modlar:**
  - "safe" (guvenli) → lot kucultme
  - "normal" → standart islem
  - "block" (engel) → islem yapilmaz

### 5.3 Trailing Stop Sistemi
- Fiyat TP mesafesinin %70'ine ulasinca SL breakeven'a cekilir
- %90 seviyesinde ikinci ayarlama yapilir
- Kademeli kar korumasi ile zarar minimizasyonu
- `risk.enable_stop_loss: false` → SL konulmaz, yalnizca trailing ile korunur
- `risk.enable_stop_loss: true` → Sabit SL + trailing birlikte

### 5.4 Islem Korumasi (Trade Guard)
On-islem dogrulama katmani:
- Spread kontrolu (maks 10 pip GOLD, 5 pip diger)
- SL mesafesi kontrolu (min ATR'nin %10'u)
- TP/SL gecerliligi (TP > SL, ters degil)
- Risk/Odul orani kontrolu (min 1.2)

### 5.5 Spread Filtresi
- Spread pip cinsinden hesaplama (GOLD icin 0.01 pip degeri)
- Maksimum spread esigi: `risk.spread_max` (varsayilan: 5.0)
- Spread loglama ve trend analizi
- Otomatik lot kucultme yuksek spread'de

### 5.6 Cooldown Korumasi
- Islemler arasi minimum bekleme suresi
- Intikam islemi (revenge trading) onleme
- Ayar: `risk.cooldown_minutes` (varsayilan: 3 dk)
- Nanoscalper modu: `cooldown_seconds` (varsayilan: 30 sn)

### 5.7 SL Serisi Korumasi
- Ust uste N adet SL sonrasi islem otomatik durdurulur
- Ayar: `execution.max_consecutive_sl` (varsayilan: 3)
- Ardisik kayip sayaci tutulur

### 5.8 Toparlanma Modu (Recovery Mode)
- 5 islemde 3 SL sonrasi otomatik aktif olur
- Skor esigi yukseltilir (daha secici islem)
- Lot buyuklugu %60'a dusurulur
- 3 ardisik TP ile toparlanma modundan cikar
- Tek seferde kurtarma degil, kademeli iyilesme

### 5.9 CPU Yuku Korumasi
- Sistem CPU yuku esigi asarsa islem yapilmaz
- Ayar: `execution.max_cpu_load_ratio` (varsayilan: 1.0 = %100)
- Sistem kararliligini korur

### 5.10 Pozisyon Limiti
- Ayni anda acik pozisyon sayisi sinirlandirilir
- Ayar: `risk.max_positions` (varsayilan: 1)
- Asiri kaldiraclama onlenir

### 5.11 Zaman Siniri
- Acik pozisyon icin maksimum tutma suresi
- Ayar: `risk.time_limit_minutes` (varsayilan: 30 dk)
- Sure dolunca pozisyon otomatik kapatilir

---

## BOLUM 6: FILTRELER

### 6.1 Mum Yapisi Filtresi
Son 2 mumu inceler:
- **Impulsif mum:** govde >= mumun %60'i
- **Yutan desen (Engulfing):** onceki mumu tamamen kapsar
- **Pin bar:** fitil/govde orani >= 0.55

### 6.2 Trend Filtresi
Islem yonu dogrulamasi:
- EMA egim yonu (yukari/asagi)
- RSI seviyesi (alis icin >50, satis icin <50)
- Islem yonu trende ters ise filtrelenir

### 6.3 Mikro Firsat Filtresi
3 tetikleyici kosul:
- Spread daralmasi (son 3 mumda %15 sikisma)
- ATR ani yukselmesi (>20 mumlu ortalamanin %130'u)
- Bollinger banti temasi (fiyat banti kirar)
- Ayar: `features.micro_scalping: true/false`

### 6.4 Momentum Spike Tespiti
- Fiyat hareketi >= %0.15
- Hacim ani artisi (>= 20 mumlu ortalamanin 1.5 kati)
- Buyuk mum govdesi (>= aralik %60)
- Ani momentum degisimleri icin erken alarm

### 6.5 Mum Desen Eslestirme
- **Pin bar:** fitil/govde orani >= 0.55
- **Yutan desen:** onceki mumu tamamen kapsar
- **Marubozu:** govde >= %80, fitil <= %10
- Kaliteli desen = ekstra skor bonusu

### 6.6 Desen Benzerlik Kontrolu
- Tarihi benzerleri arar (RSI +-5, MACD egimi +-10%)
- Benzer desenlerin >= %80 TP basarisi gerekir
- Basari esiginin altindaki desenler filtrelenir

### 6.7 Coklu Zaman Dilimi Dogrulamasi (MTF)
- M5, M15, H1 zaman dilimlerinde tutarlilik kontrolu
- EMA50 > EMA200 yukari trend icin
- Sinyal birlesik trend ile uyusmali
- Uyumsuzluk durumunda islem atlanir

### 6.8 Zaman Kalitesi Filtresi
- Mevcut saat icin >= %75 basari orani gerekli
- Minimum 5 ornek gerektirir
- Yetersiz veri varsa filtre devre disi kalir

### 6.9 Saat Bazli Agirlik Ayarlama
- Tarihi saatlik performansa gore skor carpani
- TP orani >= %85 = x1.15 carpan
- TP orani <= %65 = x0.9 carpan
- Performans verisine gore dinamik ayarlama

### 6.10 Sinyal Backtest Dogrulamasi
- Sinyal turlerinin son 20 olayda >= %75 basari orani kontrolu
- Basarisiz sinyaller otomatik filtrelenir

### 6.11 Sinyal Gecmis Kontrolu
- Son 30 gundeki sinyal basari oranini kontrol eder
- >= %75 TP orani gerektirir
- Uzun vadeli performans dogrulama

---

## BOLUM 7: AI BRAIN (YAPAY ZEKA MERKEZI)

### 7.1 Genel Yapi
AI Brain, botun tum islem kararlarini alan merkezi yapay zeka modulu.
- Islem giris/cikis kararlari
- Lot buyuklugu, TP/SL mesafeleri
- Hangi sinyallerin kullanilacagi
- Risk yonetimi parametreleri
- Trailing stop ve pozisyon yonetimi
- Her islemden ogrenir ve kendini optimize eder

### 7.2 Kontrol Katmanlari
- `override_strategy: true` → AI islem giris kararlarini kontrol eder
- `override_risk: true` → AI lot/TP/SL ayarlarini kontrol eder
- `override_features: true` → AI hangi sinyalleri kullanacagini belirler
- `override_filters: true` → AI esik degerlerini dinamik ayarlar

### 7.3 Guven ve Kalite Esikleri
- `min_ai_confidence: 45` → AI minimum guven skoru (0-100)
- `min_trade_quality: 35` → Minimum piyasa kalitesi (0-100)
- Her iki esik de karsilanmalidir islem icin

### 7.4 Lot Carpan Sinirlari
- `max_lot_multiplier: 2.0` → AI max lot carpani
- `min_lot_multiplier: 0.3` → AI min lot carpani
- AI piyasa kalitesine gore carpani dinamik ayarlar

### 7.5 Risk/Odul Sinirlari
- `max_rr_ratio: 5.0` → Maksimum risk/odul orani
- `min_rr_ratio: 1.5` → Minimum risk/odul orani

### 7.6 Ogrenme
- `learning_rate: 0.15` → Ogrenme hizi (0.05-0.30)
- Dusuk deger = yavas ama kararli adaptasyon
- Yuksek deger = hizli ama oynak adaptasyon
- `min_trades_for_optimization: 5` → Optimizasyon icin min islem
- `optimization_interval_trades: 10` → Her 10 islemde optimize et

### 7.7 AI Temel Fonksiyonlari
- `ai_evaluate_trade()` → Komple islem degerlendirmesi
- `ai_evaluate_position()` → Acik pozisyon yonetimi
- `ai_record_trade_outcome()` → Sonuctan ogrenme
- `ai_get_dashboard_info()` → Dashboard icin AI metrikleri

---

## BOLUM 8: AI OTONOM KONTROLCU

### 8.1 Genel Yapi
Bot tamamen kendi kendine calisir:
- Kendini iyilestirir (hata tespiti ve otomatik duzeltme)
- Strateji evrimi (evrimsel algoritma ile parametre optimizasyonu)
- Servet yonetimi (drawdown koruma, bilesik buyume, gunluk hedefler)
- Devre kesici (kritik sorunlarda otomatik durdurma)
- Ayar: `ai_autonomous.enabled: true/false`

### 8.2 Kendini Iyilestirme (Self-Healing)
- `self_healing_interval: 900` → Tarama araligi (15 dakika)
- `auto_fix_signals: true` → Dusuk performansli sinyalleri otomatik devre disi birak
- `auto_fix_config: true` → Config sorunlarini otomatik duzelt
- Hata izleme ve analiz
- Agirlik ayarlama onerileri

### 8.3 Strateji Evrimi (Genetic Algorithm)
- `evolution_interval_trades: 30` → Her 30 islemde bir evrim calistir
- `evolution_population_size: 12` → 12 aday parametre seti (genom)
- `min_fitness_to_apply: 30` → Evolved parametreleri uygulamak icin min fitness
- **Evrim Sureci:**
  1. Populasyon olusturma (12 farkli parametre seti)
  2. Her birisini son veriler uzerinde backtest ile degerlendirme
  3. En basarili ebeveynleri secme (selection)
  4. Parametreleri birlestirme (crossover)
  5. Rastgele degisiklik ekleme (mutation)
  6. En iyi genomu uygulama (fitness > 30 ise)
- Takip: en_iyi_genom, fitness_gecmisi, uygulanan_parametreler

### 8.4 Servet Yonetimi (Wealth Management)
- `daily_target_pips: 50` → Gunluk kar hedefi
- `daily_loss_limit_pips: -100` → Gunluk kayip limiti (asinca islem durur)
- `weekly_target_pips: 300` → Haftalik kar hedefi
- `max_compound_level: 10` → Maksimum bilesik buyume seviyesi
- Otomatik lot artisi basarili gunlerden sonra
- Seans bazli islem onerisi (en iyi saatler)

### 8.5 Devre Kesici (Circuit Breaker)
- `circuit_breaker_enabled: true` → Devre kesici aktif
- `circuit_breaker_cooldown: 30` → Durdurma suresi (30 dakika)
- Kritik hata tespit edilince islem otomatik durur
- Soguma suresi sonrasi otomatik devam
- Gunluk kayip limiti asildinda tetiklenir

### 8.6 Calisma Modlari
- **Aggressive (Agresif):** Yuksek lot, genis TP hedefleri
- **Normal:** Standart parametreler
- **Cautious (Temkinli):** Dusuk lot, siki filtreler
- **Defensive (Savunma):** Minimum risk, en secici filtreler
- **Paused (Duraklatilmis):** Islem yok, sadece izleme
- Mod gecisi: drawdown, kazanma orani, equity durumuna gore otomatik

---

## BOLUM 9: AI ALT SISTEMLERI

### 9.1 AI Piyasa Analizcisi (AI Market Analyzer)
Cok boyutlu piyasa analizi:
- **Coklu zaman dilimi trendleri:** Mikro (5 mum), kisa (20), orta (50)
- **Volatilite profili:** ATR yuzdelik dilimi, genislik/daralma
- **Likidite analizi:** Hacim gucu, spread kalitesi
- **Piyasa fazı:** Birikim (Accumulation) / Yukselis (Markup) / Dagitim (Distribution) / Dusus (Markdown)
- **Tuzak tespiti:** Stop avlari, sahte kirilimlar, likidite tararmalari
- **Emir akisi:** Hacim profili, delta, dengesizlikler
- **Desen tanima:** Arz/talep bolgeleri, emir bloklari

### 9.2 AI Hafiza (AI Memory)
Kalici ogrenme veritabani:
- Her islemi kaydeder (giris fiyati, cikis, sonuc, piyasa kosullari)
- Ogrenmis desenleri saklar (hangi kosullar = TP basarisi)
- Optimize edilmis parametreleri tutar (faz bazinda en iyi config)
- Tarihi desenleri geri getirir (desen eslestirme icin)
- Eslestirme kriterleri: RSI benzerlik, MACD, trend, ATR araligi

### 9.3 AI Kendini Iyilestirici (Self-Healer)
Otonom hata tespiti ve duzeltme:
- Dusuk performansli sinyalleri tespit eder, otomatik devre disi birakir
- Bozuk ayarlari duzeltir
- Hatalari kayit altina alir ve analiz eder
- Sinyal agirligi degisiklikleri onerir
- Duzenli saglik taramalari yapar

### 9.4 AI Strateji Evrimi (Strategy Evolver)
Genetik algoritma ile optimizasyon:
- 12 aday parametre seti (populasyon)
- Her birini son veriler uzerinde degerlendirir (fitness)
- En basarili ana stratejileri birlestirerek yeni nesil uretir
- Rastgele mutasyonlar ile yerel optimumdan kacinir
- En iyi genom fitness > 30 ise uygulanir

### 9.5 AI Pozisyon Yoneticisi (Position Manager)
Acik islem yonetimi kararlari:
- **Hold:** Pozisyonu tut, kosullar uygun
- **Close:** Piyasa bozuldu, hemen cik
- **Move SL:** SL'yi guncelle (trailing)
- **Trail:** Kademeli SL ayarlamasi
- **Scale:** Kazanan pozisyona ekleme yap

### 9.6 AI Risk Yoneticisi (Risk Manager)
Dinamik risk hesaplama:
- Lot carpani: 0.3-2.0x (piyasa kalitesine gore)
- TP/SL carpanlari: Volatiliteye gore ayarlanir
- Maksimum tutma suresi belirleme
- Trailing aktivasyon zamani
- Risk seviyesi: Guvenli / Normal / Agresif

### 9.7 AI Konfluans Motoru (Confluence Engine)
Cok faktorlu konfluans puanlama:
- 15'ten fazla sinyal/gostergeyi birlestir
- Konfluans notu: A+, A, B, C, D, F
- Agirliklar: teknik kurulum (%30), trend (%25), zaman (%15), konfluans (%30)
- "AI onayli" islem icin minimum konfluans notu gerekir

### 9.8 AI Akilli Giris (Smart Entry)
Giris kalitesi degerlendirmesi:
- Mum icindeki optimal giris noktasi hesaplama
- Beklenen TP vurus olasiligi
- Giris degerlendirmesi: zayif / orta / iyi / mukemmel
- En iyi RR orani icin zamanlama optimizasyonu

### 9.9 AI Tuzak Dedektoru (Trap Detector)
Stop-avlama ve sahte kirilim tespiti:
- Ani geri donusleri tanimlar (kurumsal aktivite)
- Stop seviyesi taramalarini tespit eder
- Likidite avlama islemlerini isaret eder
- Acik tuzak kurulumlarindan kacinir

### 9.10 AI Emir Akisi Analizcisi (Order Flow)
Piyasa mikro yapi analizi:
- Her fiyat seviyesinde hacim (hacim profili)
- Delta (alis - satis hacmi)
- Dengesizlikler (alisin satistan fazla oldugu yerler)
- Kurumsal aktivite izleri

### 9.11 AI Desen Ustasi (Pattern Master)
Gelismis desen tanima:
- Arz/talep bolgeleri
- Emir bloklari (konsolidasyon kirilislari)
- Yapi kirilislari (yeni zirve/dipler)
- Konfluans bolgeleri (birden fazla seviyenin hizalanmasi)

### 9.12 Akilli Ogrenici (Smart Learner)
Desen bazli karar verme:
- **Parmak Izi:** Piyasa anlık goruntusu (RSI, MACD, ATR, trend)
- **Desen Eslestirme:** Tarihi benzer kurulumlari bulma
- **Basari Orani:** Benzer desenler icin tarihi TP olasiligi
- **Oneri:** Ogrenmis desenlere gore islem yap veya atla
- **Guven:** Tahmine ne kadar guvenilir (0-100)

---

## BOLUM 10: NANOSCALPER MODU

### 10.1 Genel Yapi
M1/M5/M15 agresif scalping modu:
- Hizli giris-cikis, kucuk-orta lot, siki TP/SL
- Telegram'dan `/ns` komutu ile acilip kapatilabilir
- Ayar: `nanoscalper.enabled: true/false`

### 10.2 Zaman Dilimi Modlari
| Mod | TP (ATR) | SL (ATR) | Maks Sure | Ozellik |
|-----|----------|----------|-----------|---------|
| M1  | 0.6x     | 0.3x     | 5 dk      | Ultra-agresif scalp |
| M5  | 1.0x     | 0.4x     | 15 dk     | Standart scalp |
| M15 | 1.3x     | 0.5x     | 30 dk     | Genis scalp |

### 10.3 Lot Yonetimi
- Varsayilan lot: `nanoscalper.lot_size` (0.05)
- Min lot: `nanoscalper.min_lot_size` (0.05)
- Maks lot: `nanoscalper.max_lot_size` (1.0)
- Telegram'dan `/ns lot <deger>` ile ayarlanabilir

### 10.4 Scalper Esikleri
- `min_confidence: 15` → Dusuk guven esigi (hiz icin)
- `min_rr_ratio: 1.2` → Dusuk RR (hizli scalp icin)
- `cooldown_seconds: 30` → Islemler arasi bekleme
- `max_trades_per_hour: 10` → Saatlik max islem siniri

### 10.5 Mod Yonetimi
- `mode: "M5"` → Aktif zaman dilimi
- `m1_enabled: true` → M1 izni
- `m5_enabled: true` → M5 izni
- `m15_enabled: true` → M15 izni
- Telegram'dan `/ns mode M1/M5/M15` ile degistirilebilir

---

## BOLUM 11: BACKTEST SISTEMI

### 11.1 Backtest Motoru
- Tarihi veri uzerinde tam strateji simulasyonu
- MT5 `copy_rates_range` ile veri cekilir
- Gercek islem yapmadan test edilir
- Ayar: `backtest.enabled: true/false`

### 11.2 Backtest Parametreleri
- `start_date: "2025-01-01"` → Test baslangic tarihi
- `end_date: "2025-01-31"` → Test bitis tarihi
- `timeframes: ["M5", "M15", "H1"]` → Test edilecek zaman dilimleri
- `initial_balance: 10000.0` → Sanal baslangic bakiyesi
- `report_dir: "logs/backtest_reports"` → Rapor kayit klasoru

### 11.3 Backtest Sureci
1. Tarihi barlari getir (date_from → date_to)
2. Her mum uzerinde ileri yuruyerek ilerle
3. Her barda strateji degerlendirmesi yap
4. TP/SL bazinda sanal islem giris/cikis simule et
5. Sonuclari kaydet (kazanc/kayip, sure, kullanilan sinyaller)
6. Istatistik ve grafikler uret
7. Sonuclari Telegram'a gonder (opsiyonel)

### 11.4 Bildirimler
- `send_signals_to_telegram: true` → Her sanal islemi Telegram'a gonder
- `send_report_to_telegram: true` → Test bitince raporu gonder

### 11.5 Backtest Dogrulama
- Guvenilir analiz icin minimum 60 bar gerekir
- Islem kalitesi filtreleri (en az 2 temel sinyal)
- Ardisik SL serisi yonetimi
- Cooldown zorlamasi simulasyonda da gecerli

### 11.6 Ders Cikarma (Backtest Lessons)
- Kazanc/kayip desenlerini tanimlar
- En iyi sinyal kombinasyonlarini cikarir
- Optimal gun ici saat analizi
- Parametre ayarlama onerileri sunar

---

## BOLUM 12: TELEGRAM KOMUT SISTEMI

### 12.1 Temel Komutlar
| Komut | Aciklama |
|-------|----------|
| `/start` | Botu baslat |
| `/status` | Mevcut islem durumu ve istatistikler |
| `/help` | Komut listesi ve kullanim kilavuzu |

### 12.2 Islem Kontrol Komutlari
| Komut | Aciklama |
|-------|----------|
| `/trade on` | Otomatik islemi ac |
| `/trade off` | Otomatik islemi kapat (manuel mod) |

### 12.3 Nanoscalper Komutlari
| Komut | Aciklama |
|-------|----------|
| `/ns` | Nanoscalper'i ac/kapat |
| `/ns mode <M1\|M5\|M15>` | Scalping zaman dilimini degistir |
| `/ns lot <0.05-1.0>` | Lot buyuklugunu ayarla |
| `/ns m1 on/off` | M1 modunu ac/kapat |
| `/ns m5 on/off` | M5 modunu ac/kapat |
| `/ns m15 on/off` | M15 modunu ac/kapat |

### 12.4 Bilgi Sorgulama Komutlari
| Komut | Aciklama |
|-------|----------|
| `/market` | Mevcut piyasa analizi |
| `/pairs` | Aktif islem ciftleri |
| `/performance` | Bugunun kar/zarar istatistikleri |
| `/signals` | Mevcut aktif sinyaller |
| `/tp <sembol>` | Take-profit olasiligi |
| `/times` | Optimal islem saatleri |

### 12.5 Konfigurasyon ve Ogrenme Komutlari
| Komut | Aciklama |
|-------|----------|
| `/config` | Mevcut konfigurasyonu goster |
| `/learn` | Zorunlu ogrenme guncellemesi |
| `/reset` | Ogrenme verilerini sifirla |
| `/optimize` | Parametre optimizasyonu calistir |
| `/thresholds` | Mevcut skor esiklerini goster |

### 12.6 Backtest ve Analiz Komutlari
| Komut | Aciklama |
|-------|----------|
| `/backtest start <tarih> <tarih>` | Tarihi backtest baslat |
| `/backtest stop` | Calisan backtest'i durdur |
| `/backtest report` | Backtest sonuclarini goruntule |
| `/analysis` | Piyasa mikro yapi analizi |
| `/patterns` | Taninan mum desenleri |
| `/levels` | Destek/direnç bolgeleri |
| `/traps` | Tespit edilen piyasa tuzaklari |

### 12.7 Raporlama Komutlari
| Komut | Aciklama |
|-------|----------|
| `/daily` | Gunluk strateji raporu |
| `/weekly` | Haftalik performans ozeti |
| `/report` | Manuel rapor uretimi |

### 12.8 AI Brain ve Otonom Komutlari
| Komut | Aciklama |
|-------|----------|
| `/ai status` | AI beyin mevcut durumu |
| `/ai learn` | Zorunlu AI ogrenme dongüsü |
| `/ai evolve` | Strateji evrimi tetikle |
| `/autonomous on/off` | Tam otonomi ac/kapat |
| `/heal` | Zorunlu kendini iyilestirme taramasi |
| `/health` | Sistem saglik kontrolu |

### 12.9 Sistem Komutlari
| Komut | Aciklama |
|-------|----------|
| `/log` | Son log kayitlari |
| `/debug` | Hata ayiklama modunu ac |
| `/shutdown` | Botu duzgun sekilde kapat |

---

## BOLUM 13: BILDIRIM SISTEMI

### 13.1 Telegram Bildirimleri
- Islem acma/kapama bildirimleri (sinyal isimleri, skor, TP/SL seviyeleri)
- Atlanan islem aciklamalari (neden reddedildi, filtre bilgisi)
- Gunluk strateji raporlari (tum islemler, kazanma orani, performans)
- Hata ve uyari bildirimleri
- AI durum raporlari
- Backtest tamamlanma bildirimleri
- Uzun mesajlar otomatik bolunur (4000 karakter siniri)
- SSL/TLS sertifika yonetimi (kurumsal proxy destegi)
- Asenkron mesaj gonderimi
- Long-polling ile mesaj alimi (30 dakikaya kadar aralik)
- Ayar: `telegram.enabled`, `telegram.token`, `telegram.chat_id`

### 13.2 E-posta Bildirimleri
- SMTP ile SSL/TLS destekli e-posta gonderimi
- Gunluk raporlar (opsiyonel)
- Islem bildirimleri (opsiyonel)
- Hata uyarilari (opsiyonel)
- Gun sonu ozetleri
- Ayarlar:
  - `email.enabled: true/false`
  - `email.smtp_host`, `email.smtp_port`
  - `email.username`, `email.password`
  - `email.from_address`, `email.to_address`
  - `email.use_tls: true/false`

---

## BOLUM 14: RAPORLAMA VE LOGLAMA

### 14.1 Islem Logu (trades.csv)
CSV formatinda detayli islem kaydi:
- Zaman damgasi, sembol, islem tipi (long/short), fiyat
- TP/SL sonucu, sure (dakika), aktif sinyaller, skorlar
- ATR degeri, TP mesafesi (pip), pip degisimi
- Yorum (insan tarafindan okunabilir ozet)

### 14.2 Gunluk Strateji Raporu (daily_report.txt)
- Tarih
- Toplam islem sayisi
- TP/SL orani (orn: "3 TP / 1 SL")
- Ortalama pip kazanci
- En guclu sinyal (kazanma oranina gore)
- TP kilit kararlari ozeti
- Esik degeri onerileri

### 14.3 Kacirulan Islem Analizi (atlananlar.csv, atlananlar_review.csv)
- Atlanan islemlerin gercekte TP'ye ulasip ulasmadigini kontrol eder
- En kisitlayici filtreyi belirler
- Esik ayarlama onerileri sunar
- Fazla filtreleme durumunda uyari verir

### 14.4 TP Gecmis Logu (tp_history.csv)
- Her islem icin TP suresi, TP skoru ve sonuc kaydi
- Saatlik analiz icin veri toplama

### 14.5 Spread Logu (spread.csv)
- Sembol bazinda spread gecmisi
- Spread trend analizi icin veri

### 14.6 TP Kilit Kararlari (tp_lock_decisions.csv)
- TP dogrulama sistemi kararlari
- Neden kabul/red edildi bilgisi

### 14.7 Sinyal Isitma Haritasi (signal_heatmap.json)
- Saatlik sinyal basari istatistikleri
- Sinyal bazinda TP/SL kaydi
- Her sinyal icin en iyi/en kotu saatler
- Skor esiklerini otomatik ayarlamak icin kullanilir

### 14.8 Log Dosyasi (bot.log)
- **DEBUG:** Detayli hesaplama/karar izleri
- **INFO:** Islem aksiyonlari, sinyaller, onemli kararlar
- **WARNING:** Filtre redleri, olagan disi kosullar
- **ERROR:** Istisnalar, baglanti hatalari
- Ayarlar: `logging.file`, `logging.level`

### 14.9 Calisma Zamani Durum Dosyalari
- `performance.json` → Islem gecmisi ve sinyal agirliklari
- `signal_weights.json` → Adaptif sinyal agirliklari
- `signal_combos.json` → Sinyal kombinasyon istatistikleri
- `open_trades.json` → Aktif pozisyon detaylari
- `recovery_state.json` → Drawdown toparlanma durumu
- `ai_memory.json` → AI beyin hafizasi ve ogrenmis desenler
- `ai_controller_state.json` → Otonom kontrolcu durumu
- `ai_evolution_genome.json` → En iyi evrilmis parametreler

---

## BOLUM 15: CANLI DASHBOARD (TERMINAL PANELI)

### 15.1 Genel Gorunum
Rich kutuphanesi ile tam ekran terminal paneli:
- 10 saniyede bir yenilenir (ayarlanabilir: `dashboard.refresh_seconds`)
- SSH uzerinden uzaktan erisilebilir
- Renkli, tablo ve cubuk grafik destekli

### 15.2 Piyasa Genel Bakisi
- Sembol ve zaman dilimi
- Anlik fiyat (bid/ask)
- TP/SL seviyeleri
- RR orani
- ATR degeri
- Piyasa rejimi (Trend / Yatay / Notr)

### 15.3 Karar ve Analiz Bolumu
- Islem karari: ISLEM YAP / BEKLE / SEBEP
- Guven skoru (0-100)
- Toplam skor dokumu:
  - Sinyal skoru (0-25)
  - Trend gucu (0-20)
  - Mum kalitesi (0-10)
  - Spread skoru (0-10)
  - Hacim skoru (0-10)
  - TP bileseni (0-25)
- TP olasiligi ve suresi
- Islem guc endeksi (gorsel cubuk)

### 15.4 Aktif Sinyaller Paneli
- FVG, Stochastic, Bollinger, Hacim, Kirilim durumu
- Her sinyal icin aktif/pasif gostergesi
- Son guncelleme zamani
- Trend yonu

### 15.5 Pozisyon Takibi
- Pozisyon suresi (dakika)
- TP/SL kalan yuzde
- Ilerleme cubugu gorsellestirme
- Hacim trendi (yukselis/sabit/dusus)
- Kalan mum tahmini

### 15.6 Risk ve Koruma
- Risk isisi skoru (0-10)
- Spread (pip)
- Islem korumasi durumu
- Mikro firsat algisi
- Cooldown durumu

### 15.7 Gunluk Istatistikler
- Kacirulan islem sayisi
- Basarili TP sayisi
- Onerilen min_tp_score
- Kazanma orani

### 15.8 Filtreler ve Esikler
- Mevcut min_confidence_score
- Mevcut min_signal_score
- Mevcut min_tp_score
- max_tp_minutes
- Adaptif esik onerileri

---

## BOLUM 16: ISLEM CIFTLERI VE PIYASA DESTEGI

### 16.1 Birincil Enstruman
- **GOLD / XAUUSD** (Altin Vadeli Islemler)
  - Pip degeri: 0.01 (pip basina $0.01)
  - Min TP: 400 pip ($4.00)
  - Maks TP: 1500 pip ($15.00)
  - Tipik ATR: 5 dakikalik mumda $5-$15

### 16.2 Coklu Sembol Destegi
- Konfigurasyon: `symbols: ["GOLD", "SILVER", "EURUSD", ...]`
- Her sembol icin bagimsiz:
  - Zaman dilimi secimi (M1-H4)
  - Acik pozisyon takibi
  - Ayri performans metrikleri
  - Ayarlanabilir risk parametreleri

### 16.3 Desteklenen Zaman Dilimleri
| Zaman Dilimi | Aciklama | Kullanim |
|---|---|---|
| M1 | 1 dakika | Ultra-agresif scalping |
| M5 | 5 dakika | Agresif scalping |
| M15 | 15 dakika | Standart scalping |
| H1 | 1 saat | Swing trading |
| H4 | 4 saat | Uzun vadeli pozisyonlar |

### 16.4 Otomatik Zaman Dilimi Secimi
- Her 30 dakikada tum zaman dilimlerini degerlendirir
- Sinyal kalitesi ve TP olasligina gore en iyi TF secer
- Degisen piyasa kosullarina adapte olur
- Seans profili ile override edilebilir

---

## BOLUM 17: STRATEJI PROFILLERI

### 17.1 Londra Seansi
- Zaman: 07:00-12:00 UTC
- Ozellik: Daha volatil, buyuk hareketler beklenir
- Agresif TP hedefleri
- Tum sinyaller aktif (FVG, Stochastic, Bollinger, Volume, Breakout)

### 17.2 New York Seansi
- Zaman: 13:00-22:00 UTC
- Ozellik: Yuksek likidite, guclu trendler
- Guclu trend takibi stratejisi
- Tum sinyaller aktif

### 17.3 Profil Yonetimi
- Her seans icin bagimsiz ozellik toggle'lari
- Konfigurasyon: `strategy_profiles` bolumu
- Seans bazinda override edilen parametreler

---

## BOLUM 18: OGRENME VE ADAPTASYON

### 18.1 Adaptif Sinyal Agirliklama
- Son 100 islemden sinyal agirliklarini yeniden hesaplar
- Basarili sinyallerin agirligi artar
- Basarisiz sinyallerin agirligi azalir
- `signal_weights.json` dosyasinda saklanir
- Ayar: `learning.signal_weight_adjustment_rate` (varsayilan: 0.15)

### 18.2 Sinyal Ogrenme Motoru
- Her islem sonucunu kayit eder
- Dinamik agirlik guncelleme
- `performance.json` ile islem gecmisi
- Ayar: `learning.enabled`, `learning.update_interval_minutes`

### 18.3 Gunluk Ogrenme Motoru
- Basarili desenleri cikarir (>= %60 TP orani)
- Basarisiz desenleri belirler (<= %40 TP orani)
- Konfigurasyona dinamik ayarlamalar uygular

### 18.4 Otomatik Esik Optimizasyonu
- Kacirulan islemleri analiz eder
- `min_tp_score`, `min_signal_score` esiklerini otomatik ayarlar
- Konfigurasyonu yedek alarak gunceller

### 18.5 Sinyal Kombinasyon Analizi (Signal Fusion)
- Aktif sinyal kombinasyonlarinin tarihi basari oranini hesaplar
- Basarili kombinasyonlara 0-30 puan bonus
- Ogrenmis kombinasyonlar `signal_combos.json`'da saklanir

---

## BOLUM 19: METATRADER 5 ENTEGRASYONU

### 19.1 Baglanti
- `initialize(account)` → Hesaba giris (login, sifre, sunucu)
- `shutdown()` → Temiz baglanti sonlandirma
- Otomatik yeniden baglanti mekanizmasi

### 19.2 Veri Cekilmesi
- `get_rates(symbol, timeframe, count)` → OHLCV bar verileri
- `get_tick(symbol)` → Gercek zamanli bid/ask fiyat
- `ensure_symbol(symbol)` → Sembolu islem icin kaydet

### 19.3 Pozisyon Yonetimi
- `get_open_positions_count(symbol)` → Acik pozisyon sayisi
- `get_positions_for_symbol(symbol)` → Detayli pozisyon bilgisi
- `get_closed_deals_since(timestamp)` → Tarihi islemler

### 19.4 Emir Islemleri
- `send_order(request)` → Piyasa/bekleyen emir gonderimi
- `modify_position_sl(ticket, new_sl)` → Stop-loss guncelleme
- `close_position(ticket)` → Pozisyon kapatma
- Desteklenen emir tipleri: BUY, SELL, BUYLIMIT, SELLLIMIT
- Otomatik hacim kenetleme (broker min/maks/adim kisitlamalari)

### 19.5 Hesap Bilgileri
- XMGlobal gercek hesaplar
- Gercek zamanli hesap equity takibi
- Bakiye ve marjin bilgileri

---

## BOLUM 20: BAGIMLILIKLAR

### 20.1 Ana Bagimliliklar
| Paket | Surum | Amac |
|-------|-------|------|
| MetaTrader5 | 5.0.4874 | MT5 API, emir islemleri, piyasa verisi |
| numpy | 1.26.4 | Sayisal hesaplamalar, gosterge matemtigi |
| pandas | 2.2.2 | Veri manipulasyonu, OHLC yonetimi |
| PyYAML | 6.0.2 | YAML konfigurasyon dosyasi okuma |
| rich | 13.7.1 | Terminal dashboard UI, renkli cikti |
| certifi | >=2024.2.2 | SSL sertifika dogrulama |

### 20.2 Standart Kutuphane Kullanimi
- `datetime` → Zaman yonetimi, UTC damga, seans tespiti
- `json` → Konfigurasyon ve durum saklama
- `csv` → Islem loglama ve raporlama
- `logging` → Yapisal loglama
- `threading` → Arka plan Telegram dinleyici, paralel gorevler
- `pathlib` → Dosya yolu yonetimi
- `dataclasses` → Konfigurasyon ve veri yapisi tanimlari
- `ssl/urllib` → Telegram API icin HTTPS (kurumsal proxy destegi)
- `smtplib` → E-posta bildirimleri
- `re` → Mesaj ayristirma icin regex

---

## BOLUM 21: KONFIGURASYON REFERANSI (TUM AYARLAR)

### 21.1 Hesap (`account`)
```yaml
account:
  login: 12345678          # MT5 hesap numarasi
  password: "CHANGE_ME"     # MT5 sifre
  server: "XMGlobal-Real"   # MT5 sunucu
```

### 21.2 Sembol ve Zaman Dilimi
```yaml
symbol: "GOLD"              # Birincil sembol
symbols: ["GOLD"]           # Izlenen semboller
timeframe: "M1"             # Varsayilan zaman dilimi
```

### 21.3 Calistirma (`execution`)
```yaml
execution:
  interval_seconds: 10           # Ana dongu araligi (saniye)
  enable_auto_trade: true        # Otomatik islem acma
  enable_end_of_day_routines: true # Gun sonu rutinleri
  max_cpu_load_ratio: 1.0        # Maks CPU kullanim orani
  max_consecutive_sl: 3          # Ust uste SL siniri
  notify_errors: false           # Hata bildirimi
```

### 21.4 Risk (`risk`)
```yaml
risk:
  max_positions: 1          # Maks acik pozisyon
  lot_size: 0.01            # Temel lot buyuklugu
  use_atr: true             # ATR bazli TP/SL
  atr_multiplier: 1.0       # ATR carpani
  time_limit_minutes: 30    # Islem zaman siniri
  cooldown_minutes: 3       # Islemler arasi bekleme
  atr_high_threshold: 5.0   # Yuksek ATR esigi
  atr_lot_reduction: 0.3    # Yuksek ATR lot azaltma orani
  spread_max: 5.0           # Maks spread (pip)
  rr_ratio: 2.0             # Min risk/odul orani
  min_tp_pips: 400          # Min TP (pip)
  max_tp_pips: 1500         # Maks TP (pip)
  enable_stop_loss: false   # SL kullan (false=trailing ile)
```

### 21.5 Ozellikler (`features`)
```yaml
features:
  use_fvg: true             # Fair Value Gap
  use_stochastic: true      # Stochastic osilatoru
  use_bollinger: true       # Bollinger bantlari
  use_volume: true          # Hacim analizi
  micro_scalping: true      # Mikro firsat tespiti
  use_breakout: true        # Kirilim tespiti
```

### 21.6 Filtreler (`filters`)
```yaml
filters:
  min_confidence_score: 40       # Min guven skoru
  min_signal_score: 30           # Min sinyal skoru
  min_tp_score: 8.0              # Min TP skoru
  max_tp_minutes: 20             # Maks TP suresi (dk)
  min_tp_success_likelihood: 0.45 # Min TP basari olasiligi
```

### 21.7 Ogrenme (`learning`)
```yaml
learning:
  enabled: true                      # Ogrenme aktif
  update_interval_minutes: 30        # Guncelleme araligi
  signal_weight_adjustment_rate: 0.15 # Agirlik ayarlama hizi
```

### 21.8 AI Brain (`ai_brain`)
```yaml
ai_brain:
  enabled: true                   # AI Brain aktif
  override_strategy: true         # AI strateji kontrolu
  override_risk: true             # AI risk kontrolu
  override_features: true         # AI ozellik kontrolu
  override_filters: true          # AI filtre kontrolu
  min_trades_for_optimization: 5  # Min optimizasyon islemi
  optimization_interval_trades: 10 # Optimizasyon araligi
  min_ai_confidence: 45           # AI min guven
  min_trade_quality: 35           # Min piyasa kalitesi
  max_lot_multiplier: 2.0         # Maks lot carpani
  min_lot_multiplier: 0.3         # Min lot carpani
  max_rr_ratio: 5.0               # Maks RR orani
  min_rr_ratio: 1.5               # Min RR orani
  learning_rate: 0.15             # Ogrenme hizi
```

### 21.9 AI Otonom (`ai_autonomous`)
```yaml
ai_autonomous:
  enabled: true                   # Otonom mod aktif
  self_healing_interval: 900      # Iyilestirme araligi (sn)
  auto_fix_signals: true          # Sinyal otomatik duzeltme
  auto_fix_config: true           # Config otomatik duzeltme
  evolution_interval_trades: 30   # Evrim araligi (islem)
  evolution_population_size: 12   # Populasyon boyutu
  min_fitness_to_apply: 30        # Min uygulama fitness'i
  daily_target_pips: 50           # Gunluk hedef (pip)
  daily_loss_limit_pips: -100     # Gunluk kayip limiti
  weekly_target_pips: 300         # Haftalik hedef (pip)
  max_compound_level: 10          # Maks bilesik buyume
  circuit_breaker_enabled: true   # Devre kesici aktif
  circuit_breaker_cooldown: 30    # Durdurma suresi (dk)
```

### 21.10 Nanoscalper (`nanoscalper`)
```yaml
nanoscalper:
  enabled: false              # Nanoscalper aktif
  mode: "M5"                  # Aktif mod
  m1_enabled: true            # M1 izni
  m5_enabled: true            # M5 izni
  m15_enabled: true           # M15 izni
  lot_size: 0.05              # Varsayilan lot
  min_lot_size: 0.05          # Min lot
  max_lot_size: 1.0           # Maks lot
  m1_tp_atr_mult: 0.6        # M1 TP carpani
  m1_sl_atr_mult: 0.3        # M1 SL carpani
  m1_max_duration: 5          # M1 maks sure (dk)
  m5_tp_atr_mult: 1.0        # M5 TP carpani
  m5_sl_atr_mult: 0.4        # M5 SL carpani
  m5_max_duration: 15         # M5 maks sure (dk)
  m15_tp_atr_mult: 1.3       # M15 TP carpani
  m15_sl_atr_mult: 0.5       # M15 SL carpani
  m15_max_duration: 30        # M15 maks sure (dk)
  min_confidence: 15          # Min guven
  min_rr_ratio: 1.2           # Min RR orani
  cooldown_seconds: 30        # Bekleme (sn)
  max_trades_per_hour: 10     # Saatlik maks islem
```

### 21.11 Backtest (`backtest`)
```yaml
backtest:
  enabled: false                    # Backtest modu
  start_date: "2025-01-01"         # Baslangic
  end_date: "2025-01-31"           # Bitis
  timeframes: ["M5", "M15", "H1"]  # Zaman dilimleri
  initial_balance: 10000.0          # Baslangic bakiye
  report_dir: "logs/backtest_reports" # Rapor klasoru
  send_signals_to_telegram: true    # Telegram sinyal
  send_report_to_telegram: true     # Telegram rapor
```

### 21.12 Telegram (`telegram`)
```yaml
telegram:
  enabled: true              # Telegram aktif
  token: "BOT_TOKEN"         # Bot token'i
  chat_id: "CHAT_ID"         # Sohbet ID'si
```

### 21.13 E-posta (`email`)
```yaml
email:
  enabled: false             # E-posta aktif
  smtp_host: "smtp.example.com"
  smtp_port: 587
  username: "user@example.com"
  password: "CHANGE_ME"
  from_address: "bot@example.com"
  to_address: "you@example.com"
  use_tls: true
```

### 21.14 Dashboard (`dashboard`)
```yaml
dashboard:
  refresh_seconds: 10        # Yenileme araligi (sn)
```

### 21.15 Strateji Profilleri (`strategy_profiles`)
```yaml
strategy_profiles:
  london:
    start: "07:00"           # Baslangic saati (UTC)
    end: "12:00"             # Bitis saati
    use_fvg: true
    use_stochastic: true
    use_bollinger: true
    use_volume: true
    use_breakout: true
  ny:
    start: "13:00"
    end: "22:00"
    use_fvg: true
    use_stochastic: true
    use_bollinger: true
    use_volume: true
    use_breakout: true
```

---

## BOLUM 22: ISLEM AKISI OZETI

```
Veri Toplama (MT5 API)
    |
Teknik Gostergeler (FVG, Stochastic, Bollinger, RSI, MACD,
                     ADX, VWAP, Ichimoku, OBV, Williams %R, EMA, ATR)
    |
Piyasa Rejimi Tespiti (Trend / Yatay / Notr)
    |
AI Piyasa Analizi (coklu zaman dilimi, volatilite, likidite, faz)
    |
AI Tuzak Dedektoru (stop avlama, sahte kirilim, likidite taramasi)
    |
Strateji Degerlendirmesi + AI Brain Karar
    |
Guven Skorlamasi (0-100)
    |
TP Dogrulama Katmanlari:
  +-- TP Skor (ulasilabilirlik)
  +-- TP Guven Skoru
  +-- TP Kilit Sistemi
  +-- TP Ulasilabilirlik
  +-- TP Sure Tahmini
  +-- TP Olasilik Motoru
    |
Filtreler:
  +-- Mum yapisi
  +-- Trend uyumu
  +-- Spread kontrolu
  +-- Zaman kalitesi
  +-- MTF dogrulamasi
  +-- Backtest dogrulamasi
  +-- Sinyal gecmisi
  +-- Sinyal kombinasyonu
  +-- Desen benzerlik
    |
Korumalar:
  +-- Trade Guard (spread, SL, RR)
  +-- Risk Heat Score (0-10)
  +-- Cooldown
  +-- SL serisi korumasi
  +-- CPU yuku korumasi
  +-- Devre kesici (circuit breaker)
    |
AI Konfluans Motoru (A+ → F notu)
    |
AI Akilli Giris (giris kalitesi degerlendirmesi)
    |
AI Risk Yoneticisi (dinamik lot, TP/SL carpanlari)
    |
Islem Karari (Toplam Skor >= 85 + AI Onayi)
    |
Dinamik Lot ve TP/SL Hesaplama
    |
MT5 Emir Gonderimi
    |
AI Pozisyon Yoneticisi (trailing, scale, hold, close)
    |
Bildirim (Telegram + E-posta)
    |
Loglama (CSV, JSON, log dosyalari)
    |
Ogrenme ve Adaptasyon:
  +-- Sinyal agirlik guncelleme
  +-- AI hafiza kaydi
  +-- Desen ogrenmesi
  +-- Strateji evrimi (her 30 islemde)
  +-- Kendini iyilestirme (her 15 dk)
  +-- Servet yonetimi hedef takibi
```

---

## BOLUM 23: OZELLIK MATRISI OZETI

| Ozellik | Durum | Detay |
|---------|-------|-------|
| MT5 Entegrasyonu | Aktif | Tam hesap erisimi, emir, pozisyon |
| Teknik Gostergeler | 12+ | FVG, Stochastic, Bollinger, RSI, MACD, ADX, VWAP, Ichimoku, OBV, Williams %R, EMA, ATR |
| Coklu Zaman Dilimi | Aktif | M1, M5, M15, H1, H4 otomatik secim |
| Sinyal Birlestirme | Aktif | Kombinasyon agirliklama, dinamik ayarlama |
| Risk Yonetimi | Kapsamli | Dinamik lot, trailing stop, devre kesici |
| TP/SL Yonetimi | Kapsamli | ATR-bazli, seans-bilinçli, AI-optimize |
| Pozisyon Olcekleme | Aktif | %50 ilerlemede ekleme |
| Toparlanma Modu | Aktif | Drawdown koruma, azaltilmis lot |
| Telegram Bildirimleri | 25+ komut | Gercek zamanli uyarilar, uzaktan kontrol |
| E-posta Bildirimleri | Aktif | SMTP + TLS |
| Backtest | Aktif | Tam strateji simulasyonu, tarih araligi |
| Ogrenme Sistemi | Aktif | Sinyal agirliklari, desen hafizasi, evrim |
| AI Brain | Aktif | Merkezi karar verici, tum parametreler |
| AI Otonom | Aktif | Kendini iyilestirme, evrim, servet yonetimi |
| Terminal Dashboard | Aktif | Rich UI, 10sn yenileme |
| Loglama/Raporlama | Kapsamli | CSV islemler, gunluk raporlar, isitma haritalari |
| Nanoscalper | Opsiyonel | M1/M5/M15 ultra-hizli scalping |
| Desen Tanima | Aktif | Destek/direnç, emir bloklari, yapilar |
| Tuzak Tespiti | Aktif | Stop avlari, sahte kirilimlar |
| Emir Akisi Analizi | Aktif | Hacim profili, delta, dengesizlikler |
| Strateji Profilleri | Aktif | Londra, NY seanslari ile override |
| Konfluans Puanlama | Aktif | Cok faktorlu 0-100 + A+-F notu |
| TP Olasilik Motoru | Aktif | Tarihi desen bazli TP vurus orani |
| Momentum Tespiti | Aktif | Spike algilama, ivme analizi |
| Piyasa Rejimi | Aktif | Trend/Yatay/Notr siniflandirma |
| Spread Filtreleme | Aktif | Dinamik lot azaltma, islem atlama |
| Cooldown Korumasi | Aktif | Islemler arasi minimum bekleme |
| SL Serisi Korumasi | Aktif | N-SL siniri ile toparlanma |
| CPU Izleme | Aktif | Sistem asiri yukunu onleme |
| Esik Optimizasyonu | Aktif | Otomatik esik ayarlama onerileri |
| Kacirulan Islem Analizi | Aktif | Reddedilen islemlerin geriye donuk kontrolu |
| Saglik Izleme | Aktif | Sistem teshisi, baglanti kontrolleri |

---

*Bu dokuman, AI Trader Bot'un tum ozelliklerini, ayarlarini ve niteliklerini en ince ayrintisina kadar kapsamaktadir.*
*Toplam: 83 Python modulu, ~25.000 satir kod, 15+ AI alt sistemi*
*Son guncelleme: 2026-02-17*

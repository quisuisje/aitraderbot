# AI Trader Bot - Tum Ozellikler

## Genel Bakis

AI Trader Bot, MetaTrader 5 uzerinde calisan, yapay zeka destekli otomatik trading botu.
Coklu sinyal analizi, risk yonetimi, ogrenme motoru ve gercek zamanli dashboard ile donatilmis
uretim seviyesinde bir algoritmik islem sistemidir.

---

## 1. TEKNIK GOSTERGELER VE SINYAL TESPITI

### 1.1 Fair Value Gap (FVG)
- 3 mumlu geri bakis ile fiyat bosluklarini tespit eder
- Piyasadaki likidite dengesizliklerini yakalar

### 1.2 Stochastic Osilatoru
- K% ve D% cizgileri (14/3 periyot)
- Asiri alim/satim bolgelerini belirler

### 1.3 Bollinger Bantlari
- 20 periyotluk SMA +/- 2 standart sapma
- Fiyatin bant disina cikmasini veya geri donusunu izler

### 1.4 Hacim Analizi
- Tick hacmi bazli trend tespiti
- 20 mumlu ortalamaya gore hacim gucu hesaplar
- Yukselis, dusus, sabit hacim trendi

### 1.5 Kirilim (Breakout) Tespiti
- 50 mumlu yuksek/dusuk seviyelerden kirilim
- Hacim onayi ile sahte kirilim filtresi
- Kirilim yonu ve guc seviyesi belirleme

### 1.6 ATR (Average True Range)
- 14 periyotluk volatilite olcumu
- TP/SL mesafesi hesaplamalarinda kullanilir
- Dinamik lot buyuklugu ayarinda referans

### 1.7 EMA (Ustel Hareketli Ortalama)
- EMA 20 ve EMA 50 hesaplanir
- Trend yonu ve guc tespitinde kullanilir
- Fiyat-EMA mesafesi analizi

---

## 2. PIYASA REJIMI TESPITI

### 2.1 Trend Rejimi
- EMA 20/50 kesisimi + ATR ortalamanin uzerinde = Trend piyasasi
- Trend gucune gore strateji parametreleri ayarlanir

### 2.2 Yatay (Range) Rejim
- EMA yakinsamasi + ATR sabit = Yatay piyasa
- Daha muhafazakar islem parametreleri uygulanir

### 2.3 Notr Rejim
- Belirsiz piyasa kosullari
- Islem skorlari daha dusuk hesaplanir

---

## 3. GUVEN VE SKOR SISTEMI

### 3.1 Guven Skoru (Confidence Score)
0-100 arasi puanlama:
- Aktif sinyal sayisi (her biri +20 puan)
- ATR karaliligi (+15 puan)
- Dusuk spread (<1.5 pip = +10 puan)
- Trend hizalamasi (+20 puan)
- Yuksek likidite saati (Londra 7-16h / NY 13-22h = +10 puan)

### 3.2 Toplam Skor (Total Score)
0-100 arasi kapsamli puanlama:
- Sinyal skoru: 0-25 (aktif sinyal sayisina gore)
- Zaman kalitesi: 0-10
- Trend gucu: 0-20
- Mum yapisi: 0-10
- Spread skoru: 0-10
- Hacim skoru: 0-10
- TP bileseni: 0-25

### 3.3 Trend Gucu
0-100 arasi puanlama:
- EMA mesafesi (0-35 puan)
- Son 10 mumda yon tutarliligi (0-35 puan)
- RSI seviyesi (0-30 puan)

### 3.4 Islem Guc Endeksi (Trade Power Index)
0-10 arasi gorsel cubuk:
- Sinyal gucu, ATR, hacim ve trend faktörlerinden hesaplanir

---

## 4. TP (TAKE PROFIT) YONETIM SISTEMI

### 4.1 TP Skor (TP Feasibility Score)
0-100 arasi TP ulasilabilirlik puani:
- ATR-mesafe uyumu (+25)
- Aktif sinyaller (her biri +10)
- Yuksek performansli sinyal kombinasyonlari (+15)
- Trend hizalamasi (+15)
- Optimal islem saati 10-17 UTC (+10)
- Hacim momentumu (+10)
- Dusuk spread (+5)

### 4.2 TP Guven Skoru (TP Confidence Score)
- Aktif sinyal sayisi, ATR karaliligi, EMA hizalamasi
- Spread, mum rengi, optimal saat (12-17h UTC) faktorleri
- Esik degerinin altindaysa islem atlanir

### 4.3 TP Kilit Sistemi (TP Lock)
Detayli TP kalite degerlendirmesi:
- Sinyal sayisi (2+ sinyal = +15/25 puan)
- Sinyal kombinasyon basari orani (>=%85 = +20)
- EMA hizalamasi (+10)
- ATR beklenen TP araliginda (+10)
- Optimal UTC saat 10-17 (+10)
- Mum deseni (Marubozu/Engulfing = +10)
- Dusuk spread (<1.5 pip = +5)

### 4.4 TP Ulasilabilirlik Kontrolu
- Ortalama ATR >= TP mesafesi x 0.75 ise TP ulasilabilir
- Degilse islem atlanir

### 4.5 TP Sure Tahmini
- Formul: (TP mesafesi / ortalama ATR) x 5 dakika
- max_tp_minutes esiginin uzerindeyse islem atlanir

### 4.6 TP Olasilik Motoru
- Son 1000 mumda benzer piyasa kosullarini arar
- RSI +-5, MACD egimi, trend, ATR +-20%, desen eslestirmesi
- Tarihi benzerlik bazli basari olasiligi hesaplar

### 4.7 TP Sure Simulasyonu
- Son 12 mumda TP vuruslarini simule eder
- Ortalama TP suresi tahmini cikarir

### 4.8 Dinamik TP/SL Guncelleme
- %70-90 kar durumunda SL'yi girise cekerr (breakeven)
- Trailing TP ile kar korumasi

---

## 5. RISK YONETIMI

### 5.1 Dinamik Lot Hesaplama
- ATR degerine gore lot buyuklugu ayarlama
- Spread yuksekse lot kucultme
- ATR esik degerini asarsa lot azaltma

### 5.2 Risk Isisi Skoru (Risk Heat Score)
0-10 arasi piyasa risk degerlendirmesi:
- Volatilite puanlamasi (ATR orani)
- Spread puanlamasi (0-2 pip optimal)
- Likidite puanlamasi (hacim orani)
- Haber etkisi
- Gun ici saat puanlamasi
- Modlar: "safe" (guvenli), "normal", "block" (engel)

### 5.3 Trailing Stop
- Fiyat TP mesafesinin %70'ine ulasinca SL breakeven'a cekilir
- %90 seviyesinde ikinci ayarlama yapilir

### 5.4 Islem Korumasi (Trade Guard)
On-islem dogrulamasi:
- Spread kontrolu (maks 2.0 pip)
- SL mesafesi kontrolu (min ATR'nin %30'u)
- TP/SL gecerliligi
- Risk/Odul orani kontrolu (min 1.5)

### 5.5 Dinamik Risk Ayarlama
- Volatilite seviyesine gore TP/SL mesafesi ayarlama
- Yuksek volatilite: Daha genis TP/SL
- Dusuk volatilite: Daha dar TP/SL

### 5.6 Cooldown Korumasi
- Islemler arasi minimum 10 dakika bekleme
- Config ile ayarlanabilir (cooldown_minutes)

### 5.7 SL Serisi Korumasi
- Ust uste 3 SL sonrasi islem durdurulur (ayarlanabilir)
- Ardisik kayip sayaci tutulur

### 5.8 CPU Yuku Korumasi
- Sistem CPU yuku esik degerini asarsa islem yapilmaz
- Sistem kararliligini korur

### 5.9 Pozisyon Limiti
- Ayni anda acik pozisyon sayisi sinirlandirilir (max_positions)

---

## 6. FILTRELER

### 6.1 Mum Yapisi Filtresi
Son 2 mumu inceler:
- Impulsif mum (govde >= mumun %60'i)
- Yutan desen (Engulfing)
- Pin bar deseni

### 6.2 Trend Filtresi
Islem yonu dogrulamasi:
- EMA egim yonu (yukari/asagi)
- RSI seviyesi (alis icin >50, satis icin <50)

### 6.3 Spread Filtresi
- Spread pip cinsinden hesaplama (JPY/GOLD icin ozel hesaplama)
- Maksimum spread esigi (varsayilan 2.0 pip)
- Spread loglamasi

### 6.4 Mikro Firsat Filtresi
3 tetikleyici:
- Spread daralmasi (son 3 mumda %15 sikisma)
- ATR ani yukselmesi (>20 mumlu ortalamanin %130'u)
- Bollinger banti temasi (fiyat banti kirar)

### 6.5 Momentum Spike Tespiti
- Fiyat hareketi >= %0.15
- Hacim ani artisi (>= 20 mumlu ortalamanin 1.5 kati)
- Buyuk mum govdesi (>= aralik %60)

### 6.6 Mum Desen Eslestirme
- Pin bar tespiti (fitil/govde orani >= 0.55)
- Yutan desen (onceki mumu tamamen kapsar)
- Marubozu (govde >= %80, fitil <= %10)

### 6.7 Desen Benzerlik Kontrolu
- Tarihi benzerleri arar (RSI +-5, MACD egimi +-10%)
- Benzer desenlerin >= %80 TP basarisi gerekir

### 6.8 Coklu Zaman Dilimi Dogrulamasi (MTF)
- M5, M15, H1 zaman dilimlerinde tutarlilik kontrolu
- EMA50 > EMA200 yukari trend icin
- Sinyal birlesik trend ile uyusmali

---

## 7. ZAMAN BAZLI ANALIZ

### 7.1 Saat Bazli Agirlik Ayarlama
- Tarihi saatlik performansa gore skor carpani
- TP orani >= %85 = x1.15 carpan
- TP orani <= %65 = x0.9 carpan

### 7.2 Zaman Kalitesi Filtresi
- Mevcut saat icin >= %75 basari orani gerekli
- Minimum 5 ornek gerektirir

### 7.3 TP Zaman Analizi
- Saatlik TP basari istatistikleri
- Optimal saat tespiti (>= %75 basari)

### 7.4 Strateji Profilleri (Zaman Bazli)
- Gun icinde farkli saatler icin farkli strateji profilleri
- Profil bazli ozellik togglelari

---

## 8. OGRENME VE ADAPTASYON

### 8.1 Adaptif Sinyal Agirliklama
- Son 100 islemden sinyal agirliklarini yeniden hesaplar
- Basarili sinyallerin agirligi artar
- Basarisiz sinyallerin agirligi azalir
- signal_weights.json dosyasinda saklanir

### 8.2 Sinyal Ogrenme Motoru
- Her islem sonucunu kayit eder
- Dinamik agirlik guncelleme
- performance.json ile islem gecmisi

### 8.3 Gunluk Ogrenme Motoru
- Basarili desenleri cikarir (>= %60 TP orani)
- Basarisiz desenleri belirler (<= %40 TP orani)
- Konfigurasyona dinamik ayarlamalar uygular

### 8.4 Otomatik Esik Optimizasyonu
- Kacirulan islemleri analiz eder
- min_tp_score, min_signal_score esiklerini otomatik ayarlar
- Konfigurasyonu yedek alarak gunceller

### 8.5 Sinyal Isitma Haritasi (Heatmap)
- Saatlik sinyal basari istatistikleri
- Sinyal bazinda TP/SL kaydi
- Gunluk harita sonlandirma

### 8.6 Sinyal Backtest Dogrulamasi
- Sinyal turlerinin son 20 olayda >= %75 basari orani kontrolu
- Basarisiz sinyaller filtrelenir

### 8.7 Sinyal Gecmis Kontrolu
- Son 30 gundeki sinyal basari oranini kontrol eder
- >= %75 TP orani gerektirir

### 8.8 Sinyal Kombinasyon Analizi (Signal Fusion)
- Aktif sinyal kombinasyonlarinin tarihi basari oranini hesaplar
- Basarili kombinasyonlara 0-30 puan bonus

---

## 9. ISLEM YONETIMI

### 9.1 Otomatik Islem Acma
- Tum filtrelerden gecen en yuksek skorlu aday secilir
- MetaTrader 5 uzerinden emir gonderilir
- Islem detaylari JSON olarak saklanir

### 9.2 Pozisyon Olcekleme (Scaling)
- Fiyat TP'nin %50'sine ulasinca ek pozisyon acar
- Tek seferlik olcekleme (mark_scaled)

### 9.3 Toparlanma Modu (Recovery)
- 5 islemde 3 SL sonrasi aktif olur
- Skor esigi yukseltilir (daha secici)
- Lot buyuklugu %60'a dusurulur
- 3 TP ile toparlanma modundan cikar

### 9.4 Dinamik TP/SL Hesaplama
- Trend gucune gore TP/SL mesafesi:
  - Guclu trend (>%80): 2x ATR TP
  - Zayif trend (<%40): 1x ATR TP
- Min/maks TP kisitlamalari

### 9.5 Coklu Sembol Destegi
- Ayni anda birden fazla sembol izleme
- Her sembol icin bagimsiz zaman dilimi secimi
- En iyi aday secimi ve siralama

### 9.6 En Iyi Zaman Dilimi Secimi
- Her 30 dakikada M1, M5, M15, H1, H4 arasinda degerlendirme
- En yuksek skorlu zaman dilimi otomatik secilir

---

## 10. BILDIRIMLER

### 10.1 Telegram Bildirimleri
- Islem acma/kapama bildirimleri
- Atlanan islem aciklamalari
- Gunluk rapor gonderimi
- Hata bildirimleri
- Uzun mesajlar otomatik bolunerek gonderilir

### 10.2 E-posta Bildirimleri
- SMTP ile SSL/TLS destekli e-posta gonderimi
- Islem ve rapor bilgilendirmeleri

---

## 11. RAPORLAMA VE LOGLAMA

### 11.1 Islem Logu
CSV formatinda detayli islem kaydi:
- Zaman damgasi, sembol, islem tipi, fiyat
- TP/SL sonucu, sure, sinyaller, skorlar
- ATR, TP mesafesi, pip degisimi

### 11.2 Gunluk Strateji Raporu
Kapsamli gunluk analiz:
- Islem ozeti (toplam, TP%, SL%)
- Kacirulan islem analizi
- Sinyal performans siralamasi
- Esik oneriler

### 11.3 Kacirulan Islem Analizi
- Atlanan islemlerin gercekte TP'ye ulasip ulasmadigini kontrol eder
- En kisitlayici filtreyi belirler
- Esik ayarlama onerileri sunar

### 11.4 TP Gecmis Logu
- Her islem icin TP sure, skor ve sonuc kaydi
- Saatlik analiz icin veri toplama

### 11.5 Spread Logu
- Sembol bazinda spread gecmisi
- Spread trend analizi icin veri

### 11.6 Backtest Modu
- Tarihi veri uzerinde strateji simulasyonu
- TP/SL sonuclari ve sure kaydi
- Gercek islem yapmadan test

---

## 12. DASHBOARD (CANLI PANEL)

### 12.1 Gercek Zamanli Goruntuleme
Rich kutuphanesi ile tam ekran terminal paneli:
- Sembol, zaman dilimi, fiyat
- TP/SL/RR oranlari
- Karar (Islem Yap / Bekle) ve sebep

### 12.2 Skor Gosterimleri
- Toplam sinyal skoru
- Adaptif sinyal skoru
- En guclu sinyal
- Guven skoru
- TP skoru, TP guven skoru, TP kilit skoru
- Dinamik skor
- Islem guc endeksi (gorsel cubuk)

### 12.3 Piyasa Bilgileri
- ATR degeri
- Piyasa rejimi (Trend/Yatay/Notr)
- Risk skoru
- Spread (pip)

### 12.4 Zaman Analizi
- TP zaman basarisi (saat + basari orani)
- Tahmini TP suresi

### 12.5 Gunluk Istatistikler
- Kacirulan islem sayisi
- Basarili TP sayisi
- Onerilen min_tp_score

### 12.6 Koruma ve Durum
- Islem korumasi durumu
- Bot durumu (Bekliyor / Pozisyonda / Islem Yapiliyor)
- Mikro firsat algisi

### 12.7 Pozisyon Detaylari
- Pozisyon suresi (dakika)
- TP/SL kalan yuzde
- TP/SL ilerleme cubugu
- Hacim trendi
- Kalan mum sayisi

### 12.8 Aktif Sinyaller
- FVG, Stochastic, Bollinger, Hacim, Kirilim
- Trend yonu
- Son guncelleme zamani

---

## 13. KONFIGURASYON

### 13.1 Hesap Ayarlari
- MT5 giris bilgileri (login, sifre, sunucu)

### 13.2 Risk Parametreleri
- max_positions: Maks acik pozisyon sayisi
- lot_size: Temel lot buyuklugu
- use_atr: ATR bazli TP/SL
- atr_multiplier: ATR carpani (varsayilan 1.2)
- time_limit_minutes: Islem zaman siniri (varsayilan 10 dk)
- cooldown_minutes: Islemler arasi bekleme (varsayilan 3 dk)
- rr_ratio: Risk/Odul orani (varsayilan 2.0)
- min_tp_pips / max_tp_pips: TP pip sinirlari
- spread_max: Maksimum spread

### 13.3 Ozellik Togglelari
- use_fvg, use_stochastic, use_bollinger, use_volume
- use_breakout, micro_scalping

### 13.4 Filtre Esikleri
- min_confidence_score: Minimum guven skoru
- min_signal_score: Minimum sinyal skoru
- min_tp_score: Minimum TP skoru
- max_tp_minutes: Maksimum TP suresi
- min_tp_success_likelihood: Minimum TP basari olasiligi

### 13.5 Ogrenme Ayarlari
- enabled: Ogrenme acik/kapali
- update_interval_minutes: Guncelleme araligi
- signal_weight_adjustment_rate: Agirlik ayarlama hizi

### 13.6 Calistirma Ayarlari
- interval_seconds: Ana dongu araligi (varsayilan 30 sn)
- enable_auto_trade: Otomatik islem
- enable_end_of_day_routines: Gun sonu islemleri
- max_cpu_load_ratio: CPU yuk siniri
- max_consecutive_sl: Ust uste SL siniri
- notify_errors: Hata bildirimi

### 13.7 Strateji Profilleri
- Zaman bazli farkli strateji konfigurasyonlari
- Profil bazinda ozellik override'lari

---

## 14. ISLEM AKISI OZETI

```
Veri Toplama (MT5)
    |
Teknik Gostergeler (FVG, Stochastic, Bollinger, Hacim, Kirilim)
    |
Piyasa Rejimi Tespiti (Trend / Yatay / Notr)
    |
Strateji Degerlendirmesi
    |
Guven Skorlamasi (0-100)
    |
TP Dogrulama Katmanlari:
  ├── TP Skor (ulasilabilirlik)
  ├── TP Guven Skoru
  ├── TP Kilit Sistemi
  ├── TP Ulasilabilirlik
  ├── TP Sure Tahmini
  └── TP Olasilik Motoru
    |
Filtreler:
  ├── Mum yapisi
  ├── Trend uyumu
  ├── Spread kontrolu
  ├── Zaman kalitesi
  ├── Backtest dogrulamasi
  ├── Sinyal gecmisi
  └── Sinyal kombinasyonu
    |
Korumalar:
  ├── Trade Guard (spread, SL, RR)
  ├── Risk Heat Score
  ├── Cooldown
  ├── SL serisi korumasi
  └── CPU yuku korumasi
    |
Islem Karari (Toplam Skor >= 85)
    |
Dinamik Lot ve TP/SL Hesaplama
    |
MT5 Emir Gonderimi
    |
Bildirim (Telegram + E-posta)
    |
Loglama ve Ogrenme
```

---

*Bu dokuman, AI Trader Bot'un tum ozelliklerini kapsamaktadir.*
*Son guncelleme: 2026-01-30*

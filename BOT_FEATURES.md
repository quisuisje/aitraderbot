# AI Trader Bot - Ozellik Ozeti

## Genel
- MetaTrader 5 (MT5) uzerinden GOLD semboluyle altin ticareti yapan otonom bot
- XMGlobal hesaplariyla uyumlu
- Windows VDS uzerinde calisir
- YAML tabanli konfigürasyon sistemi

## Sinyal Turleri
- **FVG (Fair Value Gap):** Fiyat boslugu tespiti
- **Stochastic:** Momentum gostergesi
- **Bollinger Bands:** Volatilite bazli sinyal
- **Volume:** Hacim dogrulama
- **Breakout:** Fiyat kirilis tespiti

## Zaman Dilimi Yonetimi
- M1, M5, M15, H1, H4 zaman dilimleri desteklenir
- Otomatik en iyi zaman dilimi secimi (30 dk arayla guncellenir)
- Coklu zaman dilimi sinyal dogrulama (MTF Validator)

## Strateji Profilleri
- Londra seansina ozel profil (08:00-12:00)
- New York seansina ozel profil (14:00-18:00)
- Her profil icin ayri gosterge ayarlari

## TP (Take Profit) Analiz Sistemi
- **TP Scorer:** TP uygulanabilirlik puanlamasi
- **TP Guard:** TP guven skoru hesaplama ve giris kapisi
- **TP Lock:** Ek TP guven kapisi
- **TP Reachability:** TP hedefine ulasilabilirlik kontrolu
- **TP Time Predictor:** TP'ye ulasma suresi tahmini
- **TP Time Simulator:** TP basari zamanlama simulasyonu
- **TP Probability Engine:** TP olasilik hesaplama
- **TP Log:** TP gecmis kaydi

## Risk Yonetimi
- ATR bazli dinamik lot hesaplama
- Maksimum acik pozisyon siniri
- Spread filtresi (maks spread kontrolu)
- Risk isisi puanlama (lot azaltma)
- Cooldown suresi (islemler arasi bekleme)
- Ardisik SL korumasn (3 SL sonrasi duraklama)
- CPU yuku kontrolu
- Trade Guard (SL/TP mesafe dogrulama)
- Recovery modu (drawdown sonrasi davranis ayarlama)
- Dinamik TP/SL hesaplama (RR optimizer)

## Sinyal Degerlendirme
- Adaptif sinyal agirlik sistemi (performansa gore otomatik ayarlama)
- Sinyal kombinasyon bonusu
- Sinyal gecmisi basari kontrolu
- Sinyal backtest dogrulamasi
- Sinyal isisi haritasi (heatmap)
- Trend yonu uyumu kontrolu
- Trend gucu hesaplama
- Mum yapisi analizi (impulsive, engulfing, pin bar)
- Momentum spike tespiti
- Micro-scalping firsati tespiti

## Puan Sistemi
- Toplam skor hesaplama (sinyaller + TP + trend + zaman + mum + spread + hacim)
- Minimum skor esikleri (confidence, signal, TP)
- Dinamik esik ayarlama (missed trade analizine gore)

## Ogrenme ve Adaptasyon
- Islem sonuclarindan ogrenme (TP/SL kaydi)
- Sinyal agirliklarini otomatik guncelleme
- Gunluk ogrenme motoru
- Konfigürasyon optimizer (performans bazli ayar onerisi)
- Self-tuning konfigürasyon
- Kacirilan islem analizi ve esik onerisi
- Pattern benzerlik kontrolu

## Bildirimler
- Telegram entegrasyonu (islem acma/kapama, raporlar)
- E-posta bildirimleri (SMTP)
- Kacirilan islem bildirimleri

## Dashboard
- Rich terminal UI ile canli durum paneli
- Fiyat, TP/SL, RR orani gosterimi
- Sinyal durumu, skor ve trend gosterimi
- Pozisyon suresi ve kalan mum sayisi
- Risk skoru ve spread gosterimi
- TP olasilik ve sure tahmini

## Loglama ve Raporlama
- Yapilandirmis log dosyasi (bot.log)
- Islem kaydi (trades.csv)
- Backtest kaydi (backtest.csv)
- Atlanan islemler kaydi (atlananlar.csv)
- Atlanan islem inceleme kaydi (atlananlar_review.csv)
- TP gecmisi kaydi (tp_history.csv)
- Spread kaydi (spread.csv)
- Gunluk strateji raporu
- Gun sonu performans ozeti

## Backtest
- Gecmis veri uzerinde strateji testi
- Simulasyon bazli TP/SL sonuc hesaplama
- Backtest sonuclari CSV kaydi

## Pozisyon Yonetimi
- Trailing stop otomatik guncelleme
- Breakeven SL tasima
- Trailing TP (kar yonunde TP tasima)
- Pozisyon olcekleme (scale-in)
- Suresiz pozisyon timeout
- Acik islem durumu takibi (open_trades.json)

## Guvenlik Mekanizmalari
- MT5 baglanti kopma/yeniden baglanti yonetimi
- Istenmeyen hata yakalama (sys.excepthook)
- Dosya okuma/yazma hata yonetimi
- Graceful shutdown (finally blogu)

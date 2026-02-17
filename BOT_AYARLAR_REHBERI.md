# AI Trader Bot - Tum Ayarlar Rehberi

Bu dokuman, botun **her bir ayarini**, varsayilan degerini, gecerli araligini, kodda nerede kullanildigini
ve diger ayarlarla etkilesimini en ince ayrintisina kadar aciklar.

> **Not:** Ayarlar `config.yaml` dosyasinda yapilir. Kod varsayilanlari ile config ornegindeki degerler
> farkli olabilir — bu dokumanda **her ikisi de** belirtilmistir.

---

## 1. HESAP AYARLARI (`account`)

| Ayar | Tip | Zorunlu | Varsayilan | Aciklama |
|------|-----|---------|------------|----------|
| `account.login` | int | EVET | — | MT5 hesap numarasi |
| `account.password` | str | EVET | — | MT5 hesap sifresi |
| `account.server` | str | EVET | — | MT5 sunucu adi (orn: `"XMGlobal-Real"`) |

```yaml
account:
  login: 12345678
  password: "SIFRENIZ"
  server: "XMGlobal-Real"
```

---

## 2. SEMBOL VE ZAMAN DILIMI

| Ayar | Tip | Zorunlu | Varsayilan | Aciklama |
|------|-----|---------|------------|----------|
| `symbol` | str | EVET | — | Birincil islem sembolu (orn: `"GOLD"`) |
| `symbols` | list | HAYIR | `[symbol]` | Izlenecek sembol listesi |
| `timeframe` | str | EVET | — | Varsayilan zaman dilimi: `"M1"`, `"M5"`, `"M15"`, `"H1"`, `"H4"` |
| `backtest_mode` | bool | HAYIR | `false` | Eski backtest bayrak (backtest.enabled kullanin) |

```yaml
symbol: "GOLD"
symbols: ["GOLD"]
timeframe: "M1"
backtest_mode: false
```

**Onemli:** GOLD sembolunde pip degeri `0.01`'dir. Bu nedenle 400 pip = $4.00 fiyat mesafesi demektir.

---

## 3. CALISTIRMA AYARLARI (`execution`)

| Ayar | Tip | Kod Vars. | Config Ornek | Aralik | Aciklama |
|------|-----|-----------|--------------|--------|----------|
| `interval_seconds` | int | `15` | `10` | 1-∞ | Ana dongu tarama araligi (saniye). Dusuk deger = daha hizli tepki, daha fazla CPU |
| `enable_auto_trade` | bool | `true` | `true` | — | `false` = bot analiz yapar ama islem acmaz (izleme modu) |
| `enable_end_of_day_routines` | bool | `true` | `true` | — | Gun sonu rapor, ogrenme ve temizlik rutinleri |
| `max_cpu_load_ratio` | float | `1.0` | `1.0` | 0.0-2.0 | CPU yuku bu orani asinca islem durdurulur (1.0 = %100) |
| `max_consecutive_sl` | int | `5` | `3` | 1-10 | Bu kadar ardisik SL sonrasi islem 30 dk duraklatilir |
| `notify_errors` | bool | `false` | `false` | — | `true` = calisma zamani hatalari Telegram'a gonderilir |

```yaml
execution:
  interval_seconds: 10       # Saniyede bir tarama
  enable_auto_trade: true     # Otomatik islem acik
  enable_end_of_day_routines: true
  max_cpu_load_ratio: 1.0     # CPU %100 siniri
  max_consecutive_sl: 3       # 3 SL sonrasi dur
  notify_errors: false
```

**Etkilesimler:**
- `max_consecutive_sl` asildiginda bot 30 dk duraklama moduna girer
- `enable_auto_trade: false` iken tum sinyaller hesaplanir ama MT5'e emir gonderilmez
- `interval_seconds` dusuk ise CPU yuku artar → `max_cpu_load_ratio` ile birlikte ayarlayin

---

## 4. RISK AYARLARI (`risk`)

| Ayar | Tip | Kod Vars. | Config Ornek | Aralik | Aciklama |
|------|-----|-----------|--------------|--------|----------|
| `max_positions` | int | — | `1` | 1-10 | Ayni anda acik pozisyon siniri. **Zorunlu** |
| `lot_size` | float | — | `0.01` | 0.01-∞ | Temel lot buyuklugu. **Zorunlu** |
| `use_atr` | bool | `true` | `true` | — | `true` = ATR bazli TP/SL; `false` = sabit pip kullan |
| `atr_multiplier` | float | `1.0` | `1.0` | 0.5-3.0 | ATR'yi carparak SL mesafesi hesaplar |
| `time_limit_minutes` | int | `45` | `30` | 5-1440 | Pozisyon bu sureden sonra otomatik kapatilir |
| `cooldown_minutes` | int | `2` | `3` | 1-60 | Islemler arasi minimum bekleme suresi |
| `atr_high_threshold` | float | `0.0` | `5.0` | 0-∞ | ATR bu degeri asinca lot kucultulur. 0 = devre disi |
| `atr_lot_reduction` | float | `0.5` | `0.3` | 0.1-1.0 | Yuksek ATR durumunda lot carpani (0.3 = lot %30'a dusurulur) |
| `spread_max` | float | `0.0` | `5.0` | 0-50 | Maks spread (pip). Asildinda islem yapilmaz. 0 = devre disi |
| `rr_ratio` | float | `2.0` | `2.0` | **min 1.2** | Minimum risk/odul orani. 1.2'den dusuk olamaz (otomatik duzeltilir) |
| `min_tp_pips` | float | `200.0` | `400` | GOLD: min 100 | Minimum TP mesafesi (pip). GOLD icin 100'den dusukse 200'e yukseltilir |
| `max_tp_pips` | float | `1500.0` | `1500` | GOLD: min 500 | Maksimum TP mesafesi (pip). GOLD icin 500'den dusukse 1500'e yukseltilir |
| `enable_stop_loss` | bool | `true` | `false` | — | `false` = SL konulmaz, yalniz trailing stop ile korunur |
| `stop_loss_points` | int | `200` | — | 50-2000 | Sabit SL mesafesi (point). Sadece `use_atr: false` iken gecerli |
| `take_profit_points` | int | `300` | — | 100-5000 | Sabit TP mesafesi (point). Sadece `use_atr: false` iken gecerli |

```yaml
risk:
  max_positions: 1
  lot_size: 0.01
  use_atr: true
  atr_multiplier: 1.0
  time_limit_minutes: 30
  cooldown_minutes: 3
  atr_high_threshold: 5.0
  atr_lot_reduction: 0.3
  spread_max: 5.0
  rr_ratio: 2.0
  min_tp_pips: 400
  max_tp_pips: 1500
  enable_stop_loss: false
```

**Otomatik Duzeltmeler (GOLD sembolu icin):**
- `min_tp_pips < 100` → otomatik `200.0`'a yukseltilir
- `max_tp_pips < 500` → otomatik `1500.0`'a yukseltilir
- `rr_ratio < 1.2` → otomatik `1.2`'ye yukseltilir

**Etkilesimler:**
- `use_atr: false` iken `stop_loss_points` ve `take_profit_points` kullanilir
- `atr_high_threshold > 0` ve ATR esigi asarsa → `lot = lot_size * atr_lot_reduction`
- `enable_stop_loss: false` iken sadece trailing stop ile kar korunur
- AI Brain `override_risk: true` ise lot, TP/SL degerleri AI tarafindan override edilir

---

## 5. OZELLIK TOGGLE'LARI (`features`)

| Ayar | Tip | Kod Vars. | Config Ornek | Aciklama |
|------|-----|-----------|--------------|----------|
| `use_fvg` | bool | — | `true` | Fair Value Gap sinyali. **Zorunlu** |
| `use_stochastic` | bool | — | `true` | Stochastic osilatoru. **Zorunlu** |
| `use_bollinger` | bool | — | `true` | Bollinger Bantlari. **Zorunlu** |
| `use_volume` | bool | — | `true` | Hacim analizi. **Zorunlu** |
| `micro_scalping` | bool | `false` | `true` | Mikro firsat tespiti (spread sikismasi, ATR spike, Bollinger temasi) |
| `use_breakout` | bool | `true` | `true` | Kirilim (breakout) tespiti |

```yaml
features:
  use_fvg: true
  use_stochastic: true
  use_bollinger: true
  use_volume: true
  micro_scalping: true
  use_breakout: true
```

**Etkilesimler:**
- AI Brain `override_features: true` ise hangi sinyallerin kullanilacagini AI belirler
- Strateji profilleri (london/ny) bu degerleri seans bazinda override edebilir
- Kapatilan sinyaller skor hesaplamasina dahil edilmez

---

## 6. FILTRE AYARLARI (`filters`)

| Ayar | Tip | Kod Vars. | Config Ornek | Aralik | Aciklama |
|------|-----|-----------|--------------|--------|----------|
| `min_confidence_score` | int | `15` | `40` | 0-100 | Minimum guven skoru. Altinda islem yapilmaz |
| `min_signal_score` | int | `15` | `30` | 0-100 | Minimum sinyal gucu skoru |
| `min_tp_score` | float | `6.0` | `8.0` | 0-100 | Minimum TP ulasilabilirlik skoru |
| `max_tp_minutes` | int | `25` | `20` | 1-1440 | Tahmini TP suresi bu dakikayi asarsa islem atlanir |
| `min_tp_success_likelihood` | float | `0.35` | `0.45` | 0.0-1.0 | Minimum TP basari olasiligi (0.45 = %45) |

```yaml
filters:
  min_confidence_score: 40
  min_signal_score: 30
  min_tp_score: 8.0
  max_tp_minutes: 20
  min_tp_success_likelihood: 0.45
```

**Daha yuksek deger = daha az islem, daha yuksek kalite.**
**Daha dusuk deger = daha fazla islem, daha dusuk kalite.**

**Etkilesimler:**
- AI Brain `override_filters: true` ise esikleri AI dinamik olarak ayarlar
- Ogrenme sistemi bu esikleri otomatik optimize edebilir
- Toparlanma modunda esikler otomatik yukseltilir

---

## 7. OGRENME AYARLARI (`learning`)

| Ayar | Tip | Kod Vars. | Config Ornek | Aralik | Aciklama |
|------|-----|-----------|--------------|--------|----------|
| `enabled` | bool | `true` | `true` | — | Adaptif sinyal agirliklama sistemi |
| `update_interval_minutes` | int | `60` | `30` | 5-1440 | Agirlik guncelleme araligi (dakika) |
| `signal_weight_adjustment_rate` | float | `0.1` | `0.15` | 0.05-0.30 | Agirlik degisim hizi. Dusuk = kararli; yuksek = hizli ama oynak |

```yaml
learning:
  enabled: true
  update_interval_minutes: 30
  signal_weight_adjustment_rate: 0.15
```

**Varsayilan sinyal agirliklari (ogrenme oncesi):**
- FVG: `1.0`
- Stochastic: `0.8`
- Bollinger: `0.7`
- Volume: `0.5`
- Breakout: `0.9`
- Minimum agirlik: `0.1` (hicbir zaman sifira dusmez)

---

## 8. AI BRAIN AYARLARI (`ai_brain`)

| Ayar | Tip | Kod Vars. | Config Ornek | Aralik | Aciklama |
|------|-----|-----------|--------------|--------|----------|
| `enabled` | bool | `true` | `true` | — | AI Brain ana anahtari. Kapatilirsa geleneksel strateji kullanilir |
| `override_strategy` | bool | `true` | `true` | — | AI islem giris/cikis kararlarini kontrol eder |
| `override_risk` | bool | `true` | `true` | — | AI lot buyuklugu, TP/SL mesafelerini kontrol eder |
| `override_features` | bool | `true` | `true` | — | AI hangi sinyallerin kullanilacagini belirler |
| `override_filters` | bool | `true` | `true` | — | AI guven/skor esiklerini dinamik ayarlar |
| `min_trades_for_optimization` | int | `5` | `5` | 1-100 | Bu kadar islemden sonra AI optimize etmeye baslar |
| `optimization_interval_trades` | int | `10` | `10` | 5-100 | Her N islemde parametreler yeniden optimize edilir |
| `min_ai_confidence` | int | `20` | `45` | 0-100 | AI minimum guven skoru. Altinda islem yapilmaz |
| `min_trade_quality` | int | `20` | `35` | 0-100 | Minimum piyasa kalitesi. Altinda islem yapilmaz |
| `max_lot_multiplier` | float | `2.0` | `2.0` | 1.0-5.0 | AI'nin uygulayabilecegi maks lot carpani |
| `min_lot_multiplier` | float | `0.3` | `0.3` | 0.1-1.0 | AI'nin uygulayabilecegi min lot carpani |
| `max_rr_ratio` | float | `5.0` | `5.0` | 2.0-10.0 | Maksimum risk/odul orani |
| `min_rr_ratio` | float | `1.5` | `1.5` | 1.0-5.0 | Minimum risk/odul orani |
| `learning_rate` | float | `0.15` | `0.15` | 0.05-0.30 | AI ogrenme hizi. 0.05 = yavas/kararli, 0.30 = hizli/oynak |

```yaml
ai_brain:
  enabled: true
  override_strategy: true
  override_risk: true
  override_features: true
  override_filters: true
  min_trades_for_optimization: 5
  optimization_interval_trades: 10
  min_ai_confidence: 45
  min_trade_quality: 35
  max_lot_multiplier: 2.0
  min_lot_multiplier: 0.3
  max_rr_ratio: 5.0
  min_rr_ratio: 1.5
  learning_rate: 0.15
```

**Etkilesimler:**
- `enabled: false` → tum AI override'lar devre disi, geleneksel strateji kullanilir
- `override_strategy: true` + `override_risk: true` → AI hem karar hem risk yonetimini kontrol eder
- `min_ai_confidence` ve `min_trade_quality` **her ikisi de** karsilanmalidir islem icin
- `max_lot_multiplier` sert sinirdir — AI bu siniri asacak lot kullanamazken
- Config orneginde `min_ai_confidence: 45` ancak kod varsayilani `20` — config degeriniz gecerlidir

---

## 9. AI OTONOM KONTROLCU AYARLARI (`ai_autonomous`)

| Ayar | Tip | Config Ornek | Aralik | Aciklama |
|------|-----|--------------|--------|----------|
| `enabled` | bool | `true` | — | Otonom mod ana anahtari |
| `self_healing_interval` | int | `900` | 60-3600 | Kendini iyilestirme tarama araligi (saniye). 900 = 15 dk |
| `auto_fix_signals` | bool | `true` | — | Dusuk performansli sinyalleri otomatik devre disi birak |
| `auto_fix_config` | bool | `true` | — | Config sorunlarini otomatik duzelt |
| `evolution_interval_trades` | int | `30` | 10-100 | Her N islemde bir genetik evrim calistir |
| `evolution_population_size` | int | `12` | 4-50 | Evrim populasyonu buyuklugu (aday parametre sayisi) |
| `min_fitness_to_apply` | int | `30` | 0-100 | Evrilmis parametreleri uygulamak icin minimum fitness |
| `daily_target_pips` | int | `50` | 10-500 | Gunluk kar hedefi (pip). Elde edilince otonom mod cautious'a gecer |
| `daily_loss_limit_pips` | int | `-100` | -1000 - -10 | Gunluk kayip limiti (pip). Asilinca devre kesici tetiklenir |
| `weekly_target_pips` | int | `300` | 50-2000 | Haftalik kar hedefi (pip) |
| `max_compound_level` | int | `10` | 1-20 | Bilesik buyume maks seviyesi. Her seviye lot artisi |
| `circuit_breaker_enabled` | bool | `true` | — | Devre kesici aktif. Kritik hatalarda islem otomatik durur |
| `circuit_breaker_cooldown` | int | `30` | 5-120 | Devre kesici soguma suresi (dakika) |

```yaml
ai_autonomous:
  enabled: true
  self_healing_interval: 900
  auto_fix_signals: true
  auto_fix_config: true
  evolution_interval_trades: 30
  evolution_population_size: 12
  min_fitness_to_apply: 30
  daily_target_pips: 50
  daily_loss_limit_pips: -100
  weekly_target_pips: 300
  max_compound_level: 10
  circuit_breaker_enabled: true
  circuit_breaker_cooldown: 30
```

**Drawdown Korunma Seviyeleri (hardcoded):**

| Seviye | Durum | Lot Carpani | Maks Islem/Gun | Guven Artisi |
|--------|-------|-------------|----------------|--------------|
| 0 | Normal | 1.0x | 999 | +0 |
| 1 | Temkinli (Cautious) | 0.7x | 5 | +5 |
| 2 | Savunma (Defensive) | 0.5x | 3 | +10 |
| 3 | Koruma (Protection) | 0.3x | 2 | +20 |
| 4 | Acil (Emergency) | 0.1x | 1 | +30 |

**Otonom Calisma Modlari:**
- **Aggressive:** Yuksek lot, genis TP
- **Normal:** Standart parametreler
- **Cautious:** Dusuk lot, siki filtreler
- **Defensive:** Minimum risk
- **Paused:** Islem yok, sadece izleme

**Etkilesimler:**
- `daily_loss_limit_pips` asilinca → `circuit_breaker_enabled` tetiklenir → islem `circuit_breaker_cooldown` dk durur
- `evolution_interval_trades` ile evrim calisir → `min_fitness_to_apply` esigini gecerse parametreler uygulanir
- `self_healing_interval` ile AI, dusuk performansli sinyalleri otomatik tespit edip `auto_fix_signals` ise kapatir

---

## 10. NANOSCALPER AYARLARI (`nanoscalper`)

| Ayar | Tip | Kod Vars. | Config Ornek | Aralik | Aciklama |
|------|-----|-----------|--------------|--------|----------|
| `enabled` | bool | `false` | `false` | — | Nanoscalper modu. Telegram `/ns` ile de acilir |
| `mode` | str | `"M5"` | `"M5"` | M1/M5/M15 | Aktif scalping zaman dilimi |
| `m1_enabled` | bool | `true` | `true` | — | M1 scalping izni |
| `m5_enabled` | bool | `true` | `true` | — | M5 scalping izni |
| `m15_enabled` | bool | `true` | `true` | — | M15 scalping izni |
| `lot_size` | float | `0.05` | `0.05` | **min 0.05** | Varsayilan lot (min 0.05 zorlanir) |
| `min_lot_size` | float | `0.05` | `0.05` | 0.01-1.0 | Minimum izin verilen lot |
| `max_lot_size` | float | `1.0` | `1.0` | 0.1-10.0 | Maksimum izin verilen lot |
| `m1_tp_atr_mult` | float | `0.4` | `0.6` | 0.2-2.0 | M1: TP = ATR * bu carpan |
| `m1_sl_atr_mult` | float | `0.3` | `0.3` | 0.1-1.0 | M1: SL = ATR * bu carpan |
| `m1_max_duration` | int | `5` | `5` | 1-30 | M1: maks tutma suresi (dk) |
| `m5_tp_atr_mult` | float | `0.6` | `1.0` | 0.3-3.0 | M5: TP = ATR * bu carpan |
| `m5_sl_atr_mult` | float | `0.4` | `0.4` | 0.1-1.5 | M5: SL = ATR * bu carpan |
| `m5_max_duration` | int | `15` | `15` | 3-60 | M5: maks tutma suresi (dk) |
| `m15_tp_atr_mult` | float | `0.8` | `1.3` | 0.5-4.0 | M15: TP = ATR * bu carpan |
| `m15_sl_atr_mult` | float | `0.5` | `0.5` | 0.2-2.0 | M15: SL = ATR * bu carpan |
| `m15_max_duration` | int | `30` | `30` | 5-120 | M15: maks tutma suresi (dk) |
| `min_confidence` | int | `15` | `15` | 0-100 | Dusuk guven esigi (hiz icin) |
| `min_rr_ratio` | float | `1.2` | `1.2` | 1.0-3.0 | Dusuk RR (hizli scalp icin) |
| `cooldown_seconds` | int | `30` | `30` | 5-300 | Islemler arasi bekleme (saniye) |
| `max_trades_per_hour` | int | `10` | `10` | 1-60 | Saatlik maks islem siniri |

```yaml
nanoscalper:
  enabled: false
  mode: "M5"
  m1_enabled: true
  m5_enabled: true
  m15_enabled: true
  lot_size: 0.05
  min_lot_size: 0.05
  max_lot_size: 1.0
  m1_tp_atr_mult: 0.6
  m1_sl_atr_mult: 0.3
  m1_max_duration: 5
  m5_tp_atr_mult: 1.0
  m5_sl_atr_mult: 0.4
  m5_max_duration: 15
  m15_tp_atr_mult: 1.3
  m15_sl_atr_mult: 0.5
  m15_max_duration: 30
  min_confidence: 15
  min_rr_ratio: 1.2
  cooldown_seconds: 30
  max_trades_per_hour: 10
```

**Not:** `lot_size` config'de ne yazilirsa yazilsin minimum `0.05` olarak zorlanir.

**Mod Karsilastirmasi:**

| Ozellik | M1 | M5 | M15 |
|---------|-----|-----|------|
| TP (ATR carpani) | 0.6x | 1.0x | 1.3x |
| SL (ATR carpani) | 0.3x | 0.4x | 0.5x |
| RR Orani | 2.0 | 2.5 | 2.6 |
| Maks Sure | 5 dk | 15 dk | 30 dk |
| Hiz | Ultra-hizli | Hizli | Orta |

---

## 11. BACKTEST AYARLARI (`backtest`)

| Ayar | Tip | Kod Vars. | Config Ornek | Aciklama |
|------|-----|-----------|--------------|----------|
| `enabled` | bool | `false` | `false` | Backtest modu. Acikken gercek islem yapilmaz |
| `start_date` | str | `""` | `"2025-01-01"` | Test baslangic tarihi (YYYY-MM-DD) |
| `end_date` | str | `""` | `"2025-01-31"` | Test bitis tarihi (YYYY-MM-DD) |
| `timeframes` | list | `null` | `["M5","M15","H1"]` | Test edilecek zaman dilimleri |
| `initial_balance` | float | `10000.0` | `10000.0` | Sanal baslangic bakiyesi ($) |
| `report_dir` | str | `"logs/backtest_reports"` | `"logs/backtest_reports"` | Rapor kayit klasoru |
| `send_signals_to_telegram` | bool | `true` | `true` | Her sanal islemi Telegram'a gonder |
| `send_report_to_telegram` | bool | `true` | `true` | Test bitince ozet raporu Telegram'a gonder |

```yaml
backtest:
  enabled: false
  start_date: "2025-01-01"
  end_date: "2025-01-31"
  timeframes: ["M5", "M15", "H1"]
  initial_balance: 10000.0
  report_dir: "logs/backtest_reports"
  send_signals_to_telegram: true
  send_report_to_telegram: true
```

**Backtest Motoru Dahili Esikler (hardcoded):**
- Minimum bar sayisi: `60` (daha az veri varsa backtest calismaz)
- Minimum aktif sinyal: `2` (islem icin en az 2 sinyal gerekli)
- Maks ardisik SL: `3` (sonra 10 bar bekleme)
- Islem arasi bekleme: `4` bar
- Skor esigi: `2.0`

---

## 12. TELEGRAM AYARLARI (`telegram`)

| Ayar | Tip | Kod Vars. | Aciklama |
|------|-----|-----------|----------|
| `enabled` | bool | `false` | Telegram bildirimleri aktif |
| `token` | str | `""` | Telegram Bot API token'i (@BotFather'dan alinir) |
| `chat_id` | str | `""` | Bildirim gonderilecek sohbet ID'si |

```yaml
telegram:
  enabled: true
  token: "123456789:ABCdefGHIjklMNOpqrsTUVwxyz"
  chat_id: "987654321"
```

---

## 13. E-POSTA AYARLARI (`email`)

| Ayar | Tip | Kod Vars. | Aciklama |
|------|-----|-----------|----------|
| `enabled` | bool | `false` | E-posta bildirimleri aktif |
| `smtp_host` | str | `""` | SMTP sunucu adresi |
| `smtp_port` | int | `587` | SMTP portu (587 = TLS, 465 = SSL) |
| `username` | str | `""` | SMTP kullanici adi |
| `password` | str | `""` | SMTP sifresi |
| `from_address` | str | `""` | Gonderen e-posta adresi |
| `to_address` | str | `""` | Alici e-posta adresi |
| `use_tls` | bool | `true` | TLS sifreleme kullan |

```yaml
email:
  enabled: false
  smtp_host: "smtp.gmail.com"
  smtp_port: 587
  username: "your@gmail.com"
  password: "app-specific-password"
  from_address: "bot@gmail.com"
  to_address: "you@gmail.com"
  use_tls: true
```

---

## 14. DASHBOARD AYARLARI (`dashboard`)

| Ayar | Tip | Zorunlu | Aciklama |
|------|-----|---------|----------|
| `refresh_seconds` | int | EVET | Terminal paneli yenileme araligi (saniye) |

```yaml
dashboard:
  refresh_seconds: 10
```

---

## 15. LOGLAMA AYARLARI (`logging`)

| Ayar | Tip | Zorunlu | Aciklama |
|------|-----|---------|----------|
| `file` | str | EVET | Log dosyasi yolu |
| `level` | str | EVET | Log seviyesi: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |

```yaml
logging:
  file: "logs/bot.log"
  level: "INFO"
```

**Log Seviyeleri:**
- `DEBUG`: Tum hesaplama detaylari (cok fazla veri)
- `INFO`: Islem aksiyonlari, sinyaller, kararlar (onerilen)
- `WARNING`: Filtre redleri, olagan disi durumlar
- `ERROR`: Hata ve istisnalar

---

## 16. STRATEJI PROFILLERI (`strategy_profiles`)

Her seans icin ayri ozellik toggle'lari tanimlanir:

```yaml
strategy_profiles:
  london:
    start: "07:00"       # Seans baslangic saati (UTC)
    end: "12:00"         # Seans bitis saati (UTC)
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

**Mevcut saat bir seans araligina duserse, o seansin ozellik ayarlari ana `features` ayarlarini override eder.**

---

## 17. KODDA GOMULU SABIT DEGERLER (HARDCODED)

Bu degerler config.yaml'da degistirilemez, sadece kaynak koddan degistirilir:

### 17.1 Gosterge Parametreleri

| Gosterge | Parametre | Deger | Dosya |
|----------|-----------|-------|-------|
| Stochastic | K periyot | 14 | indicators.py |
| Stochastic | D periyot | 3 | indicators.py |
| Bollinger | SMA periyot | 20 | indicators.py |
| Bollinger | Standart sapma | 2.0 | indicators.py |
| ATR | Periyot | 14 | indicators.py |
| RSI | Periyot | 14 | indicators.py |
| MACD | Hizli | 12 | indicators.py |
| MACD | Yavas | 26 | indicators.py |
| MACD | Sinyal | 9 | indicators.py |
| EMA | Periyotlar | 9, 20, 50, 200 | indicators.py |
| ADX | Trend esigi | 20 | indicators.py |
| ADX | Guclu trend | 30 | indicators.py |
| Williams %R | Asiri satim | -80 | indicators.py |
| Williams %R | Asiri alim | -20 | indicators.py |

### 17.2 Trailing Stop Seviyeleri

| Ilerleme | Kilitlenmis Kar |
|----------|-----------------|
| >= %95 | %93 |
| >= %90 | %88 |
| >= %85 | %82 |
| >= %75 | %70 |
| >= %65 | %58 |
| >= %55 | %45 |
| >= %45 | %35 |
| >= %35 | %22 |
| >= %25 | %12 |
| >= %15 | Breakeven + %3 |

### 17.3 Seans ATR Carpanlari

| Seans | Saat (UTC) | ATR Carpani |
|-------|------------|-------------|
| Londra/NY Overlap | 13:00-16:00 | 1.15x |
| Londra | 07:00-13:00 | 1.05x |
| New York | 13:00-22:00 | 1.05x |
| Asya/Diger | Diger | 0.85x |

### 17.4 Risk Isisi Puanlama

| Faktor | Kosul | Puan |
|--------|-------|------|
| Volatilite | ATR orani >= 1.3 | 2.0 |
| Volatilite | ATR orani >= 1.0 | 1.5 |
| Volatilite | ATR orani < 1.0 | 0.8 |
| Spread | >= 2.0 pip | 2.0 |
| Spread | >= 1.0 pip | 1.3 |
| Spread | < 1.0 pip | 0.6 |
| Likidite | Hacim orani < 0.6 | 2.0 |
| Likidite | Hacim orani < 0.9 | 1.3 |
| Likidite | Hacim orani >= 0.9 | 0.6 |
| Zaman | 21:00-02:00 UTC | 1.5 |
| Zaman | Diger saatler | 0.5 |
| Haber | Beklenen haber | 2.0 |

**Risk Isisi Modlari:**
- Toplam < 4 → **Safe** (lot kucultme)
- 4-7 arasi → **Normal** (standart islem)
- Toplam > 7 → **Block** (islem engellenir)

### 17.5 Trade Guard Sinirlari

| Kontrol | GOLD | Diger |
|---------|------|-------|
| Maks spread | 10.0 pip | 5.0 pip |
| Min SL/ATR | >= 0.1x ATR | >= 0.1x ATR |
| Min RR orani | 1.2 | 1.2 |

### 17.6 TP Skor Bilesenleri

| ATR-TP Orani | Puan |
|--------------|------|
| <= 0.8x ATR | 25 |
| <= 1.0x ATR | 22 |
| <= 1.3x ATR | 18 |
| <= 1.8x ATR | 12 |
| <= 2.5x ATR | 6 |
| > 2.5x ATR | 0 |

### 17.7 Guven Skoru Bilesenleri

| Bilesen | Maks Puan |
|---------|-----------|
| Sinyal sayisi | 30 |
| ATR kararliligi | 15 |
| Spread kalitesi | 10 |
| Zaman kalitesi | 10 |
| Yon tutarliligi | 15 |
| Momentum kalitesi | 10 |
| Risk/Odul bagi | 10 |
| **Toplam** | **100** |

### 17.8 Toparlanma Modu

| Parametre | Deger |
|-----------|-------|
| Son N islem penceresi | 5 |
| Tetikleme esigi | 2 ardisik kayip |
| Cikis icin TP sayisi | 3 ardisik TP |
| Lot azaltma | %60 (0.6x) |

### 17.9 Akilli Ogrenici Siniflama

| Kategori | Kosul | Deger |
|----------|-------|-------|
| Trend | > 65 | "up" |
| Trend | < 35 | "down" |
| Trend | 35-65 | "neutral" |
| Volatilite | > 1.3 | "high" |
| Volatilite | < 0.7 | "low" |
| Volatilite | 0.7-1.3 | "medium" |
| RSI | < 35 | "oversold" |
| RSI | > 65 | "overbought" |
| RSI | 35-65 | "neutral" |

### 17.10 Genetik Algoritma Parametreleri

| Parametre | Deger |
|-----------|-------|
| Populasyon boyutu | 12 |
| Elit sayisi | 3 |
| Mutasyon orani | 0.3 (%30) |
| Mutasyon gucu | 0.15 |

### 17.11 AI Risk Yoneticisi Sinirlari

| Parametre | Min | Maks |
|-----------|-----|------|
| Lot carpani | 0.3 | 2.0 |
| TP carpani | 0.5 | 2.0 |
| SL carpani | 0.5 | 1.5 |
| RR orani | 1.5 | 5.0 |
| Trailing aktivasyon | 0.3 | 0.7 |

### 17.12 Otonom Kontrolcu Zamanlayicilari

| Gorev | Aralik |
|-------|--------|
| Kendini iyilestirme | 900 sn (15 dk) |
| Evrim (islem bazli) | 30 islem |
| Evrim (zaman bazli) | 3600 sn (1 saat min) |
| Rapor | 1800 sn (30 dk) |

---

## 18. CALISMA ZAMANI DOSYALARI

Bot calisirken otomatik olusturulan/guncellenen dosyalar:

| Dosya | Amac | Format |
|-------|------|--------|
| `performance.json` | Islem gecmisi, sinyal agirliklari | JSON |
| `signal_weights.json` | Adaptif sinyal agirliklari | JSON |
| `signal_combos.json` | Sinyal kombinasyon istatistikleri | JSON |
| `open_trades.json` | Acik pozisyon detaylari | JSON |
| `recovery_state.json` | Toparlanma modu durumu | JSON |
| `smart_learner.json` | Desen hafizasi ve ogrenme | JSON |
| `ai_memory.json` | AI beyin hafizasi | JSON |
| `ai_controller_state.json` | Otonom kontrolcu durumu | JSON |
| `ai_evolver_state.json` | Evrim populasyonu ve fitness | JSON |
| `ai_healer_state.json` | Iyilestirici hata kayitlari | JSON |
| `ai_wealth_state.json` | Servet yonetimi durumu | JSON |
| `logs/bot.log` | Ana aktivite logu | text |
| `logs/trades.csv` | Islem gecmisi | CSV |
| `logs/atlananlar.csv` | Atlanan islemler | CSV |
| `logs/atlananlar_review.csv` | Atlanan islem analizi | CSV |
| `logs/tp_history.csv` | TP zamanlama analizi | CSV |
| `logs/spread.csv` | Spread istatistikleri | CSV |
| `logs/tp_lock_decisions.csv` | TP kilit kararlari | CSV |
| `logs/ai_healer.csv` | Iyilestirici olaylari | CSV |
| `logs/daily_report.txt` | Gunluk ozet | text |
| `signal_heatmap.json` | Saatlik sinyal basari haritasi | JSON |

---

## 19. AYAR ETKILESIM MATRISI

### Karsilikli Bagimliliklari

```
risk.use_atr: true
  └→ risk.atr_multiplier etkili olur
  └→ risk.stop_loss_points / take_profit_points YOKSAYILIR

risk.use_atr: false
  └→ risk.stop_loss_points / take_profit_points kullanilir
  └→ risk.atr_multiplier YOKSAYILIR

ai_brain.enabled: true
  └→ ai_brain.override_strategy → filters ayarlari AI tarafindan yonetilir
  └→ ai_brain.override_risk → risk.lot_size AI tarafindan override edilir
  └→ ai_brain.override_features → features toggle'lari AI tarafindan yonetilir
  └→ ai_brain.override_filters → filters esikleri AI tarafindan dinamik ayarlanir

ai_brain.enabled: false
  └→ Tum override'lar devre disi
  └→ Geleneksel strateji ve filtreler kullanilir

nanoscalper.enabled: true
  └→ risk.lot_size YERINE nanoscalper.lot_size kullanilir
  └→ risk.time_limit_minutes YERINE m*_max_duration kullanilir
  └→ risk.cooldown_minutes YERINE cooldown_seconds kullanilir
  └→ TP/SL icin m*_tp_atr_mult / m*_sl_atr_mult kullanilir

risk.atr_high_threshold > 0 VE ATR > esik
  └→ lot = risk.lot_size * risk.atr_lot_reduction

risk.enable_stop_loss: false
  └→ MT5'e SL gonderilmez
  └→ Yalnizca trailing stop ile pozisyon korunur

execution.max_consecutive_sl asildinda
  └→ 30 dk duraklama (hardcoded)
  └→ Toparlanma modu aktif olabilir

ai_autonomous.daily_loss_limit_pips asildinda
  └→ circuit_breaker tetiklenir
  └→ circuit_breaker_cooldown suresi kadar islem durur
```

### Oncelik Sirasi

```
1. Circuit Breaker (en yuksek oncelik - her seyi durdurur)
2. CPU yuku korumasi
3. Trade Guard (spread, SL, RR dogrulama)
4. Risk Heat Score (block modu)
5. SL serisi korumasi
6. Cooldown korumasi
7. AI Brain karari (override_strategy)
8. Filtre esikleri (min_confidence, min_signal, min_tp)
9. TP dogrulama katmanlari
10. Islem acma (en dusuk oncelik - tum kontrolleri gecmeli)
```

---

## 20. TAM ORNEK CONFIG.YAML

```yaml
# === HESAP ===
account:
  login: 12345678
  password: "SIFRENIZ"
  server: "XMGlobal-Real"

# === SEMBOL ===
symbol: "GOLD"
symbols: ["GOLD"]
timeframe: "M1"
backtest_mode: false

# === CALISTIRMA ===
execution:
  interval_seconds: 10
  enable_auto_trade: true
  enable_end_of_day_routines: true
  max_cpu_load_ratio: 1.0
  max_consecutive_sl: 3
  notify_errors: false

# === RISK ===
risk:
  max_positions: 1
  lot_size: 0.01
  use_atr: true
  atr_multiplier: 1.0
  time_limit_minutes: 30
  cooldown_minutes: 3
  atr_high_threshold: 5.0
  atr_lot_reduction: 0.3
  spread_max: 5.0
  rr_ratio: 2.0
  min_tp_pips: 400
  max_tp_pips: 1500
  enable_stop_loss: false

# === OZELLIKLER ===
features:
  use_fvg: true
  use_stochastic: true
  use_bollinger: true
  use_volume: true
  micro_scalping: true
  use_breakout: true

# === STRATEJI PROFILLERI ===
strategy_profiles:
  london:
    start: "07:00"
    end: "12:00"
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

# === DASHBOARD ===
dashboard:
  refresh_seconds: 10

# === LOGLAMA ===
logging:
  file: "logs/bot.log"
  level: "INFO"

# === FILTRELER ===
filters:
  min_confidence_score: 40
  min_signal_score: 30
  min_tp_score: 8.0
  max_tp_minutes: 20
  min_tp_success_likelihood: 0.45

# === OGRENME ===
learning:
  enabled: true
  update_interval_minutes: 30
  signal_weight_adjustment_rate: 0.15

# === AI BRAIN ===
ai_brain:
  enabled: true
  override_strategy: true
  override_risk: true
  override_features: true
  override_filters: true
  min_trades_for_optimization: 5
  optimization_interval_trades: 10
  min_ai_confidence: 45
  min_trade_quality: 35
  max_lot_multiplier: 2.0
  min_lot_multiplier: 0.3
  max_rr_ratio: 5.0
  min_rr_ratio: 1.5
  learning_rate: 0.15

# === AI OTONOM ===
ai_autonomous:
  enabled: true
  self_healing_interval: 900
  auto_fix_signals: true
  auto_fix_config: true
  evolution_interval_trades: 30
  evolution_population_size: 12
  min_fitness_to_apply: 30
  daily_target_pips: 50
  daily_loss_limit_pips: -100
  weekly_target_pips: 300
  max_compound_level: 10
  circuit_breaker_enabled: true
  circuit_breaker_cooldown: 30

# === NANOSCALPER ===
nanoscalper:
  enabled: false
  mode: "M5"
  m1_enabled: true
  m5_enabled: true
  m15_enabled: true
  lot_size: 0.05
  min_lot_size: 0.05
  max_lot_size: 1.0
  m1_tp_atr_mult: 0.6
  m1_sl_atr_mult: 0.3
  m1_max_duration: 5
  m5_tp_atr_mult: 1.0
  m5_sl_atr_mult: 0.4
  m5_max_duration: 15
  m15_tp_atr_mult: 1.3
  m15_sl_atr_mult: 0.5
  m15_max_duration: 30
  min_confidence: 15
  min_rr_ratio: 1.2
  cooldown_seconds: 30
  max_trades_per_hour: 10

# === BACKTEST ===
backtest:
  enabled: false
  start_date: "2025-01-01"
  end_date: "2025-01-31"
  timeframes: ["M5", "M15", "H1"]
  initial_balance: 10000.0
  report_dir: "logs/backtest_reports"
  send_signals_to_telegram: true
  send_report_to_telegram: true

# === TELEGRAM ===
telegram:
  enabled: true
  token: "BOT_TOKEN"
  chat_id: "CHAT_ID"

# === E-POSTA ===
email:
  enabled: false
  smtp_host: "smtp.example.com"
  smtp_port: 587
  username: "user@example.com"
  password: "SIFRENIZ"
  from_address: "bot@example.com"
  to_address: "you@example.com"
  use_tls: true
```

---

*Bu dokuman, AI Trader Bot'un tum ayarlarini, varsayilanlarini, gecerli aralik degerlerini,
kodda gomulu sabit degerleri ve ayarlar arasi etkilesimleri kapsamaktadir.*
*Toplam: 100+ ayar, 50+ hardcoded sabit, 20+ calisma zamani dosyasi*
*Son guncelleme: 2026-02-17*

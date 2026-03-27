# MetaTrader 5 Bot Geliştirme: En İyi Yazılım Dilleri

Python dışında MetaTrader 5 (MT5) için bot geliştirmede kullanabileceğiniz diller ve karşılaştırmaları.

---

## 1. MQL5 (En İyi Seçenek — Native)

MT5'in kendi yerleşik dilidir. C++ sözdizimine çok benzer.

**Avantajlar:**
- MT5 platformuna doğrudan entegre, sıfır gecikme
- Expert Advisor (EA), indikatör ve script yazmak için özel olarak tasarlandı
- MetaEditor IDE ücretsiz gelir, kurulum gerekmez
- Broker sunucusunda çalışır — internet kesilse bile bot çalışmaya devam eder
- En yüksek performans (tick verisi işleme hızı)
- MQL5.com'da devasa kütüphane ve topluluk desteği

**Dezavantajlar:**
- Yalnızca MT5 ekosistemi içinde kullanılır
- İlk öğrenme eğrisi orta seviyede (C# bilenler hızlı adapte olur)

**Örnek MQL5 EA Şablonu:**
```mql5
// Expert Advisor - MQL5
input double LotSize = 0.1;
input int MAPeriod = 14;

int OnInit() {
   return(INIT_SUCCEEDED);
}

void OnTick() {
   double ma = iMA(_Symbol, PERIOD_H1, MAPeriod, 0, MODE_SMA, PRICE_CLOSE);
   double price = SymbolInfoDouble(_Symbol, SYMBOL_BID);

   if (price > ma) {
      // Alış sinyali
   }
}
```

---

## 2. C# (.NET / MT5 API Entegrasyonu)

MetaQuotes'un Manager API'si veya `MetaTrader5` NuGet paketi üzerinden C# ile MT5 kontrol edilebilir.

**Avantajlar:**
- Güçlü tip sistemi ve modern dil özellikleri (LINQ, async/await)
- Zengin .NET ekosistemi (Entity Framework, SignalR, WPF vs.)
- Kurumsal uygulamalar ve broker tarafı sistemler için ideal
- Harici veritabanı, REST API entegrasyonu kolaydır

**Dezavantajlar:**
- Manager API genellikle broker'lara özel lisanslıdır
- Gecikme MQL5'e kıyasla daha yüksektir (ağ katmanı var)
- Retail trader için erişim kısıtlı olabilir

**Örnek C# Bağlantı Kodu (MT5 .NET Wrapper):**
```csharp
using MT5Wrapper;

var terminal = new MT5Terminal();
terminal.Connect("localhost", 443);

var tick = terminal.GetLastTick("EURUSD");
Console.WriteLine($"Bid: {tick.Bid}, Ask: {tick.Ask}");
```

---

## 3. C++ (DLL Entegrasyonu)

MQL5 içinden `.dll` dosyası çağırarak C++ kodu çalıştırılabilir.

**Avantajlar:**
- Maksimum performans — HFT (High Frequency Trading) botları için idealdir
- Özel matematiksel/istatistiksel kütüphaneler entegre edilebilir
- MQL5 + C++ DLL kombinasyonu, piyasadaki en hızlı bot mimarisidir

**Dezavantajlar:**
- Geliştirme karmaşık, hata ayıklama (debugging) zordur
- DLL izinleri güvenlik açığı yaratabilir
- Geliştirme süresi uzundur

**MQL5'ten C++ DLL çağırma:**
```mql5
#import "MyBot.dll"
   double CalculateSignal(double price, double ma);
#import

void OnTick() {
   double signal = CalculateSignal(Close[0], iMA(...));
}
```

---

## Karşılaştırma Tablosu

| Dil       | Performans   | Öğrenme Kolaylığı | MT5 Entegrasyonu | Kullanım Alanı              |
|-----------|-------------|-------------------|------------------|-----------------------------|
| **MQL5**  | Çok Yüksek  | Orta              | Yerleşik (Native)| EA, İndikatör, Script       |
| **C#**    | Orta        | Kolay (C# bilenler)| API üzerinden   | Kurumsal sistemler, Broker  |
| **C++**   | En Yüksek   | Zor               | DLL üzerinden    | HFT, Yüksek Frekanslı İşlem |

---

## Tavsiye

| Senaryo | Önerilen Dil |
|---------|-------------|
| Bireysel trader, EA geliştirme | **MQL5** |
| C# biliyorum, MT5'i dış sisteme bağlamak istiyorum | **C# + MT5 API** |
| Ultra-düşük gecikme (HFT) | **MQL5 + C++ DLL** |
| Karmaşık strateji, backtesting, veri analizi | **Python + MQL5 kombinasyonu** |

---

## MQL5'te Arayüz (GUI) Tasarımı

Evet, MQL5'te görsel arayüz oluşturulabilir. İki farklı yöntem vardır:

---

### Yöntem 1: Yerleşik Grafik Nesneleri (Basit GUI)

MT5'in kendi grafik objelerini kullanarak temel arayüz elemanları çizilebilir.

```mql5
// Buton oluşturma
ObjectCreate(0, "MyButton", OBJ_BUTTON, 0, 0, 0);
ObjectSetInteger(0, "MyButton", OBJPROP_XDISTANCE, 20);   // X konumu
ObjectSetInteger(0, "MyButton", OBJPROP_YDISTANCE, 30);   // Y konumu
ObjectSetInteger(0, "MyButton", OBJPROP_XSIZE, 120);      // Genişlik
ObjectSetInteger(0, "MyButton", OBJPROP_YSIZE, 35);       // Yükseklik
ObjectSetString(0,  "MyButton", OBJPROP_TEXT, "Alış Yap");
ObjectSetInteger(0, "MyButton", OBJPROP_COLOR, clrWhite);
ObjectSetInteger(0, "MyButton", OBJPROP_BGCOLOR, clrGreen);

// Etiket (Label) oluşturma
ObjectCreate(0, "MyLabel", OBJ_LABEL, 0, 0, 0);
ObjectSetInteger(0, "MyLabel", OBJPROP_XDISTANCE, 20);
ObjectSetInteger(0, "MyLabel", OBJPROP_YDISTANCE, 80);
ObjectSetString(0,  "MyLabel", OBJPROP_TEXT, "Bot Aktif");
ObjectSetInteger(0, "MyLabel", OBJPROP_COLOR, clrLime);
```

**Oluşturulabilecek objeler:**
| Obje | Açıklama |
|------|----------|
| `OBJ_BUTTON` | Tıklanabilir buton |
| `OBJ_LABEL` | Metin etiketi |
| `OBJ_EDIT` | Metin giriş kutusu |
| `OBJ_RECTANGLE_LABEL` | Arka plan/panel kutusu |
| `OBJ_BITMAP_LABEL` | Resim/ikon |

---

### Yöntem 2: MQL5 Dialog Kütüphanesi (Gelişmiş GUI)

MetaQuotes, `<Controls/Dialog.mqh>` adında hazır bir GUI framework'ü sunar. Profesyonel arayüzler için kullanılır.

```mql5
#include <Controls\Dialog.mqh>
#include <Controls\Button.mqh>
#include <Controls\Label.mqh>
#include <Controls\Edit.mqh>

// Panel sınıfı
class MyPanel : public CAppDialog {
private:
   CButton  m_btnBuy;
   CButton  m_btnSell;
   CLabel   m_lblStatus;
   CEdit    m_editLot;

public:
   bool Create(const long chart, const string name,
               const int subwin, const int x, const int y) {
      // Ana pencereyi oluştur
      if(!CAppDialog::Create(chart, name, subwin, x, y, x+300, y+200))
         return false;

      // Alış butonu
      m_btnBuy.Create(chart, "BtnBuy", subwin, 10, 10, 130, 40);
      m_btnBuy.Text("ALIŞ");
      Add(m_btnBuy);

      // Satış butonu
      m_btnSell.Create(chart, "BtnSell", subwin, 150, 10, 280, 40);
      m_btnSell.Text("SATIŞ");
      Add(m_btnSell);

      // Lot giriş kutusu
      m_editLot.Create(chart, "EditLot", subwin, 10, 60, 130, 85);
      m_editLot.Text("0.10");
      Add(m_editLot);

      // Durum etiketi
      m_lblStatus.Create(chart, "LblStatus", subwin, 10, 100, 280, 120);
      m_lblStatus.Text("Bot Bekliyor...");
      Add(m_lblStatus);

      return true;
   }
};

MyPanel panel;

int OnInit() {
   panel.Create(0, "Bot Kontrol Paneli", 0, 50, 50);
   panel.Run();
   return INIT_SUCCEEDED;
}

void OnChartEvent(const int id, const long &lparam,
                  const double &dparam, const string &sparam) {
   panel.ChartEvent(id, lparam, dparam, sparam);

   if(id == CHARTEVENT_OBJECT_CLICK) {
      if(sparam == "BtnBuy") {
         double lot = StringToDouble(ObjectGetString(0, "EditLot", OBJPROP_TEXT));
         // Alış işlemi yap
      }
   }
}
```

---

### GUI Bileşenleri (Controls Kütüphanesi)

| Bileşen | Dosya | Açıklama |
|---------|-------|----------|
| `CButton` | `Controls\Button.mqh` | Buton |
| `CLabel` | `Controls\Label.mqh` | Metin etiketi |
| `CEdit` | `Controls\Edit.mqh` | Metin giriş kutusu |
| `CComboBox` | `Controls\ComboBox.mqh` | Açılır liste |
| `CCheckBox` | `Controls\CheckBox.mqh` | Onay kutusu |
| `CSpinEdit` | `Controls\SpinEdit.mqh` | Sayı artırma/azaltma |
| `CListView` | `Controls\ListView.mqh` | Liste görünümü |
| `CTreeView` | `Controls\TreeView.mqh` | Ağaç görünümü |

---

### GUI Yeteneklerinin Sınırları

**Yapılabilir:**
- Panel, buton, form, açılır liste, onay kutusu
- Grafik üzerine çizim (çizgi, dikdörtgen, ok vs.)
- Özel indikatör göstergeleri
- Tablo/grid benzeri görünümler

**Yapılamaz / Zor olan:**
- Grafik dışı pencere (sistem penceresi, popup)
- Animasyon ve gelişmiş efektler
- Web tabanlı arayüz (bunun için harici uygulama gerekir)

---

## Kaynaklar

- [MQL5 Resmi Dokümantasyonu](https://www.mql5.com/en/docs)
- [MQL5 GUI Controls Kütüphanesi](https://www.mql5.com/en/docs/standardlibrary/controls)
- [MetaEditor IDE İndirme](https://www.metatrader5.com/en/automated-trading/metaeditor)
- [MQL5 Kod Marketi](https://www.mql5.com/en/market)

//+------------------------------------------------------------------+
//| GoldBridgeEA.mq5                                                 |
//| GOLD (XAUUSD) Scalping Bot — TCP Bridge EA                      |
//| C# WPF uygulaması ile JSON/TCP üzerinden iletişim kurar          |
//+------------------------------------------------------------------+
#property copyright "Gold Scalping Bot"
#property version   "2.00"
#property strict

// ── Kütüphaneler ────────────────────────────────────────────────────
#include <Trade\Trade.mqh>
#include <Trade\PositionInfo.mqh>
#include <Indicators\Trend.mqh>

// ── Giriş Parametreleri ─────────────────────────────────────────────
input string   EA_Comment      = "GoldScalpingBot";
input string   TCP_Host        = "127.0.0.1";
input int      TCP_Port        = 9090;
input int      ReconnectSec    = 5;
input bool     ShowStatusPanel = true;
input bool     AllowSocket     = true;   // true = TCP bağlantısı etkin

// ── Sabitler ────────────────────────────────────────────────────────
#define SYMBOL_XAUUSD  "XAUUSD"
#define BUFFER_SIZE    65536

// ── Global Değişkenler ──────────────────────────────────────────────
CTrade         g_trade;
CPositionInfo  g_pos;

int    g_socket           = INVALID_HANDLE;
bool   g_connected        = false;
datetime g_lastReconnect  = 0;
string g_lastCommand      = "—";
int    g_tick_count       = 0;
string g_recv_buffer      = "";   // TCP paket birleştirme tamponu

// İndikatör handles
int h_atr;
int h_rsi;
int h_bb;
int h_ema9, h_ema21, h_ema50;
int h_macd_main, h_macd_sig, h_macd_hist;
int h_stoch_k, h_stoch_d;

// Panel obje isimleri
string PNL_BG       = "GSB_BG";
string PNL_TITLE    = "GSB_TITLE";
string PNL_STATUS   = "GSB_STATUS";
string PNL_PRICE    = "GSB_PRICE";
string PNL_CMD      = "GSB_CMD";

//+------------------------------------------------------------------+
//| EA Başlatma                                                       |
//+------------------------------------------------------------------+
int OnInit()
{
    // Sadece XAUUSD'de çalışsın
    if(Symbol() != SYMBOL_XAUUSD && Symbol() != "GOLD" &&
       StringFind(Symbol(), "XAU") < 0)
    {
        MessageBox("Bu EA yalnızca XAUUSD (GOLD) sembolünde çalışır!\nLütfen XAUUSD grafiğine ekleyin.",
                   "Hata", MB_OK|MB_ICONERROR);
        return INIT_FAILED;
    }

    Print("GOLDBRIDGE >>> ========== OnInit BASLADI ==========");
    Print("GOLDBRIDGE >>> Sembol (Symbol()): ", Symbol());
    Print("GOLDBRIDGE >>> MT5 Build Numarasi: ", TerminalInfoInteger(TERMINAL_BUILD));
    Print("GOLDBRIDGE >>> AllowSocket parametresi: ", AllowSocket ? "true (TCP etkin)" : "false (TCP devre disi)");
    Print("GOLDBRIDGE >>> TCP Hedef: ", TCP_Host, ":", TCP_Port, "  ReconnectSec=", ReconnectSec);
    Print("GOLDBRIDGE >>> GoldBridgeEA baslatiliyor — Sembol: ", Symbol());

    // İndikatör handles oluştur
    h_atr   = iATR(Symbol(), PERIOD_M5, 14);
    h_rsi   = iRSI(Symbol(), PERIOD_M5, 14, PRICE_CLOSE);

    // Bollinger Bands (tek handle: buffer 0=üst, 1=orta, 2=alt)
    h_bb = iBands(Symbol(), PERIOD_M5, 20, 0, 2.0, PRICE_CLOSE);

    // EMA'lar
    h_ema9  = iMA(Symbol(), PERIOD_M5, 9,  0, MODE_EMA, PRICE_CLOSE);
    h_ema21 = iMA(Symbol(), PERIOD_M5, 21, 0, MODE_EMA, PRICE_CLOSE);
    h_ema50 = iMA(Symbol(), PERIOD_M5, 50, 0, MODE_EMA, PRICE_CLOSE);

    // MACD
    h_macd_main = iMACD(Symbol(), PERIOD_M5, 12, 26, 9, PRICE_CLOSE);

    // Stochastic
    h_stoch_k = iStochastic(Symbol(), PERIOD_M5, 5, 3, 3, MODE_SMA, STO_LOWHIGH);

    // Trade ayarları
    g_trade.SetExpertMagicNumber(202400);
    g_trade.SetDeviationInPoints(30);
    g_trade.SetTypeFilling(ORDER_FILLING_IOC);
    g_trade.LogLevel(LOG_LEVEL_ERRORS);

    // Panel oluştur
    if(ShowStatusPanel) CreateStatusPanel();

    // OnInit'te socket bağlantısı YOK — bağlantı Timer'da denenecek
    Print("GOLDBRIDGE >>> GoldBridgeEA basariyla baslatildi. TCP: ", TCP_Host, ":", TCP_Port,
          " | AllowSocket=", AllowSocket ? "true" : "false");
    Print("GOLDBRIDGE >>> Timer her 250ms'de bir baglantiyi kontrol edecek.");
    Print("GOLDBRIDGE >>> ========== OnInit TAMAMLANDI ==========");

    EventSetMillisecondTimer(250); // Her 250ms'de bir bağlantı/veri kontrolü
    return INIT_SUCCEEDED;
}

//+------------------------------------------------------------------+
//| EA Kapatma                                                        |
//+------------------------------------------------------------------+
void OnDeinit(const int reason)
{
    EventKillTimer();
    if(g_socket != INVALID_HANDLE)
    {
        SocketClose(g_socket);
        g_socket = INVALID_HANDLE;
    }
    DeleteStatusPanel();
    Print("GOLDBRIDGE >>> GoldBridgeEA kapatildi. Sebep kodu: ", reason);
}

//+------------------------------------------------------------------+
//| Her Tick                                                          |
//+------------------------------------------------------------------+
void OnTick()
{
    g_tick_count++;

    if(!g_connected)
    {
        if(!AllowSocket) return;   // AllowSocket=false ise bağlanma
        datetime now = TimeCurrent();
        if(now - g_lastReconnect >= ReconnectSec)
        {
            ConnectToServer();
            g_lastReconnect = now;
        }
        return;
    }

    // Komutları oku (non-blocking)
    ReadCommands();

    // Her tick market verisi gönder
    SendMarketData();

    // Her 10 tick'te hesap + pozisyon bilgisi gönder
    if(g_tick_count % 10 == 0)
    {
        SendAccountData();
        SendPositions();
    }

    // Panel güncelle
    if(ShowStatusPanel && g_tick_count % 5 == 0) UpdateStatusPanel();
}

//+------------------------------------------------------------------+
//| Timer — bağlantı kontrolü                                         |
//+------------------------------------------------------------------+
void OnTimer()
{
    Print("GOLDBRIDGE >>> [OnTimer] Adim 1 — AllowSocket=", AllowSocket ? "true" : "false");
    if(!AllowSocket)
    {
        Print("GOLDBRIDGE >>> [OnTimer] AllowSocket=false — TCP devre disi, baglanti denenmeyecek. Cikiliyor.");
        return;
    }

    Print("GOLDBRIDGE >>> [OnTimer] Adim 2 — Baglanti durumu: g_connected=", g_connected ? "true (bagli)" : "false (bagli degil)");
    if(!g_connected)
    {
        datetime now = TimeCurrent();
        long saniyeFarki = (long)(now - g_lastReconnect);
        Print("GOLDBRIDGE >>> [OnTimer] Adim 3 — Son yeniden baglanti denemesinden bu yana ", saniyeFarki, " saniye gecti (gerekli: ", ReconnectSec, "s)");
        if(saniyeFarki >= ReconnectSec)
        {
            Print("GOLDBRIDGE >>> [OnTimer] Adim 4 — Yeniden baglanti zamani geldi. ConnectToServer() cagrilıyor... (", TCP_Host, ":", TCP_Port, ")");
            ConnectToServer();
            g_lastReconnect = now;
            Print("GOLDBRIDGE >>> [OnTimer] Adim 5 — ConnectToServer() tamamlandi. g_connected=", g_connected ? "true (BAGLANDI)" : "false (BAGLANTI BASARISIZ)");
        }
        else
        {
            Print("GOLDBRIDGE >>> [OnTimer] Henuz bekleme suresi dolmadi (", ReconnectSec - saniyeFarki, "s kaldi). Deneme atlanıyor.");
        }
    }
    else
    {
        Print("GOLDBRIDGE >>> [OnTimer] Zaten bagli durumda, yeniden baglanti gerekmiyor.");
    }
}

//+------------------------------------------------------------------+
//| TCP Bağlantısı (Socket API — WebRequest kullanılmaz)            |
//+------------------------------------------------------------------+
void ConnectToServer()
{
    Print("GOLDBRIDGE >>> [ConnectToServer] ===== Baglanti denemesi basliyor =====");

    // ── Adım 0: AllowSocket kontrol ──────────────────────────────────────
    Print("GOLDBRIDGE >>> [ConnectToServer] Adim 0 — AllowSocket degeri: ", AllowSocket ? "true (TCP etkin)" : "false (TCP devre disi)");
    if(!AllowSocket)
    {
        Print("GOLDBRIDGE >>> [ConnectToServer] AllowSocket=false oldugu icin baglanti atlanıyor.");
        return;
    }

    // ── Adım 1: Mevcut socket temizle ────────────────────────────────────
    Print("GOLDBRIDGE >>> [ConnectToServer] Adim 1/4 — Mevcut socket kontrol ediliyor. g_socket=", g_socket);
    if(g_socket != INVALID_HANDLE)
    {
        Print("GOLDBRIDGE >>> [ConnectToServer] Adim 1/4 — Eski socket mevcut (handle=", g_socket, "), kapatiliyor...");
        SocketClose(g_socket);
        g_socket = INVALID_HANDLE;
        Print("GOLDBRIDGE >>> [ConnectToServer] Adim 1/4 — Eski socket kapatildi.");
    }
    else
    {
        Print("GOLDBRIDGE >>> [ConnectToServer] Adim 1/4 — Temizlenecek eski socket yok (INVALID_HANDLE).");
    }

    // ── Adım 2: SocketCreate ─────────────────────────────────────────────
    ResetLastError();
    Print("GOLDBRIDGE >>> [ConnectToServer] Adim 2/4 — SocketCreate() cagrilıyor...");
    g_socket = SocketCreate();
    int createErr = GetLastError();
    Print("GOLDBRIDGE >>> [ConnectToServer] Adim 2/4 — SocketCreate() sonucu: handle=", g_socket, " | GetLastError()=", createErr);

    if(g_socket == INVALID_HANDLE)
    {
        string createErrDesc;
        if(createErr == 4014)
            createErrDesc = "MT5 socket API desteklenmiyor — Tools > Options > Expert Advisors ayarlarini kontrol et (Allow WebRequest/Socket secenegi kapali olabilir)";
        else if(createErr == 5270)
            createErrDesc = "Socket olusturulamadi (NET_SOCKET_FAILED)";
        else if(createErr == 5271)
            createErrDesc = "Gecersiz socket handle (NET_SOCKET_INVALID_HANDLE)";
        else
            createErrDesc = "Bilinmeyen hata";

        Print("GOLDBRIDGE >>> [ConnectToServer] HATA: SocketCreate() BASARISIZ! Hata kodu: ", createErr, " | Aciklama: ", createErrDesc);
        g_connected = false;
        Print("GOLDBRIDGE >>> [ConnectToServer] ===== Baglanti denemesi BASARISIZ (SocketCreate) =====");
        return;
    }
    Print("GOLDBRIDGE >>> [ConnectToServer] Adim 2/4 — SocketCreate() BASARILI. Handle=", g_socket);

    // ── Adım 3: SocketConnect ─────────────────────────────────────────────
    Print("GOLDBRIDGE >>> [ConnectToServer] Adim 3/4 — SocketConnect() cagrilıyor: ", TCP_Host, ":", TCP_Port, " (timeout=3000ms)");
    ResetLastError();
    bool connectResult = SocketConnect(g_socket, TCP_Host, TCP_Port, 3000);
    int connectErr = GetLastError();
    Print("GOLDBRIDGE >>> [ConnectToServer] Adim 3/4 — SocketConnect() sonucu: ", connectResult ? "true (BASARILI)" : "false (BASARISIZ)", " | GetLastError()=", connectErr);

    if(!connectResult)
    {
        string connectErrDesc;
        if(connectErr == 5272)
            connectErrDesc = "Hedef sunucu kapali veya port yanlis (NET_SOCKET_CONNECT_FAILED)";
        else if(connectErr == 5273)
            connectErrDesc = "Baglanti zaman asimi — sunucu yanit vermedi (NET_SOCKET_TIMEOUT)";
        else if(connectErr == 4014)
            connectErrDesc = "MT5 socket API desteklenmiyor — Tools > Options > Expert Advisors ayarlarini kontrol et";
        else
            connectErrDesc = "Bilinmeyen hata — C# sunucusu calisiyor mu?";

        Print("GOLDBRIDGE >>> [ConnectToServer] HATA: SocketConnect() BASARISIZ! Hata kodu: ", connectErr,
              " | Hedef: ", TCP_Host, ":", TCP_Port,
              " | Aciklama: ", connectErrDesc);
        SocketClose(g_socket);
        g_socket    = INVALID_HANDLE;
        g_connected = false;
        Print("GOLDBRIDGE >>> [ConnectToServer] ===== Baglanti denemesi BASARISIZ (SocketConnect) =====");
        return;
    }

    // ── Adım 4: Bağlantı başarılı ─────────────────────────────────────────
    g_connected = true;
    Print("GOLDBRIDGE >>> [ConnectToServer] Adim 4/4 — BAGLANTI KURULDU! C# uygulamasina baglandi: ", TCP_Host, ":", TCP_Port);
    Print("GOLDBRIDGE >>> ===== BAGLANTI KURULDU ===== (", TCP_Host, ":", TCP_Port, ")");
    if(ShowStatusPanel) UpdateStatusPanel();
    Print("GOLDBRIDGE >>> [ConnectToServer] ===== Baglanti denemesi BASARILI =====");
}

//+------------------------------------------------------------------+
//| Gelen Komutları Oku (TCP paket birleştirme ile)                 |
//+------------------------------------------------------------------+
void ReadCommands()
{
    if(g_socket == INVALID_HANDLE) return;

    uint available = SocketIsReadable(g_socket);
    if(available == 0) return;

    uchar buf[];
    ArrayResize(buf, (int)MathMin(available, BUFFER_SIZE));
    int read = SocketRead(g_socket, buf, (int)MathMin(available, BUFFER_SIZE), 50);

    if(read <= 0)
    {
        g_connected = false;
        Print("GOLDBRIDGE >>> Baglanti kesildi (okuma hatasi). read=", read, " | GetLastError()=", GetLastError());
        return;
    }

    // Gelen veriyi tampona ekle (yarım paket birleştirme)
    g_recv_buffer += CharArrayToString(buf, 0, read);

    // Newline gelene kadar biriktir; tam satırları işle
    while(true)
    {
        int nl = StringFind(g_recv_buffer, "\n");
        if(nl < 0) break;   // Henüz tam satır yok — bir sonraki okumayı bekle

        string line = StringSubstr(g_recv_buffer, 0, nl);
        g_recv_buffer = StringSubstr(g_recv_buffer, nl + 1);

        StringTrimLeft(line);
        StringTrimRight(line);
        if(StringLen(line) > 5) ProcessCommand(line);
    }

    // Taşma koruması: tampon BUFFER_SIZE'ı geçerse temizle
    if(StringLen(g_recv_buffer) > BUFFER_SIZE)
    {
        Print("GOLDBRIDGE >>> UYARI: Alım tamponu taşıyor (", StringLen(g_recv_buffer), " byte), temizleniyor.");
        g_recv_buffer = "";
    }
}

//+------------------------------------------------------------------+
//| Komut İşle                                                        |
//+------------------------------------------------------------------+
void ProcessCommand(string json)
{
    string type = GetJsonString(json, "Type");

    Print("GOLDBRIDGE >>> Komut alindi: ", type, " | JSON: ", json);
    g_lastCommand = type + " @ " + TimeToString(TimeCurrent(), TIME_SECONDS);

    // Alanları Data objesi içinden oku; yoksa üst seviyeye düş (geriye dönük uyumluluk)
    string dataJson = GetNestedJson(json, "Data");
    string src = (StringLen(dataJson) > 2) ? dataJson : json;

    if(type == "BUY")
    {
        double lots = GetJsonDouble(src, "lots");
        double sl   = GetJsonDouble(src, "sl");
        double tp   = GetJsonDouble(src, "tp");
        string cmt  = GetJsonString(src, "comment");
        ExecuteBuy(lots, sl, tp, cmt);
    }
    else if(type == "SELL")
    {
        double lots = GetJsonDouble(src, "lots");
        double sl   = GetJsonDouble(src, "sl");
        double tp   = GetJsonDouble(src, "tp");
        string cmt  = GetJsonString(src, "comment");
        ExecuteSell(lots, sl, tp, cmt);
    }
    else if(type == "CLOSE")
    {
        long ticket = (long)GetJsonDouble(src, "ticket");
        ClosePosition(ticket);
    }
    else if(type == "CLOSE_ALL")
    {
        CloseAllPositions();
    }
    else if(type == "MODIFY")
    {
        long   ticket = (long)GetJsonDouble(src, "ticket");
        double sl     = GetJsonDouble(src, "sl");
        double tp     = GetJsonDouble(src, "tp");
        ModifyPosition(ticket, sl, tp);
    }
}

//+------------------------------------------------------------------+
//| Market Verisi Gönder                                             |
//+------------------------------------------------------------------+
void SendMarketData()
{
    double bid   = SymbolInfoDouble(Symbol(), SYMBOL_BID);
    double ask   = SymbolInfoDouble(Symbol(), SYMBOL_ASK);
    double spread= (ask - bid) / SymbolInfoDouble(Symbol(), SYMBOL_POINT) * 0.1;

    double high  = iHigh(Symbol(), PERIOD_M5, 0);
    double low   = iLow(Symbol(),  PERIOD_M5, 0);
    double open  = iOpen(Symbol(), PERIOD_M5, 0);
    double close = iClose(Symbol(),PERIOD_M5, 0);

    // İndikatör değerleri
    double atr_val  = GetIndicatorValue(h_atr, 0);
    double rsi_val  = GetIndicatorValue(h_rsi, 0);

    double bb_upper = GetIndicatorValueBuf(h_bb, 0, 0);
    double bb_mid   = GetIndicatorValueBuf(h_bb, 1, 0);
    double bb_lower = GetIndicatorValueBuf(h_bb, 2, 0);

    double ema9_v  = GetIndicatorValue(h_ema9,  0);
    double ema21_v = GetIndicatorValue(h_ema21, 0);
    double ema50_v = GetIndicatorValue(h_ema50, 0);

    double macd_main = GetIndicatorValueBuf(h_macd_main, 0, 0);
    double macd_sig  = GetIndicatorValueBuf(h_macd_main, 1, 0);
    double macd_hist = macd_main - macd_sig;

    double stoch_k = GetIndicatorValue(h_stoch_k, 0);
    double stoch_d = GetIndicatorValueBuf(h_stoch_k, 1, 0);

    long ts = (long)TimeCurrent();

    string data = StringFormat(
        "{\"Bid\":%.5f,\"Ask\":%.5f,\"High\":%.5f,\"Low\":%.5f,\"Open\":%.5f,\"Close\":%.5f,"
        "\"Spread\":%.2f,\"Volume\":%.0f,\"ATR\":%.5f,\"RSI\":%.4f,"
        "\"BB_Upper\":%.5f,\"BB_Mid\":%.5f,\"BB_Lower\":%.5f,"
        "\"EMA9\":%.5f,\"EMA21\":%.5f,\"EMA50\":%.5f,"
        "\"MACD_Main\":%.6f,\"MACD_Sig\":%.6f,\"MACD_Hist\":%.6f,"
        "\"Stoch_K\":%.4f,\"Stoch_D\":%.4f,\"TimeStamp\":%I64d}",
        bid, ask, high, low, open, close,
        spread, (double)iVolume(Symbol(), PERIOD_M5, 0),
        atr_val, rsi_val,
        bb_upper, bb_mid, bb_lower,
        ema9_v, ema21_v, ema50_v,
        macd_main, macd_sig, macd_hist,
        stoch_k, stoch_d, ts
    );

    SendPacket("MARKET", data);
}

//+------------------------------------------------------------------+
//| Hesap Verisi Gönder                                              |
//+------------------------------------------------------------------+
void SendAccountData()
{
    string data = StringFormat(
        "{\"Balance\":%.2f,\"Equity\":%.2f,\"Margin\":%.2f,\"FreeMargin\":%.2f,"
        "\"Profit\":%.2f,\"Currency\":\"%s\",\"Server\":\"%s\",\"Login\":%d}",
        AccountInfoDouble(ACCOUNT_BALANCE),
        AccountInfoDouble(ACCOUNT_EQUITY),
        AccountInfoDouble(ACCOUNT_MARGIN),
        AccountInfoDouble(ACCOUNT_MARGIN_FREE),
        AccountInfoDouble(ACCOUNT_PROFIT),
        AccountInfoString(ACCOUNT_CURRENCY),
        AccountInfoString(ACCOUNT_SERVER),
        (int)AccountInfoInteger(ACCOUNT_LOGIN)
    );
    SendPacket("ACCOUNT", data);
}

//+------------------------------------------------------------------+
//| Pozisyonları Gönder                                              |
//+------------------------------------------------------------------+
void SendPositions()
{
    string positions = "[";
    bool first = true;

    for(int i = PositionsTotal() - 1; i >= 0; i--)
    {
        if(!g_pos.SelectByIndex(i)) continue;
        if(g_pos.Symbol() != Symbol()) continue;

        if(!first) positions += ",";
        first = false;

        positions += StringFormat(
            "{\"Ticket\":%I64d,\"Symbol\":\"%s\",\"Direction\":%d,"
            "\"Lots\":%.2f,\"OpenPrice\":%.5f,\"CurPrice\":%.5f,"
            "\"SL\":%.5f,\"TP\":%.5f,\"Profit\":%.2f,"
            "\"OpenTime\":%I64d,\"Comment\":\"%s\"}",
            g_pos.Ticket(), g_pos.Symbol(),
            (g_pos.PositionType() == POSITION_TYPE_BUY ? 0 : 1),
            g_pos.Volume(), g_pos.PriceOpen(), g_pos.PriceCurrent(),
            g_pos.StopLoss(), g_pos.TakeProfit(), g_pos.Profit(),
            (long)g_pos.Time(), g_pos.Comment()
        );
    }

    positions += "]";
    SendPacket("POSITIONS", positions);
}

//+------------------------------------------------------------------+
//| Paket Gönder (JSON, newline terminated)                          |
//+------------------------------------------------------------------+
void SendPacket(string type, string data)
{
    if(!g_connected || g_socket == INVALID_HANDLE) return;

    string json = "{\"Type\":\"" + type + "\",\"Data\":" + data + "}\n";

    uchar buf[];
    StringToCharArray(json, buf, 0, StringLen(json));
    ArrayResize(buf, StringLen(json)); // No null terminator

    if(!SocketSend(g_socket, buf, ArraySize(buf)))
    {
        int err = GetLastError();
        Print("GOLDBRIDGE >>> Gonderme hatasi: ", err, " — Baglanti kesiliyor");
        g_connected = false;
        SocketClose(g_socket);
        g_socket = INVALID_HANDLE;
    }
}

//+------------------------------------------------------------------+
//| İşlem Fonksiyonları                                              |
//+------------------------------------------------------------------+
void ExecuteBuy(double lots, double sl, double tp, string comment)
{
    double price = SymbolInfoDouble(Symbol(), SYMBOL_ASK);
    sl = NormalizeDouble(sl, (int)SymbolInfoInteger(Symbol(), SYMBOL_DIGITS));
    tp = NormalizeDouble(tp, (int)SymbolInfoInteger(Symbol(), SYMBOL_DIGITS));

    if(g_trade.Buy(lots, Symbol(), price, sl, tp, comment))
        Print("GOLDBRIDGE >>> BUY acildi: Lot=", lots, " SL=", sl, " TP=", tp, " Ticket=", g_trade.ResultOrder());
    else
        Print("GOLDBRIDGE >>> BUY hatasi: ", g_trade.ResultRetcodeDescription());
}

void ExecuteSell(double lots, double sl, double tp, string comment)
{
    double price = SymbolInfoDouble(Symbol(), SYMBOL_BID);
    sl = NormalizeDouble(sl, (int)SymbolInfoInteger(Symbol(), SYMBOL_DIGITS));
    tp = NormalizeDouble(tp, (int)SymbolInfoInteger(Symbol(), SYMBOL_DIGITS));

    if(g_trade.Sell(lots, Symbol(), price, sl, tp, comment))
        Print("GOLDBRIDGE >>> SELL acildi: Lot=", lots, " SL=", sl, " TP=", tp, " Ticket=", g_trade.ResultOrder());
    else
        Print("GOLDBRIDGE >>> SELL hatasi: ", g_trade.ResultRetcodeDescription());
}

void ClosePosition(long ticket)
{
    if(g_pos.SelectByTicket(ticket))
    {
        if(g_trade.PositionClose(ticket))
            Print("GOLDBRIDGE >>> Pozisyon kapatildi: Ticket=", ticket);
        else
            Print("GOLDBRIDGE >>> Kapatma hatasi: ", g_trade.ResultRetcodeDescription());
    }
}

void CloseAllPositions()
{
    Print("GOLDBRIDGE >>> Tum pozisyonlar kapatiliyor...");
    for(int i = PositionsTotal() - 1; i >= 0; i--)
    {
        if(g_pos.SelectByIndex(i) && g_pos.Symbol() == Symbol())
            g_trade.PositionClose(g_pos.Ticket());
    }
}

void ModifyPosition(long ticket, double sl, double tp)
{
    sl = NormalizeDouble(sl, (int)SymbolInfoInteger(Symbol(), SYMBOL_DIGITS));
    tp = NormalizeDouble(tp, (int)SymbolInfoInteger(Symbol(), SYMBOL_DIGITS));

    if(g_trade.PositionModify(ticket, sl, tp))
        Print("GOLDBRIDGE >>> Pozisyon guncellendi: Ticket=", ticket, " SL=", sl, " TP=", tp);
    else
        Print("GOLDBRIDGE >>> Guncelleme hatasi: ", g_trade.ResultRetcodeDescription());
}

//+------------------------------------------------------------------+
//| Durum Paneli                                                      |
//+------------------------------------------------------------------+
void CreateStatusPanel()
{
    int x = 10, y = 30;
    int w = 220, h = 110;

    ObjectCreate(0, PNL_BG, OBJ_RECTANGLE_LABEL, 0, 0, 0);
    ObjectSetInteger(0, PNL_BG, OBJPROP_XDISTANCE, x);
    ObjectSetInteger(0, PNL_BG, OBJPROP_YDISTANCE, y);
    ObjectSetInteger(0, PNL_BG, OBJPROP_XSIZE, w);
    ObjectSetInteger(0, PNL_BG, OBJPROP_YSIZE, h);
    ObjectSetInteger(0, PNL_BG, OBJPROP_BGCOLOR, C'20,20,50');
    ObjectSetInteger(0, PNL_BG, OBJPROP_BORDER_COLOR, C'80,80,200');
    ObjectSetInteger(0, PNL_BG, OBJPROP_BORDER_TYPE, BORDER_FLAT);
    ObjectSetInteger(0, PNL_BG, OBJPROP_CORNER, CORNER_LEFT_UPPER);

    CreateLabel(PNL_TITLE, x+8, y+8,  "⚡ GOLD BRIDGE EA", clrGold,  12, true);
    CreateLabel(PNL_STATUS, x+8, y+32, "● Bağlanıyor...",  clrGray,  10, false);
    CreateLabel(PNL_PRICE,  x+8, y+52, "Fiyat: —",        clrWhite, 10, false);
    CreateLabel(PNL_CMD,    x+8, y+72, "Son: —",          clrGray,  9,  false);

    ChartRedraw();
}

void CreateLabel(string name, int x, int y, string text, color clr, int size, bool bold)
{
    ObjectCreate(0, name, OBJ_LABEL, 0, 0, 0);
    ObjectSetInteger(0, name, OBJPROP_XDISTANCE, x);
    ObjectSetInteger(0, name, OBJPROP_YDISTANCE, y);
    ObjectSetString(0,  name, OBJPROP_TEXT, text);
    ObjectSetInteger(0, name, OBJPROP_COLOR, clr);
    ObjectSetInteger(0, name, OBJPROP_FONTSIZE, size);
    ObjectSetString(0,  name, OBJPROP_FONT, bold ? "Arial Bold" : "Arial");
    ObjectSetInteger(0, name, OBJPROP_CORNER, CORNER_LEFT_UPPER);
}

void UpdateStatusPanel()
{
    color statusColor = g_connected ? clrLimeGreen : clrRed;
    string statusText = g_connected ? "● Bağlı — C# Uygulaması" : "● Bağlantı Yok";

    ObjectSetString(0,  PNL_STATUS, OBJPROP_TEXT,  statusText);
    ObjectSetInteger(0, PNL_STATUS, OBJPROP_COLOR, statusColor);

    double bid = SymbolInfoDouble(Symbol(), SYMBOL_BID);
    ObjectSetString(0, PNL_PRICE, OBJPROP_TEXT,
                    StringFormat("Fiyat: %.2f  ATR: %.2f",
                                 bid, GetIndicatorValue(h_atr, 0)));

    ObjectSetString(0, PNL_CMD, OBJPROP_TEXT, "Son komut: " + g_lastCommand);
    ChartRedraw();
}

void DeleteStatusPanel()
{
    ObjectDelete(0, PNL_BG);
    ObjectDelete(0, PNL_TITLE);
    ObjectDelete(0, PNL_STATUS);
    ObjectDelete(0, PNL_PRICE);
    ObjectDelete(0, PNL_CMD);
}

//+------------------------------------------------------------------+
//| Yardımcı: İndikatör Değeri Al                                    |
//+------------------------------------------------------------------+
double GetIndicatorValue(int handle, int shift)
{
    if(handle == INVALID_HANDLE) return 0;
    double buf[];
    ArraySetAsSeries(buf, true);
    if(CopyBuffer(handle, 0, shift, 1, buf) > 0) return buf[0];
    return 0;
}

double GetIndicatorValueBuf(int handle, int bufIndex, int shift)
{
    if(handle == INVALID_HANDLE) return 0;
    double buf[];
    ArraySetAsSeries(buf, true);
    if(CopyBuffer(handle, bufIndex, shift, 1, buf) > 0) return buf[0];
    return 0;
}

//+------------------------------------------------------------------+
//| Yardımcı: JSON'dan iç içe obje içeriğini çek (boşluk toleranslı)|
//| "key":{  veya  "key" : {  veya  "key": {  gibi varyasyonları yakalar |
//+------------------------------------------------------------------+
string GetNestedJson(string json, string key)
{
    string keyPattern = "\"" + key + "\"";
    int keyPos = StringFind(json, keyPattern);
    if(keyPos < 0) return "";

    int i   = keyPos + StringLen(keyPattern);
    int len = StringLen(json);

    // Boşlukları atla
    while(i < len && StringSubstr(json, i, 1) == " ") i++;

    // ':' bekleniyor
    if(i >= len || StringSubstr(json, i, 1) != ":") return "";
    i++;

    // Boşlukları atla
    while(i < len && StringSubstr(json, i, 1) == " ") i++;

    // '{' bekleniyor
    if(i >= len || StringSubstr(json, i, 1) != "{") return "";

    int start = i;
    int depth = 0;
    while(i < len)
    {
        string ch = StringSubstr(json, i, 1);
        if(ch == "{") depth++;
        else if(ch == "}")
        {
            depth--;
            if(depth == 0) return StringSubstr(json, start, i - start + 1);
        }
        i++;
    }
    return "";
}

//+------------------------------------------------------------------+
//| Yardımcı: JSON'dan değer çek — boşluk toleranslı               |
//| "key":"val"  veya  "key" : "val"  veya  "key": "val" desteklenir |
//+------------------------------------------------------------------+
string GetJsonString(string json, string key)
{
    string keyPattern = "\"" + key + "\"";
    int keyPos = StringFind(json, keyPattern);
    if(keyPos < 0) return "";

    int i   = keyPos + StringLen(keyPattern);
    int len = StringLen(json);

    // Boşlukları atla
    while(i < len && StringSubstr(json, i, 1) == " ") i++;

    // ':' bekleniyor
    if(i >= len || StringSubstr(json, i, 1) != ":") return "";
    i++;

    // Boşlukları atla
    while(i < len && StringSubstr(json, i, 1) == " ") i++;

    // '"' bekleniyor
    if(i >= len || StringSubstr(json, i, 1) != "\"") return "";
    i++;

    int start = i;
    int end   = StringFind(json, "\"", start);
    if(end < 0) return "";
    return StringSubstr(json, start, end - start);
}

double GetJsonDouble(string json, string key)
{
    string pattern1 = "\"" + key + "\":";
    int start = StringFind(json, pattern1);
    if(start < 0) return 0;
    start += StringLen(pattern1);

    // Skip quotes if present
    if(StringSubstr(json, start, 1) == "\"") start++;

    // Find end (comma, }, ])
    int end = start;
    while(end < StringLen(json))
    {
        string ch = StringSubstr(json, end, 1);
        if(ch == "," || ch == "}" || ch == "]" || ch == "\"") break;
        end++;
    }
    return StringToDouble(StringSubstr(json, start, end - start));
}
//+------------------------------------------------------------------+

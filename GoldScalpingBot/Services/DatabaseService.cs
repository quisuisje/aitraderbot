using System.IO;
using Dapper;
using GoldScalpingBot.Models;
using Microsoft.Data.Sqlite;

namespace GoldScalpingBot.Services;

public class DatabaseService
{
    private readonly string _connectionString;

    public DatabaseService()
    {
        var dbPath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "trades.db");
        _connectionString = $"Data Source={dbPath}";
        Initialize();
    }

    private void Initialize()
    {
        using var conn = new SqliteConnection(_connectionString);
        conn.Open();
        conn.Execute("""
            CREATE TABLE IF NOT EXISTS TradeHistory (
                Id          INTEGER PRIMARY KEY AUTOINCREMENT,
                Ticket      INTEGER,
                Symbol      TEXT,
                Direction   TEXT,
                Lots        REAL,
                OpenPrice   REAL,
                ClosePrice  REAL,
                StopLoss    REAL,
                TakeProfit  REAL,
                Profit      REAL,
                Commission  REAL,
                Swap        REAL,
                OpenTime    TEXT,
                CloseTime   TEXT,
                CloseReason TEXT,
                Signals     TEXT,
                RiskReward  REAL
            );
            CREATE TABLE IF NOT EXISTS DailyStats (
                Id          INTEGER PRIMARY KEY AUTOINCREMENT,
                Date        TEXT UNIQUE,
                StartBalance REAL,
                EndBalance  REAL,
                Profit      REAL,
                Trades      INTEGER,
                Wins        INTEGER
            );
            CREATE TABLE IF NOT EXISTS EquityCurve (
                Id          INTEGER PRIMARY KEY AUTOINCREMENT,
                Timestamp   TEXT,
                Equity      REAL,
                Balance     REAL
            );
            """);
    }

    public async Task InsertTradeAsync(TradeHistory trade)
    {
        using var conn = new SqliteConnection(_connectionString);
        await conn.ExecuteAsync("""
            INSERT INTO TradeHistory
                (Ticket, Symbol, Direction, Lots, OpenPrice, ClosePrice,
                 StopLoss, TakeProfit, Profit, Commission, Swap,
                 OpenTime, CloseTime, CloseReason, Signals, RiskReward)
            VALUES
                (@Ticket, @Symbol, @Direction, @Lots, @OpenPrice, @ClosePrice,
                 @StopLoss, @TakeProfit, @Profit, @Commission, @Swap,
                 @OpenTime, @CloseTime, @CloseReason, @Signals, @RiskReward)
            """, trade);
    }

    public async Task<List<TradeHistory>> GetTradeHistoryAsync(int limit = 200)
    {
        using var conn = new SqliteConnection(_connectionString);
        var result = await conn.QueryAsync<TradeHistory>(
            "SELECT * FROM TradeHistory ORDER BY CloseTime DESC LIMIT @limit",
            new { limit });
        return result.ToList();
    }

    public async Task<TradingStats> ComputeStatsAsync()
    {
        using var conn = new SqliteConnection(_connectionString);
        var trades = await conn.QueryAsync<TradeHistory>("SELECT * FROM TradeHistory");
        var all    = trades.ToList();

        var stats = new TradingStats
        {
            TotalTrades  = all.Count,
            WinTrades    = all.Count(t => t.Profit > 0),
            LossTrades   = all.Count(t => t.Profit <= 0),
            TotalProfit  = all.Where(t => t.Profit > 0).Sum(t => t.Profit),
            TotalLoss    = all.Where(t => t.Profit <= 0).Sum(t => t.Profit),
            DailyProfit  = all.Where(t => t.CloseTime.Date == DateTime.Today).Sum(t => t.NetProfit),
            WeeklyProfit = all.Where(t => t.CloseTime >= DateTime.Today.AddDays(-7)).Sum(t => t.NetProfit),
            MonthlyProfit= all.Where(t => t.CloseTime >= DateTime.Today.AddDays(-30)).Sum(t => t.NetProfit),
        };

        // Hourly breakdown
        foreach (var t in all)
        {
            var h = t.OpenTime.Hour;
            if (!stats.HourlyPnL.ContainsKey(h)) stats.HourlyPnL[h] = 0;
            stats.HourlyPnL[h] += t.NetProfit;
        }

        // Sharpe ratio (simplified, daily returns)
        if (all.Count > 1)
        {
            var dailyPnL = all.GroupBy(t => t.CloseTime.Date)
                              .Select(g => g.Sum(t => t.NetProfit))
                              .ToList();
            if (dailyPnL.Count > 1)
            {
                var avg  = dailyPnL.Average();
                var std  = Math.Sqrt(dailyPnL.Average(p => Math.Pow(p - avg, 2)));
                stats.SharpeRatio = std != 0 ? avg / std * Math.Sqrt(252) : 0;
            }
        }

        return stats;
    }

    public async Task RecordEquityAsync(double equity, double balance)
    {
        using var conn = new SqliteConnection(_connectionString);
        await conn.ExecuteAsync(
            "INSERT INTO EquityCurve (Timestamp, Equity, Balance) VALUES (@ts, @eq, @bal)",
            new { ts = DateTime.UtcNow.ToString("o"), eq = equity, bal = balance });
    }

    public async Task<List<(DateTime Time, double Equity)>> GetEquityCurveAsync(int days = 30)
    {
        using var conn = new SqliteConnection(_connectionString);
        var rows = await conn.QueryAsync(
            "SELECT Timestamp, Equity FROM EquityCurve WHERE Timestamp >= @from ORDER BY Timestamp",
            new { from = DateTime.UtcNow.AddDays(-days).ToString("o") });
        return rows.Select(r => (DateTime.Parse((string)r.Timestamp), (double)r.Equity)).ToList();
    }
}

namespace GoldScalpingBot.Models;

public class AccountInfo
{
    public double Balance    { get; set; }
    public double Equity     { get; set; }
    public double Margin     { get; set; }
    public double FreeMargin { get; set; }
    public double Profit     { get; set; }
    public string Currency   { get; set; } = "USD";
    public string Server     { get; set; } = "";
    public int    Login      { get; set; }

    public double MarginLevel => Margin > 0 ? (Equity / Margin) * 100 : 0;
}

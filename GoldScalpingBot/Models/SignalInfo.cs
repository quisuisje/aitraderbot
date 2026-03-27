namespace GoldScalpingBot.Models;

public enum SignalDirection { None, Buy, Sell }
public enum SignalStrength  { Weak, Moderate, Strong, VeryStrong }

public class IndicatorSignal
{
    public string          Name      { get; set; } = "";
    public SignalDirection Direction { get; set; }
    public double          Value     { get; set; }
    public string          Description { get; set; } = "";
    public bool            IsActive  => Direction != SignalDirection.None;
}

public class SignalInfo
{
    public SignalDirection      Direction       { get; set; }
    public SignalStrength        Strength        { get; set; }
    public double                StrengthPercent { get; set; }
    public List<IndicatorSignal> Signals         { get; set; } = new();
    public int                   ActiveCount     { get; set; }
    public bool                  IsValid         => ActiveCount >= 3;
    public string                Summary         { get; set; } = "";
    public DateTime              GeneratedAt     { get; set; } = DateTime.UtcNow;

    // Computed risk levels
    public double SuggestedSL  { get; set; }
    public double SuggestedTP  { get; set; }
    public double SuggestedLot { get; set; }
}

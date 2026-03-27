namespace GoldScalpingBot.Indicators;

public class PivotPoints
{
    public double Pivot { get; private set; }
    public double R1    { get; private set; }
    public double R2    { get; private set; }
    public double R3    { get; private set; }
    public double S1    { get; private set; }
    public double S2    { get; private set; }
    public double S3    { get; private set; }
    public bool   IsReady { get; private set; }

    public void Calculate(double prevHigh, double prevLow, double prevClose)
    {
        Pivot   = (prevHigh + prevLow + prevClose) / 3;
        R1      = 2 * Pivot - prevLow;
        R2      = Pivot + (prevHigh - prevLow);
        R3      = R1 + (prevHigh - prevLow);
        S1      = 2 * Pivot - prevHigh;
        S2      = Pivot - (prevHigh - prevLow);
        S3      = S1 - (prevHigh - prevLow);
        IsReady = true;
    }

    public string GetNearestLevel(double price, double tolerance = 3.0)
    {
        var levels = new[] {
            (R3, "R3"), (R2, "R2"), (R1, "R1"),
            (Pivot, "PP"),
            (S1, "S1"), (S2, "S2"), (S3, "S3")
        };

        foreach (var (level, name) in levels)
            if (Math.Abs(price - level) < tolerance) return name;

        return "";
    }

    public bool IsNearPivot(double price, double tolerance = 3.0)
        => !string.IsNullOrEmpty(GetNearestLevel(price, tolerance));
}

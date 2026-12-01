import { useEffect, useRef, useState } from "react";
import { createChart, ColorType, IChartApi, ISeriesApi, Time } from "lightweight-charts";
import { useAppStore, Timeframe, CandleColorScheme } from "../../store/useAppStore";

interface HoveredCandle {
  timeStr: string;
  open: number;
  high: number;
  low: number;
  close: number;
  x: number;
  y: number;
}

function getCandlePalette(scheme: CandleColorScheme) {
  switch (scheme) {
    case "monochrome":
      // Charte Sentinel : bougies monochromes — creuses en hausse, pleines en baisse
      return {
        upColor: "transparent",
        downColor: "#475569",
        borderVisible: true,
        borderUpColor: "#94a3b8",
        borderDownColor: "#475569",
        wickUpColor: "#94a3b8",
        wickDownColor: "#475569",
        lineUpColor: "#94a3b8",
        lineDownColor: "#475569",
      };
    case "blueRed":
      return {
        upColor: "#3b82f6",
        downColor: "#ef4444",
        borderVisible: false,
        borderUpColor: "#3b82f6",
        borderDownColor: "#ef4444",
        wickUpColor: "#3b82f6",
        wickDownColor: "#ef4444",
        lineUpColor: "#3b82f6",
        lineDownColor: "#ef4444",
      };
    case "classic":
    default:
      return {
        upColor: "#22c55e",
        downColor: "#ef4444",
        borderVisible: false,
        borderUpColor: "#22c55e",
        borderDownColor: "#ef4444",
        wickUpColor: "#22c55e",
        wickDownColor: "#ef4444",
        lineUpColor: "#22c55e",
        lineDownColor: "#ef4444",
      };
  }
}

export default function MainChartWidget() {
  const chartContainerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);

  const activeTickerId = useAppStore((state) => state.activeTickerId);
  const tickers = useAppStore((state) => state.tickers);
  const timeframe = useAppStore((state) => state.activeTimeframe);
  const setTimeframe = useAppStore((state) => state.setActiveTimeframe);
  const candles = useAppStore((state) => state.candles);
  const candleScheme = useAppStore((state) => state.settings.appearance.candleScheme);
  const priceDecimals = useAppStore((state) => state.settings.appearance.priceDecimals);

  const [hoveredCandle, setHoveredCandle] = useState<HoveredCandle | null>(null);

  const activeTicker = tickers.find((t) => t.id === activeTickerId) || tickers[0];
  const isSubDollar = (activeTicker?.price ?? 100) < 2;

  const decimals =
    priceDecimals === "2"
      ? 2
      : priceDecimals === "4"
        ? 4
        : isSubDollar
          ? 4
          : 2;

  useEffect(() => {
    if (!chartContainerRef.current || import.meta.env.MODE === "test") return;

    const initialPalette = getCandlePalette(candleScheme);

    const chart = createChart(chartContainerRef.current, {
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#a1a1aa",
        fontFamily: "'Space Grotesk', system-ui, sans-serif",
      },
      grid: {
        vertLines: { color: "rgba(255, 255, 255, 0.04)", style: 1 },
        horzLines: { color: "rgba(255, 255, 255, 0.06)", style: 2 },
      },
      crosshair: {
        mode: 1,
        vertLine: { color: "#71717a", width: 1, style: 0, labelBackgroundColor: "#2563eb" },
        horzLine: { color: "#71717a", width: 1, style: 0, labelBackgroundColor: "#2563eb" },
      },
      leftPriceScale: {
        visible: true,
        borderColor: "#27272a",
        textColor: "#71717a",
      },
      rightPriceScale: {
        visible: false,
      },
      timeScale: {
        borderColor: "#27272a",
        timeVisible: true,
        fixLeftEdge: true,
        fixRightEdge: true,
      },
    });

    const candlestickSeries = chart.addCandlestickSeries({
      upColor: initialPalette.upColor,
      downColor: initialPalette.downColor,
      borderVisible: initialPalette.borderVisible,
      borderUpColor: initialPalette.borderUpColor,
      borderDownColor: initialPalette.borderDownColor,
      wickUpColor: initialPalette.wickUpColor,
      wickDownColor: initialPalette.wickDownColor,
      priceLineVisible: true,
      priceLineSource: 0,
      priceLineWidth: 1,
      priceLineColor: initialPalette.lineUpColor,
      priceLineStyle: 2,
    });

    chart.subscribeCrosshairMove((param) => {
      if (!param.point || !param.time || !seriesRef.current) {
        setHoveredCandle(null);
        return;
      }
      const data = param.seriesData.get(seriesRef.current) as any;
      if (!data || data.open === undefined) {
        setHoveredCandle(null);
        return;
      }
      const date = new Date((param.time as number) * 1000);
      const hours = String(date.getUTCHours()).padStart(2, "0");
      const mins = String(date.getUTCMinutes()).padStart(2, "0");
      setHoveredCandle({
        timeStr: `${hours}:${mins}`,
        open: data.open,
        high: data.high,
        low: data.low,
        close: data.close,
        x: param.point.x,
        y: param.point.y,
      });
    });

    chartRef.current = chart;
    seriesRef.current = candlestickSeries;

    const handleResize = () => {
      if (chartContainerRef.current) {
        chart.applyOptions({ width: chartContainerRef.current.clientWidth });
      }
    };

    const resizeObserver = new ResizeObserver(handleResize);
    resizeObserver.observe(chartContainerRef.current);

    return () => {
      resizeObserver.disconnect();
      chart.remove();
    };
  }, []);

  useEffect(() => {
    if (seriesRef.current && chartRef.current && candles.length > 0) {
      const minMove = decimals === 4 ? 0.0001 : 0.01;
      const palette = getCandlePalette(candleScheme);

      seriesRef.current.applyOptions({
        upColor: palette.upColor,
        downColor: palette.downColor,
        borderVisible: palette.borderVisible,
        borderUpColor: palette.borderUpColor,
        borderDownColor: palette.borderDownColor,
        wickUpColor: palette.wickUpColor,
        wickDownColor: palette.wickDownColor,
        priceFormat: {
          type: "price",
          precision: decimals,
          minMove,
        },
      });

      const formatted = candles.map((c) => ({ ...c, time: c.time as Time }));
      seriesRef.current.setData(formatted);

      const lastCandle = candles[candles.length - 1];
      const isUp = lastCandle.close >= lastCandle.open;
      seriesRef.current.applyOptions({
        priceLineColor: isUp ? palette.lineUpColor : palette.lineDownColor,
      });

      chartRef.current.timeScale().fitContent();
    }
  }, [candles, decimals, candleScheme]);

  const handleOpenTradingView = () => {
    if (!activeTicker) return;
    window.open(
      `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(activeTicker.tradingViewSymbol)}`,
      "_blank",
      "noopener,noreferrer"
    );
  };

  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        backgroundColor: "#18181b",
        border: "1px solid #27272a",
        borderRadius: "12px",
        padding: "24px",
        flex: 1,
        minHeight: "560px",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: "24px" }}>
        <div style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
          <h2 style={{ margin: 0, fontSize: "20px", fontWeight: "bold", color: "#fafafa" }}>
            {activeTicker?.pair || "---"}
          </h2>
          <span style={{ fontSize: "13px", color: "#a1a1aa" }}>{activeTicker?.fullName || ""}</span>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "16px" }}>
          <button
            onClick={handleOpenTradingView}
            style={{
              display: "flex",
              alignItems: "center",
              gap: "8px",
              padding: "8px 16px",
              backgroundColor: "transparent",
              border: "1px solid #27272a",
              borderRadius: "8px",
              color: "#a1a1aa",
              fontSize: "13px",
              fontWeight: "500",
              cursor: "pointer",
              transition: "all 0.2s",
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.color = "#fafafa";
              e.currentTarget.style.backgroundColor = "#27272a";
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.color = "#a1a1aa";
              e.currentTarget.style.backgroundColor = "transparent";
            }}
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
              <polyline points="15 3 21 3 21 9" />
              <line x1="10" y1="14" x2="21" y2="3" />
            </svg>
            Ouvrir dans TradingView
          </button>

          <div style={{ display: "flex", alignItems: "center", backgroundColor: "#09090b", borderRadius: "8px", padding: "4px", border: "1px solid #27272a" }}>
            {(["5M", "15M", "1H", "4H", "1D", "1W"] as Timeframe[]).map((tf) => (
              <button
                key={tf}
                onClick={() => setTimeframe(tf)}
                style={{
                  padding: "6px 12px",
                  fontSize: "12px",
                  fontWeight: "bold",
                  borderRadius: "6px",
                  backgroundColor: timeframe === tf ? "#2563eb" : "transparent",
                  color: timeframe === tf ? "#fafafa" : "#a1a1aa",
                  border: "none",
                  cursor: "pointer",
                  outline: "none",
                  transition: "all 0.2s",
                }}
              >
                {tf}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div style={{ flex: 1, position: "relative", width: "100%", minHeight: "400px" }}>
        <div ref={chartContainerRef} style={{ width: "100%", height: "100%", minHeight: "400px" }} />

        {hoveredCandle && (
          <div
            style={{
              position: "absolute",
              left: `${Math.min(Math.max(hoveredCandle.x + 16, 70), 560)}px`,
              top: `${Math.min(Math.max(hoveredCandle.y - 40, 12), 260)}px`,
              backgroundColor: "#18181b",
              border: "1px solid #3f3f46",
              borderRadius: "10px",
              padding: "10px 14px",
              pointerEvents: "none",
              zIndex: 20,
              fontSize: "12px",
              display: "flex",
              flexDirection: "column",
              gap: "4px",
              minWidth: "140px",
            }}
          >
            <div style={{ color: "#a1a1aa", marginBottom: "2px", fontSize: "11px" }}>{hoveredCandle.timeStr}</div>
            <div style={{ display: "flex", justifyContent: "space-between", gap: "12px" }}>
              <span style={{ color: "#71717a" }}>Ouv. :</span>
              <span style={{ color: "#fafafa", fontFamily: "monospace", fontWeight: 600 }}>${hoveredCandle.open.toFixed(decimals)}</span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", gap: "12px" }}>
              <span style={{ color: "#71717a" }}>Haut :</span>
              <span style={{ color: "#4ade80", fontFamily: "monospace", fontWeight: 600 }}>${hoveredCandle.high.toFixed(decimals)}</span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", gap: "12px" }}>
              <span style={{ color: "#71717a" }}>Bas :</span>
              <span style={{ color: "#ef4444", fontFamily: "monospace", fontWeight: 600 }}>${hoveredCandle.low.toFixed(decimals)}</span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", gap: "12px" }}>
              <span style={{ color: "#71717a" }}>Clôt. :</span>
              <span style={{ color: "#fafafa", fontFamily: "monospace", fontWeight: 600 }}>${hoveredCandle.close.toFixed(decimals)}</span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
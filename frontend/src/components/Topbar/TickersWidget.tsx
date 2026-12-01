import { Fragment } from "react";
import { useAppStore } from "../../store/useAppStore";

export default function TickersWidget() {
  const tickers = useAppStore((state) => state.tickers);
  const preferences = useAppStore((state) => state.preferences);
  const activeTickerId = useAppStore((state) => state.activeTickerId);
  const setActiveTickerId = useAppStore((state) => state.setActiveTickerId);

  if (!preferences) return null;

  const tickersToDisplay = tickers.slice(0, preferences.displayedTickersCount);
  
  // Dès qu'on affiche 4 actifs ou plus, on active le mode compact pour préserver la mise en page
  const isCompact = tickersToDisplay.length >= 4;

  return (
    <div className="flex items-center text-[12px]">
      {tickersToDisplay.map((ticker, index) => {
        const isActive = ticker.id === activeTickerId;
        return (
          <Fragment key={ticker.id}>
            <div
              onClick={() => setActiveTickerId(ticker.id)}
              style={{
                cursor: "pointer",
                padding: isCompact ? "2px 6px" : "4px 8px", // Padding réduit
                borderRadius: "8px",
                backgroundColor: isActive ? "rgba(37, 99, 235, 0.12)" : "transparent",
                border: isActive ? "1px solid rgba(59, 130, 246, 0.35)" : "1px solid transparent",
                transition: "all 0.2s",
                whiteSpace: "nowrap", // <-- INTERDIT le retour à la ligne
              }}
              className={`flex flex-col ${isCompact ? "gap-0" : "gap-1"}`}
            >
              <span style={{ 
                color: isActive ? "#60a5fa" : "#a1a1aa", 
                fontWeight: isActive ? 700 : 500,
                fontSize: isCompact ? "11px" : "12px",
                lineHeight: 1.2
              }}>
                {ticker.pair}
              </span>
              <div 
                style={{ 
                  display: "flex", 
                  alignItems: "baseline", // Garde le texte aligné en bas
                  gap: isCompact ? "6px" : "12px" 
                }}
              >
                <span style={{ 
                  fontFamily: "monospace", 
                  fontSize: isCompact ? "12px" : "14px", // Prix réduit
                  color: "#fafafa", 
                  fontWeight: 600,
                  lineHeight: 1.2
                }}>
                  ${ticker.price.toLocaleString("en-US", { minimumFractionDigits: 2 })}
                </span>
                <span
                  style={{
                    fontFamily: "monospace",
                    fontSize: isCompact ? "11px" : "14px", // Variation réduite
                    fontWeight: "bold",
                    color: ticker.change24h >= 0 ? "#4ade80" : "#f87171",
                    lineHeight: 1.2
                  }}
                >
                  {/* Suppression de l'espace avant le % pour éviter la coupure */}
                  {ticker.change24h >= 0 ? "+" : ""}{ticker.change24h.toString().replace(".", ",")}%
                </span>
              </div>
            </div>
            
            {/* Séparateur ajusté en fonction de l'espacement */}
            {index < tickersToDisplay.length - 1 && (
              <div 
                className={`w-[1px] bg-[#27272a] opacity-50 ${isCompact ? "h-[18px] mx-[6px]" : "h-[24px] mx-[12px]"}`}
              ></div>
            )}
          </Fragment>
        );
      })}
    </div>
  );
}
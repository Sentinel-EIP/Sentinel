import { useAppStore } from "../../store/useAppStore";

interface SettingsWidgetProps {
  isOpen: boolean;
  onToggle: () => void;
}

export default function SettingsWidget({ isOpen, onToggle }: SettingsWidgetProps) {
  const preferences = useAppStore((state) => state.preferences);
  const updatePreferences = useAppStore((state) => state.updatePreferences);

  if (!preferences) return null;
  const displayedCount = preferences.displayedTickersCount;

  return (
    <div style={{ position: "relative", display: "flex", alignItems: "center" }}>
      <button
        onClick={onToggle}
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          width: "44px",
          height: "44px",
          borderRadius: "12px",
          backgroundColor: isOpen ? "#18181b" : "transparent",
          color: isOpen ? "#fafafa" : "#a1a1aa",
          border: isOpen ? "1px solid #3f3f46" : "1px solid transparent",
          cursor: "pointer",
          outline: "none",
          boxSizing: "border-box",
          transition: "all 0.2s",
        }}
        onMouseEnter={(e) => {
          if (!isOpen) {
            e.currentTarget.style.backgroundColor = "#18181b";
            e.currentTarget.style.color = "#fafafa";
          }
        }}
        onMouseLeave={(e) => {
          if (!isOpen) {
            e.currentTarget.style.backgroundColor = "transparent";
            e.currentTarget.style.color = "#a1a1aa";
          }
        }}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <circle cx="12" cy="20" r="2" />
          <path d="M12 14v4" />
          <path d="M12 2v10" />
          <circle cx="18" cy="9" r="2" />
          <path d="M18 2v5" />
          <path d="M18 13v9" />
          <circle cx="6" cy="16" r="2" />
          <path d="M6 2v12" />
          <path d="M6 20v2" />
        </svg>
      </button>

      {isOpen && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 12px)",
            right: "0px",
            width: "280px",
            backgroundColor: "#18181b",
            border: "1px solid #3f3f46",
            borderRadius: "12px",
            zIndex: 100,
            display: "flex",
            flexDirection: "column",
            padding: "20px",
            boxSizing: "border-box",
          }}
        >
          <div style={{ fontWeight: "bold", textTransform: "uppercase", marginBottom: "16px", fontSize: "11px", letterSpacing: "1px", color: "#a1a1aa" }}>
            Actifs Affichés
          </div>
          <div style={{ display: "flex", alignItems: "center", marginBottom: "16px", backgroundColor: "#09090b", borderRadius: "8px", padding: "4px", border: "1px solid #27272a" }}>
            {[1, 2, 3, 4].map((num) => (
              <button
                key={num}
                onClick={() => updatePreferences({ displayedTickersCount: num })}
                style={{
                  flex: 1,
                  padding: "8px 0",
                  fontSize: "13px",
                  fontWeight: "bold",
                  borderRadius: "6px",
                  backgroundColor: num === displayedCount ? "#2563eb" : "transparent",
                  color: num === displayedCount ? "#fafafa" : "#a1a1aa",
                  border: "none",
                  cursor: "pointer",
                  outline: "none",
                  transition: "all 0.2s",
                }}
                onMouseEnter={(e) => {
                  if (num !== displayedCount) e.currentTarget.style.color = "#fafafa";
                }}
                onMouseLeave={(e) => {
                  if (num !== displayedCount) e.currentTarget.style.color = "#a1a1aa";
                }}
              >
                {num}
              </button>
            ))}
          </div>
          <div style={{ fontSize: "12px", color: "#71717a", lineHeight: "1.4" }}>Ordre configurable dans les Paramètres.</div>
        </div>
      )}
    </div>
  );
}
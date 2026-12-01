import { useNavigate } from "react-router-dom";
import { useAppStore, AlertData } from "../../store/useAppStore";

interface NotificationWidgetProps {
  isOpen: boolean;
  onToggle: () => void;
}

export default function NotificationWidget({ isOpen, onToggle }: NotificationWidgetProps) {
  const alerts = useAppStore((state) => state.alerts);
  const minConfidence = useAppStore((state) => state.settings.notifications.minConfidence);
  const pushEnabled = useAppStore((state) => state.settings.notifications.pushEnabled);
  const markAllAlertsAsRead = useAppStore((state) => state.markAllAlertsAsRead);
  const markAlertAsRead = useAppStore((state) => state.markAlertAsRead);
  const setActiveTickerId = useAppStore((state) => state.setActiveTickerId);
  const navigate = useNavigate();

  const qualifiedUnreadCount = pushEnabled
    ? alerts.filter((alert) => !alert.isRead && alert.confidence >= minConfidence).length
    : 0;

  const handleAlertClick = (alert: AlertData) => {
    markAlertAsRead(alert.id);
    setActiveTickerId(alert.assetId);
    onToggle();
    navigate("/dashboard");
  };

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
          transition: "all 0.2s",
        }}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" />
          <path d="M13.73 21a2 2 0 0 1-3.46 0" />
        </svg>

        {qualifiedUnreadCount > 0 && (
          <span
            style={{
              position: "absolute",
              top: "8px",
              right: "8px",
              height: "16px",
              width: "16px",
              borderRadius: "50%",
              backgroundColor: "#f97316",
              color: "#ffffff",
              fontSize: "10px",
              fontWeight: "bold",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            {qualifiedUnreadCount}
          </span>
        )}
      </button>

      {isOpen && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 12px)",
            right: "0px",
            width: "380px",
            backgroundColor: "#18181b",
            border: "1px solid #3f3f46",
            borderRadius: "12px",
            zIndex: 100,
            display: "flex",
            flexDirection: "column",
            overflow: "hidden",
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "16px 20px", borderBottom: "1px solid #27272a" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#a1a1aa" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" />
                <path d="M13.73 21a2 2 0 0 1-3.46 0" />
              </svg>
              <span style={{ fontWeight: 600, fontSize: "15px", color: "#fafafa" }}>Alertes de setup</span>
              <span style={{ fontSize: "11px", color: "#60a5fa", backgroundColor: "rgba(37, 99, 235, 0.14)", padding: "2px 6px", borderRadius: "4px" }}>
                Seuil ≥ {minConfidence}%
              </span>
            </div>
            <span onClick={markAllAlertsAsRead} style={{ fontSize: "12px", color: "#a1a1aa", cursor: "pointer" }}>
              Tout marquer lu
            </span>
          </div>

          <div style={{ display: "flex", flexDirection: "column" }}>
            {alerts.map((alert) => {
              const isBelowThreshold = alert.confidence < minConfidence;
              return (
                <div
                  key={alert.id}
                  onClick={() => handleAlertClick(alert)}
                  style={{
                    display: "flex",
                    gap: "16px",
                    padding: "20px",
                    borderBottom: "1px solid #27272a",
                    cursor: "pointer",
                    opacity: alert.isRead || isBelowThreshold ? 0.55 : 1,
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0, width: "36px", height: "36px", backgroundColor: "#27272a", borderRadius: "50%" }}>
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#a1a1aa" strokeWidth="2">
                      <polyline points="22 7 13.5 15.5 8.5 10.5 2 17" />
                      <polyline points="16 7 22 7 22 13" />
                    </svg>
                  </div>
                  <div style={{ display: "flex", flexDirection: "column", flex: 1 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
                      <span style={{ fontWeight: "bold", fontSize: "14px", color: "#fafafa" }}>{alert.pair}</span>
                      <span
                        style={{
                          padding: "2px 6px",
                          fontSize: "10px",
                          fontWeight: "bold",
                          borderRadius: "4px",
                          backgroundColor: alert.confidence >= 80 ? "rgba(74, 222, 128, 0.15)" : "rgba(249, 115, 22, 0.15)",
                          color: alert.confidence >= 80 ? "#4ade80" : "#f97316",
                        }}
                      >
                        {alert.confidence}%
                      </span>
                      {isBelowThreshold && (
                        <span style={{ fontSize: "10px", color: "#71717a" }}>Masqué (sous seuil)</span>
                      )}
                    </div>
                    <span style={{ fontSize: "13px", marginTop: "8px", color: "#a1a1aa", lineHeight: "1.4" }}>{alert.title}</span>
                    <span style={{ fontSize: "11px", marginTop: "8px", color: "#71717a" }}>{alert.time}</span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
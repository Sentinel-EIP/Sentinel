import { useAppStore } from "../../store/useAppStore";
import MainChartWidget from "./MainChartWidget";
import AIAssistantWidget from "./AIAssistantWidget";
import RiskIndicatorsWidget from "./RiskIndicatorsWidget";
import ActiveAlertsWidget from "./ActiveAlertsWidget";
import SessionVolatilityWidget from "./SessionVolatilityWidget";
import TradingBehaviorWidget from "./TradingBehaviorWidget";
import TradeAssistantWidget from "./TradeAssistantWidget";

export default function DashboardLayout() {
  const compactMode = useAppStore((state) => state.settings.appearance.compactMode);
  const gapSize = compactMode ? '14px' : '24px';

  return (
    <div style={{ display: 'flex', gap: gapSize, width: '100%', height: '100%', boxSizing: 'border-box' }}>
      
      {/* COLONNE GAUCHE (70%) */}
      <div style={{ flex: '1 1 0', minWidth: 0, display: 'flex', flexDirection: 'column', gap: gapSize, overflowY: 'auto', paddingBottom: gapSize }}>
        <MainChartWidget />
        <ActiveAlertsWidget />
        <SessionVolatilityWidget />
      </div>

      {/* COLONNE DROITE (30%) */}
      <div style={{ width: '380px', flexShrink: 0, display: 'flex', flexDirection: 'column', gap: gapSize, overflowY: 'auto', paddingBottom: gapSize }}>
        <AIAssistantWidget />
        <RiskIndicatorsWidget />
        <TradingBehaviorWidget />
        <TradeAssistantWidget />
      </div>

    </div>
  );
}
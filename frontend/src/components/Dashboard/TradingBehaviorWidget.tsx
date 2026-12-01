import { useAppStore } from "../../store/useAppStore";

export default function TradingBehaviorWidget() {
  const data = useAppStore((state) => state.tradingBehavior);
  const riskLimits = useAppStore((state) => state.settings.riskLimits);

  if (!data) return null;

  const isOvertradingTriggered =
    riskLimits.overtradingDetection &&
    data.stats.tradesToday >= riskLimits.maxDailyTrades;

  const tradesStatusLabel =
    data.stats.tradesToday >= riskLimits.maxDailyTrades
      ? `Limite atteinte (${riskLimits.maxDailyTrades} max)`
      : data.stats.tradesStatus;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '24px', flexShrink: 0 }}>
      
      <h3 style={{ margin: '0 0 24px 0', fontSize: '16px', fontWeight: 'bold', color: '#fafafa' }}>Votre comportement de trading</h3>
      
      {/* Alerte Surtrading pilotée par settings.riskLimits */}
      {isOvertradingTriggered && (
        <div style={{ backgroundColor: 'rgba(249, 115, 22, 0.05)', border: '1px solid rgba(249, 115, 22, 0.2)', borderRadius: '10px', padding: '16px', marginBottom: '24px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '8px' }}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#f97316" strokeWidth="2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>
            <span style={{ fontSize: '15px', fontWeight: 'bold', color: '#f97316' }}>{data.overtradingAlert.title}</span>
            <span style={{ backgroundColor: '#f97316', color: '#ffffff', fontSize: '10px', fontWeight: 'bold', padding: '4px 8px', borderRadius: '4px' }}>{data.overtradingAlert.badge}</span>
          </div>
          <p style={{ margin: 0, fontSize: '13px', color: '#e4e4e7', lineHeight: '1.5' }}>
            Vous avez effectué {data.stats.tradesToday} trades aujourd'hui (limite configurée : {riskLimits.maxDailyTrades}). Envisagez une pause pour éviter les décisions émotionnelles.
          </p>
        </div>
      )}

      {/* Exposition au risque */}
      <div style={{ marginBottom: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span style={{ color: '#a1a1aa', fontWeight: 'bold', fontSize: '16px' }}>$</span>
            <span style={{ fontSize: '14px', color: '#fafafa' }}>Exposition au risque</span>
          </div>
          <span style={{ fontSize: '14px', fontWeight: 'bold', color: '#f87171' }}>${data.riskExposure.amountUSD.toLocaleString()}</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div style={{ flex: 1, height: '6px', backgroundColor: '#27272a', borderRadius: '99px', overflow: 'hidden' }}>
            <div style={{ height: '100%', width: `${data.riskExposure.percentage}%`, backgroundColor: '#f87171', borderRadius: '99px' }}></div>
          </div>
          <span style={{ fontSize: '12px', color: '#a1a1aa' }}>{data.riskExposure.percentage}%</span>
        </div>
        <p style={{ margin: '8px 0 0 0', fontSize: '12px', color: '#71717a' }}>
          {data.riskExposure.label} (Plafond perte journalière : {riskLimits.maxDailyLoss}%)
        </p>
      </div>

      {/* Stats (Grille) */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px', marginBottom: '24px' }}>
        <div style={{ backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '10px', padding: '16px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <span style={{ fontSize: '12px', color: '#a1a1aa' }}>Trades aujourd'hui</span>
          <span style={{ fontSize: '20px', fontWeight: 'bold', color: '#fafafa' }}>
            {data.stats.tradesToday} <span style={{ fontSize: '12px', color: '#71717a', fontWeight: 'normal' }}>/ {riskLimits.maxDailyTrades}</span>
          </span>
          <span style={{ fontSize: '12px', fontWeight: 'bold', color: isOvertradingTriggered ? '#f97316' : '#4ade80' }}>
            {tradesStatusLabel}
          </span>
        </div>
        <div style={{ backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '10px', padding: '16px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <span style={{ fontSize: '12px', color: '#a1a1aa' }}>Taux de réussite</span>
          <span style={{ fontSize: '20px', fontWeight: 'bold', color: '#fafafa' }}>{data.stats.winRate}%</span>
          <span style={{ fontSize: '12px', fontWeight: 'bold', color: '#4ade80' }}>{data.stats.winRateStatus}</span>
        </div>
      </div>

      {/* Suggestion Info */}
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: '12px', padding: '16px', backgroundColor: 'rgba(37,99,235,0.1)', border: '1px solid rgba(37,99,235,0.2)', borderRadius: '10px' }}>
         <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#60a5fa" strokeWidth="2" style={{ marginTop: '2px', flexShrink: 0 }}><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>
         <span style={{ fontSize: '13px', lineHeight: '1.5', color: '#60a5fa' }}>{data.suggestion}</span>
      </div>

    </div>
  );
}
import { useAppStore } from "../../store/useAppStore";

export default function RiskIndicatorsWidget() {
  const data = useAppStore((state) => state.riskIndicators);
  const interfaceLevel = useAppStore((state) => state.settings.appearance.interfaceLevel);

  if (!data) return null;

  return (
    <div style={{ 
      display: 'flex', flexDirection: 'column', 
      backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px',
      padding: '24px', flexShrink: 0 
    }}>
      <h3 style={{ margin: '0 0 24px 0', fontSize: '16px', fontWeight: 'bold', color: '#fafafa' }}>Indicateurs de risque</h3>
      
      <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
        
        {/* Volatilité */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#f87171" strokeWidth="2"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>
              <span style={{ fontSize: '13px', color: '#fafafa' }}>Volatilité</span>
            </div>
            <span style={{ fontSize: '12px', fontWeight: 'bold', color: '#fafafa' }}>{data.volatility.label}</span>
          </div>
          <div style={{ height: '6px', width: '100%', backgroundColor: '#27272a', borderRadius: '99px', overflow: 'hidden' }}>
            <div style={{ height: '100%', width: `${data.volatility.value}%`, backgroundColor: '#f87171', borderRadius: '99px' }}></div>
          </div>
          <div style={{ textAlign: 'right', fontSize: '11px', color: '#71717a' }}>{data.volatility.value}%</div>
        </div>

        {/* Sentiment */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#f97316" strokeWidth="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
              <span style={{ fontSize: '13px', color: '#fafafa' }}>Sentiment</span>
            </div>
            <span style={{ fontSize: '12px', fontWeight: 'bold', color: '#fafafa' }}>{data.sentiment.label}</span>
          </div>
          <div style={{ height: '6px', width: '100%', backgroundColor: '#27272a', borderRadius: '99px', overflow: 'hidden' }}>
            <div style={{ height: '100%', width: `${data.sentiment.value}%`, backgroundColor: '#f97316', borderRadius: '99px' }}></div>
          </div>
          <div style={{ textAlign: 'right', fontSize: '11px', color: '#71717a' }}>{data.sentiment.value}%</div>
        </div>

        {/* Force de tendance */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#eab308" strokeWidth="2"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg>
              <span style={{ fontSize: '13px', color: '#fafafa' }}>Force de tendance</span>
            </div>
            <span style={{ fontSize: '12px', fontWeight: 'bold', color: '#fafafa' }}>{data.trendStrength.label}</span>
          </div>
          <div style={{ height: '6px', width: '100%', backgroundColor: '#27272a', borderRadius: '99px', overflow: 'hidden' }}>
            <div style={{ height: '100%', width: `${data.trendStrength.value}%`, backgroundColor: '#eab308', borderRadius: '99px' }}></div>
          </div>
          <div style={{ textAlign: 'right', fontSize: '11px', color: '#71717a' }}>{data.trendStrength.value}%</div>
        </div>

      </div>

      <div style={{ height: '1px', backgroundColor: '#27272a', margin: '24px 0' }}></div>

      {/* Score global */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontSize: '14px', fontWeight: 'bold', color: '#fafafa' }}>Score de risque global</span>
          <span style={{ fontSize: '13px', fontWeight: 'bold', color: '#fafafa' }}>{data.globalScore.label}</span>
        </div>
        <div style={{ height: '10px', width: '100%', backgroundColor: '#27272a', borderRadius: '99px', overflow: 'hidden' }}>
          <div style={{ height: '100%', width: `${data.globalScore.value}%`, backgroundColor: '#f87171', borderRadius: '99px' }}></div>
        </div>
        <div style={{ textAlign: 'right', fontSize: '12px', fontWeight: 'bold', color: '#71717a' }}>{data.globalScore.value}/100</div>

        {interfaceLevel === 'beginner' && (
          <p style={{ margin: '4px 0 0 0', fontSize: '11px', color: '#a1a1aa', lineHeight: 1.4 }}>
            Un score supérieur à 60/100 indique un marché nerveux : réduisez votre effet de levier.
          </p>
        )}
        {interfaceLevel === 'expert' && (
          <div style={{ fontSize: '11px', fontFamily: 'monospace', color: '#71717a' }}>
            ATR/Vol: {data.volatility.value} · SentIdx: {data.sentiment.value} · ADX: {data.trendStrength.value}
          </div>
        )}
      </div>

    </div>
  );
}
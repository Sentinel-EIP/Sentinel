import { useAppStore } from "../../store/useAppStore";

export default function AIAssistantWidget() {
  const data = useAppStore((state) => state.aiAssistant);
  const interfaceLevel = useAppStore((state) => state.settings.appearance.interfaceLevel);
  const aiSensitivity = useAppStore((state) => state.settings.riskLimits.aiRiskSensitivity);

  if (!data) return null;

  const getAnalysisIcon = (type: string) => {
    switch (type) {
      case 'bearish': return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#f87171" strokeWidth="2" style={{ marginTop: '2px', flexShrink: 0 }}><polyline points="22 17 13.5 8.5 8.5 13.5 2 7"/><polyline points="16 17 22 17 22 11"/></svg>;
      case 'bullish': return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#4ade80" strokeWidth="2" style={{ marginTop: '2px', flexShrink: 0 }}><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg>;
      case 'volatility': return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#f97316" strokeWidth="2" style={{ marginTop: '2px', flexShrink: 0 }}><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>;
      case 'support': return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#2563eb" strokeWidth="2" style={{ marginTop: '2px', flexShrink: 0 }}><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>;
      default: return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#a1a1aa" strokeWidth="2" style={{ marginTop: '2px', flexShrink: 0 }}><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>;
    }
  };

  const levelBadge =
    interfaceLevel === 'beginner'
      ? 'Guidé'
      : interfaceLevel === 'expert'
        ? 'Technique'
        : 'Équilibré';

  return (
    <div style={{ 
      display: 'flex', flexDirection: 'column', 
      backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px',
      padding: '24px', flexShrink: 0 
    }}>
      
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '24px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#60a5fa" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 15v5s-2 2-4 0v-5"/><path d="M12 15v5s2 2 4 0v-5"/><circle cx="12" cy="9" r="6"/>
          </svg>
          <h3 style={{ margin: 0, fontSize: '16px', fontWeight: 'bold', color: '#fafafa' }}>Assistant IA de Trading</h3>
        </div>
        <span style={{ padding: '2px 8px', borderRadius: '4px', fontSize: '10px', fontWeight: 'bold', backgroundColor: '#27272a', color: '#60a5fa' }}>
          {levelBadge} · {aiSensitivity}
        </span>
      </div>

      <div style={{ 
        backgroundColor: 'rgba(248, 113, 113, 0.05)', border: '1px solid rgba(248, 113, 113, 0.2)', 
        borderRadius: '10px', padding: '16px', marginBottom: '24px'
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: interfaceLevel === 'expert' ? '0' : '8px' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', width: '32px', height: '32px', backgroundColor: '#f87171', borderRadius: '50%', flexShrink: 0 }}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#ffffff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span style={{ fontSize: '15px', fontWeight: 'bold', color: '#fafafa' }}>{data.tradeStatus.label}</span>
            <span style={{ backgroundColor: '#f87171', color: '#ffffff', fontSize: '10px', fontWeight: 'bold', padding: '2px 8px', borderRadius: '4px' }}>{data.tradeStatus.riskLevel}</span>
          </div>
        </div>
        {interfaceLevel !== 'expert' && (
          <p style={{ margin: '0 0 0 44px', fontSize: '13px', color: '#e4e4e7', lineHeight: '1.5' }}>
            {data.tradeStatus.description}
          </p>
        )}
      </div>

      {interfaceLevel === 'beginner' && (
        <div style={{ backgroundColor: 'rgba(37, 99, 235, 0.08)', border: '1px solid rgba(37, 99, 235, 0.25)', borderRadius: '8px', padding: '12px', marginBottom: '20px', fontSize: '12px', color: '#60a5fa', lineHeight: 1.4 }}>
          💡 <strong>Repère Débutant :</strong> Lorsque le statut est « Trade Déconseillé », protégez votre capital en attendant un retour sur le support identifié.
        </div>
      )}

      <span style={{ fontSize: '13px', color: '#a1a1aa', marginBottom: '16px' }}>Analyse IA</span>
      
      <div style={{ display: 'flex', flexDirection: 'column', gap: interfaceLevel === 'expert' ? '10px' : '16px', marginBottom: '24px' }}>
        {data.analysis.map((item) => (
          <div key={item.id} style={{ display: 'flex', gap: '12px' }}>
            {getAnalysisIcon(item.type)}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
              <span style={{ fontSize: '13px', color: '#fafafa', lineHeight: '1.4' }}>{item.title}</span>
              <span style={{ fontSize: '11px', color: '#71717a' }}>{item.subtitle}</span>
            </div>
          </div>
        ))}
      </div>

      <div style={{ backgroundColor: '#09090b', border: '1px solid #27272a', padding: '16px', borderRadius: '8px', marginBottom: '24px' }}>
        <span style={{ display: 'block', fontSize: '12px', color: '#a1a1aa', marginBottom: '8px' }}>Action suggérée</span>
        <p style={{ margin: 0, fontSize: '13px', color: '#fafafa', lineHeight: '1.5' }}>
          {data.suggestedAction}
        </p>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontSize: '13px', color: '#a1a1aa' }}>Confiance de l'IA</span>
          <span style={{ fontSize: '14px', fontWeight: 'bold', color: '#fafafa' }}>{data.confidenceScore}%</span>
        </div>
        <div style={{ height: '6px', width: '100%', backgroundColor: '#27272a', borderRadius: '99px', overflow: 'hidden' }}>
          <div style={{ height: '100%', width: `${data.confidenceScore}%`, backgroundColor: '#f97316', borderRadius: '99px' }}></div>
        </div>
      </div>

    </div>
  );
}
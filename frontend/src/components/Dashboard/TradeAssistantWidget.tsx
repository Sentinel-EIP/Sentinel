import { useNavigate } from "react-router-dom";
import { useAppStore } from "../../store/useAppStore";

export default function TradeAssistantWidget() {
  const data = useAppStore((state) => state.tradeAssistant);
  const applyPresetToPortfolio = useAppStore((state) => state.applyTradeAssistantToPortfolio);
  const syncCalculatorFromAssistant = useAppStore((state) => state.syncCalculatorFromAssistant);
  const navigate = useNavigate();

  if (!data) return null;

  const handleUseValues = () => {
    applyPresetToPortfolio();
    navigate('/wallet');
  };

  const handleCustomCalculation = () => {
    syncCalculatorFromAssistant();
    navigate('/education');
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '24px', flexShrink: 0 }}>
      <h3 style={{ margin: '0 0 24px 0', fontSize: '16px', fontWeight: 'bold', color: '#fafafa' }}>Assistant de trade</h3>
      
      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginBottom: '16px' }}>
        <span style={{ fontSize: '13px', color: '#a1a1aa' }}>Prix d'entrée</span>
        <div style={{ backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '8px', padding: '16px' }}>
          <div style={{ fontSize: '18px', fontWeight: 'bold', color: '#fafafa', marginBottom: '4px' }}>${data.entryPrice.toLocaleString('en-US', { minimumFractionDigits: 2 })}</div>
          <div style={{ fontSize: '12px', color: '#71717a' }}>Prix actuel du marché</div>
        </div>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginBottom: '16px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between' }}>
          <span style={{ fontSize: '13px', color: '#a1a1aa' }}>Stop-Loss suggéré</span>
          <span style={{ fontSize: '12px', fontWeight: 'bold', color: '#f87171', display: 'flex', alignItems: 'center', gap: '4px' }}><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polyline points="22 17 13.5 8.5 8.5 13.5 2 7"/><polyline points="16 17 22 17 22 11"/></svg>{data.stopLoss.percentage}%</span>
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', backgroundColor: 'rgba(248, 113, 113, 0.05)', border: '1px solid rgba(248, 113, 113, 0.3)', borderRadius: '8px', padding: '16px' }}>
          <div>
            <div style={{ fontSize: '18px', fontWeight: 'bold', color: '#f87171', marginBottom: '4px' }}>${data.stopLoss.price.toLocaleString('en-US', { minimumFractionDigits: 2 })}</div>
            <div style={{ fontSize: '12px', color: '#a1a1aa' }}>{data.stopLoss.label}</div>
          </div>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#f87171" strokeWidth="2"><rect x="4" y="2" width="16" height="20" rx="2" ry="2"/><line x1="8" y1="6" x2="16" y2="6"/><line x1="16" y1="14" x2="16.01" y2="14"/><line x1="12" y1="14" x2="12.01" y2="14"/><line x1="8" y1="14" x2="8.01" y2="14"/><line x1="16" y1="18" x2="16.01" y2="18"/><line x1="12" y1="18" x2="12.01" y2="18"/><line x1="8" y1="18" x2="8.01" y2="18"/></svg>
        </div>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginBottom: '16px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between' }}>
          <span style={{ fontSize: '13px', color: '#a1a1aa' }}>Take-Profit suggéré</span>
          <span style={{ fontSize: '12px', fontWeight: 'bold', color: '#4ade80', display: 'flex', alignItems: 'center', gap: '4px' }}><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/></svg>+{data.takeProfit.percentage}%</span>
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', backgroundColor: 'rgba(74, 222, 128, 0.05)', border: '1px solid rgba(74, 222, 128, 0.3)', borderRadius: '8px', padding: '16px' }}>
          <div>
            <div style={{ fontSize: '18px', fontWeight: 'bold', color: '#4ade80', marginBottom: '4px' }}>${data.takeProfit.price.toLocaleString('en-US', { minimumFractionDigits: 2 })}</div>
            <div style={{ fontSize: '12px', color: '#a1a1aa' }}>{data.takeProfit.label}</div>
          </div>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#4ade80" strokeWidth="2"><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/></svg>
        </div>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '8px', padding: '16px', marginBottom: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontSize: '13px', color: '#a1a1aa' }}>Ratio Risque/Rendement</span>
          <span style={{ fontSize: '14px', fontWeight: 'bold', color: '#4ade80' }}>{data.riskRewardRatio}</span>
        </div>
        <div style={{ display: 'flex', gap: '4px', height: '4px', width: '100%', borderRadius: '99px', overflow: 'hidden', marginTop: '4px' }}>
          <div style={{ flex: data.riskWeight, backgroundColor: '#f87171' }}></div>
          <div style={{ flex: data.rewardWeight, backgroundColor: '#4ade80' }}></div>
        </div>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginBottom: '24px' }}>
        <span style={{ fontSize: '13px', color: '#a1a1aa' }}>Taille de position suggérée</span>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', backgroundColor: 'rgba(37,99,235,0.1)', border: '1px solid rgba(37,99,235,0.3)', borderRadius: '8px', padding: '16px' }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <span style={{ fontSize: '16px', fontWeight: 'bold', color: '#60a5fa' }}>{data.positionSize.amountAsset} {data.positionSize.symbol}</span>
            <span style={{ fontSize: '12px', color: '#a1a1aa' }}>{data.positionSize.label}</span>
          </div>
          <span style={{ fontSize: '14px', color: '#a1a1aa' }}>≈ ${data.positionSize.amountUSD.toLocaleString()}</span>
        </div>
      </div>

      <div style={{ display: 'flex', gap: '12px' }}>
        <button onClick={handleUseValues} style={{ flex: 1, padding: '12px', backgroundColor: 'transparent', border: '1px solid #27272a', borderRadius: '8px', color: '#fafafa', fontSize: '14px', fontWeight: 'bold', cursor: 'pointer' }}>Utiliser les valeurs</button>
        <button onClick={handleCustomCalculation} style={{ flex: 1, padding: '12px', backgroundColor: '#2563eb', border: 'none', borderRadius: '8px', color: '#fafafa', fontSize: '14px', fontWeight: 'bold', cursor: 'pointer' }}>Calcul personnalisé</button>
      </div>
    </div>
  );
}
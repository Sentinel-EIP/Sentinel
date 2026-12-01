import { useNavigate } from 'react-router-dom';
import { useAppStore } from '../../store/useAppStore';

export default function HoldingsWidget() {
  const holdings = useAppStore((state) => state.portfolio?.holdings);
  const setActiveTickerId = useAppStore((state) => state.setActiveTickerId);
  const navigate = useNavigate();

  if (!holdings) return null;

  return (
    <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '20px 24px', borderBottom: '1px solid #27272a' }}>
        <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 'bold', color: '#fafafa' }}>Avoirs</h3>
        <span style={{ fontSize: '12px', color: '#71717a' }}>{holdings.length} actifs</span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1.5fr 1fr 1fr 1fr 1.1fr 1.1fr 1.1fr', padding: '14px 24px', borderBottom: '1px solid #27272a', fontSize: '10px', fontWeight: 'bold', letterSpacing: '1px', color: '#71717a', textTransform: 'uppercase' }}>
        <div>Actif</div>
        <div style={{ textAlign: 'right' }}>Quantité</div>
        <div style={{ textAlign: 'right' }}>Coût moyen</div>
        <div style={{ textAlign: 'right' }}>Prix actuel</div>
        <div style={{ textAlign: 'right' }}>Valeur</div>
        <div style={{ textAlign: 'right' }}>P&L</div>
        <div style={{ textAlign: 'right' }}>Allocation</div>
      </div>

      {holdings.map((item) => {
        const isPos = item.pnlUSD >= 0;
        const valueColor = isPos ? '#4ade80' : '#f87171';
        
        return (
          <div
            key={item.id}
            onClick={() => { setActiveTickerId(item.id); navigate('/dashboard'); }}
            style={{
              display: 'grid', gridTemplateColumns: '1.5fr 1fr 1fr 1fr 1.1fr 1.1fr 1.1fr',
              padding: '16px 24px', alignItems: 'center', borderBottom: '1px solid #27272a',
              cursor: 'pointer', transition: 'background-color 0.2s'
            }}
            onMouseEnter={(e) => e.currentTarget.style.backgroundColor = 'rgba(255, 255, 255, 0.02)'}
            onMouseLeave={(e) => e.currentTarget.style.backgroundColor = 'transparent'}
          >
            {/* Asset */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <div style={{
                width: '32px', height: '32px', borderRadius: '50%',
                backgroundColor: `${item.color}22`, border: `1px solid ${item.color}66`,
                color: '#fafafa', fontSize: '11px', fontWeight: 'bold',
                display: 'flex', alignItems: 'center', justifyContent: 'center'
              }}>
                {item.symbol.substring(0, 2)}
              </div>
              <div style={{ display: 'flex', flexDirection: 'column' }}>
                <span style={{ fontSize: '14px', fontWeight: 'bold', color: '#fafafa' }}>{item.symbol}</span>
                <span style={{ fontSize: '12px', color: '#71717a' }}>{item.name}</span>
              </div>
            </div>

            {/* Quantité */}
            <div style={{ textAlign: 'right', fontSize: '13px', color: '#fafafa', fontFamily: 'monospace' }}>{item.quantity}</div>

            {/* Coût moyen */}
            <div style={{ textAlign: 'right', fontSize: '13px', color: '#a1a1aa', fontFamily: 'monospace' }}>${item.avgCost.toLocaleString('fr-FR')}</div>

            {/* Prix actuel */}
            <div style={{ textAlign: 'right', fontSize: '13px', fontWeight: 600, color: '#fafafa', fontFamily: 'monospace' }}>
              ${item.currentPrice.toLocaleString('en-US', { minimumFractionDigits: 2 })}
            </div>

            {/* Valeur */}
            <div style={{ textAlign: 'right', fontSize: '13px', fontWeight: 'bold', color: '#fafafa', fontFamily: 'monospace' }}>
              ${item.valueUSD.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </div>

            {/* P&L */}
            <div style={{ textAlign: 'right', display: 'flex', flexDirection: 'column', gap: '2px' }}>
              <span style={{ fontSize: '13px', fontWeight: 'bold', fontFamily: 'monospace', color: valueColor }}>
                {isPos ? `+$${item.pnlUSD.toLocaleString('en-US', { minimumFractionDigits: 2 })}` : `-$${Math.abs(item.pnlUSD).toLocaleString('en-US', { minimumFractionDigits: 2 })}`}
              </span>
              <span style={{ fontSize: '11px', color: valueColor }}>
                {isPos ? '+' : ''}{item.pnlPercent.toFixed(2)}%
              </span>
            </div>

            {/* Allocation */}
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: '10px' }}>
              <div style={{ width: '54px', height: '5px', backgroundColor: '#27272a', borderRadius: '99px', overflow: 'hidden' }}>
                <div style={{ width: `${item.allocationPercent}%`, height: '100%', backgroundColor: item.color, borderRadius: '99px' }} />
              </div>
              <span style={{ fontSize: '12px', color: '#a1a1aa', fontFamily: 'monospace', width: '38px', textAlign: 'right' }}>
                {item.allocationPercent.toFixed(1)}%
              </span>
            </div>
          </div>
        );
      })}
    </div>
  );
}
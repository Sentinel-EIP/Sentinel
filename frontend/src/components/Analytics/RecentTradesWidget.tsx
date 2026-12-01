import { useNavigate } from 'react-router-dom';
import { useAppStore } from '../../store/useAppStore';

export default function RecentTradesWidget() {
  const recentTrades = useAppStore((state) => state.analytics?.recentTrades);
  const setActiveTickerId = useAppStore((state) => state.setActiveTickerId);
  const navigate = useNavigate();

  if (!recentTrades) return null;

  return (
    <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '20px 24px', borderBottom: '1px solid #27272a' }}>
        <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 'bold', color: '#fafafa' }}>Trades récents</h3>
        <span style={{ fontSize: '12px', color: '#71717a' }}>{recentTrades.length} derniers trades</span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1.2fr 1fr 1fr 1fr 1fr 1fr 1fr 0.8fr', padding: '14px 24px', borderBottom: '1px solid #27272a', fontSize: '10px', fontWeight: 'bold', letterSpacing: '1px', color: '#71717a', textTransform: 'uppercase' }}>
        <div>Actif</div>
        <div>Type</div>
        <div style={{ textAlign: 'right' }}>Entrée</div>
        <div style={{ textAlign: 'right' }}>Sortie</div>
        <div style={{ textAlign: 'right' }}>Taille</div>
        <div style={{ textAlign: 'right' }}>P&L</div>
        <div style={{ textAlign: 'right' }}>Date</div>
        <div style={{ textAlign: 'right' }}>Statut</div>
      </div>

      {recentTrades.map((trade) => (
        <div
          key={trade.id}
          onClick={() => { setActiveTickerId(trade.assetId); navigate('/dashboard'); }}
          style={{
            display: 'grid', gridTemplateColumns: '1.2fr 1fr 1fr 1fr 1fr 1fr 1fr 0.8fr',
            padding: '16px 24px', alignItems: 'center', borderBottom: '1px solid #27272a',
            cursor: 'pointer', transition: 'background-color 0.2s'
          }}
          onMouseEnter={(e) => e.currentTarget.style.backgroundColor = 'rgba(255, 255, 255, 0.02)'}
          onMouseLeave={(e) => e.currentTarget.style.backgroundColor = 'transparent'}
        >
          <div style={{ fontSize: '13px', fontWeight: 'bold', color: '#fafafa' }}>{trade.pair}</div>
          <div>
            <span style={{
              padding: '3px 8px', fontSize: '11px', fontWeight: 'bold', borderRadius: '4px',
              backgroundColor: trade.type === 'Long' ? 'rgba(74, 222, 128, 0.12)' : 'rgba(248, 113, 113, 0.12)',
              color: trade.type === 'Long' ? '#4ade80' : '#f87171'
            }}>
              {trade.type}
            </span>
          </div>
          <div style={{ textAlign: 'right', fontSize: '13px', color: '#e4e4e7', fontFamily: 'monospace' }}>{trade.entry}</div>
          <div style={{ textAlign: 'right', fontSize: '13px', color: '#e4e4e7', fontFamily: 'monospace' }}>{trade.exit}</div>
          <div style={{ textAlign: 'right', fontSize: '13px', color: '#a1a1aa' }}>{trade.size}</div>
          <div style={{ textAlign: 'right', fontSize: '13px', fontWeight: 'bold', fontFamily: 'monospace', color: trade.pnl >= 0 ? '#4ade80' : '#f87171' }}>
            {trade.pnl >= 0 ? `+$${trade.pnl.toFixed(2)}` : `$-${Math.abs(trade.pnl).toFixed(2)}`}
          </div>
          <div style={{ textAlign: 'right', fontSize: '13px', color: '#71717a' }}>{trade.date}</div>
          <div style={{ textAlign: 'right' }}>
            <span style={{
              padding: '3px 8px', fontSize: '11px', fontWeight: '500', borderRadius: '4px',
              backgroundColor: trade.status === 'ouvert' ? 'rgba(37, 99, 235, 0.2)' : '#27272a',
              color: trade.status === 'ouvert' ? '#60a5fa' : '#a1a1aa'
            }}>
              {trade.status}
            </span>
          </div>
        </div>
      ))}
    </div>
  );
}
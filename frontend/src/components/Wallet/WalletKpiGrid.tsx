import { useAppStore } from '../../store/useAppStore';

export default function WalletKpiGrid() {
  const portfolio = useAppStore((state) => state.portfolio);
  if (!portfolio) return null;

  const { summary, openPositions, holdings } = portfolio;
  const isTotalPos = summary.totalPnlUSD >= 0;
  const is24hPos = summary.change24hUSD >= 0;

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px' }}>
      {/* Valeur totale */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '20px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
        <span style={{ fontSize: '12px', color: '#a1a1aa' }}>Valeur totale</span>
        <div style={{ fontSize: '24px', fontWeight: 'bold', color: '#fafafa' }}>
          ${summary.totalValueUSD.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
        </div>
        <div style={{ fontSize: '12px', fontWeight: 'bold', color: isTotalPos ? '#4ade80' : '#f87171' }}>
          {isTotalPos ? '+' : ''}${summary.totalPnlUSD.toLocaleString('en-US', { minimumFractionDigits: 2 })} ({isTotalPos ? '+' : ''}{summary.totalPnlPercent}%)
        </div>
      </div>

      {/* Variation 24h */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '20px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
        <span style={{ fontSize: '12px', color: '#a1a1aa' }}>Variation 24h</span>
        <div style={{ fontSize: '24px', fontWeight: 'bold', color: is24hPos ? '#4ade80' : '#f87171' }}>
          {is24hPos ? '+' : ''}${summary.change24hUSD.toLocaleString('en-US')}
        </div>
        <div style={{ fontSize: '12px', fontWeight: 'bold', color: is24hPos ? '#4ade80' : '#f87171' }}>
          {is24hPos ? '+' : ''}{summary.change24hPercent}% aujourd'hui
        </div>
      </div>

      {/* Positions ouvertes */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '20px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
        <span style={{ fontSize: '12px', color: '#a1a1aa' }}>Positions ouvertes</span>
        <div style={{ fontSize: '24px', fontWeight: 'bold', color: '#fafafa' }}>{openPositions.length}</div>
        <div style={{ fontSize: '12px', color: '#71717a' }}>Trades actifs</div>
      </div>

      {/* Actifs */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '20px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
        <span style={{ fontSize: '12px', color: '#a1a1aa' }}>Actifs</span>
        <div style={{ fontSize: '24px', fontWeight: 'bold', color: '#fafafa' }}>{holdings.length}</div>
        <div style={{ fontSize: '12px', color: '#71717a' }}>En portefeuille</div>
      </div>
    </div>
  );
}
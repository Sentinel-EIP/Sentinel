import { useNavigate } from 'react-router-dom';
import { useAppStore, AISignalItem } from '../../store/useAppStore';

export default function SignalsListWidget() {
  const signals = useAppStore((state) => state.aiSignals?.items ?? []);
  const statusFilter = useAppStore((state) => state.signalStatusFilter);
  const typeFilter = useAppStore((state) => state.signalTypeFilter);
  const interfaceLevel = useAppStore((state) => state.settings.appearance.interfaceLevel);
  const minConfidence = useAppStore((state) => state.settings.notifications.minConfidence);
  const setActiveTickerId = useAppStore((state) => state.setActiveTickerId);
  const navigate = useNavigate();

  const filtered = signals.filter((sig) => {
    const matchStatus =
      statusFilter === 'all' ||
      (statusFilter === 'active' && sig.isActiveGroup) ||
      (statusFilter === 'closed' && !sig.isActiveGroup);
    const matchType = typeFilter === 'all' || sig.action === typeFilter;
    return matchStatus && matchType;
  });

  const getActionBadgeStyle = (action: AISignalItem['action']) => {
    if (action === 'ACHAT') return { bg: 'rgba(34, 197, 94, 0.12)', border: 'rgba(34, 197, 94, 0.3)', color: '#4ade80' };
    if (action === 'VENTE') return { bg: 'rgba(239, 68, 68, 0.12)', border: 'rgba(239, 68, 68, 0.3)', color: '#f87171' };
    return { bg: 'rgba(161, 161, 170, 0.12)', border: 'rgba(161, 161, 170, 0.25)', color: '#a1a1aa' };
  };

  const getStatusBadgeStyle = (statusType: AISignalItem['statusType']) => {
    switch (statusType) {
      case 'active': return { bg: 'rgba(37, 99, 235, 0.16)', color: '#60a5fa' };
      case 'triggered': return { bg: 'rgba(234, 179, 8, 0.16)', color: '#eab308' };
      case 'tp_hit': return { bg: 'rgba(34, 197, 94, 0.16)', color: '#4ade80' };
      case 'sl_hit': return { bg: 'rgba(239, 68, 68, 0.16)', color: '#f87171' };
      default: return { bg: '#27272a', color: '#a1a1aa' };
    }
  };

  const getStrengthColor = (strength: AISignalItem['strength']) => {
    if (strength === 'Fort') return '#4ade80';
    if (strength === 'Modéré') return '#eab308';
    return '#a1a1aa';
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      {filtered.map((sig) => {
        const actionStyle = getActionBadgeStyle(sig.action);
        const statusStyle = getStatusBadgeStyle(sig.statusType);
        const barColor = sig.confidence >= 75 ? '#22c55e' : sig.confidence >= 60 ? '#eab308' : '#71717a';
        const isBelowThreshold = sig.confidence < minConfidence;

        return (
          <div
            key={sig.id}
            onClick={() => { setActiveTickerId(sig.assetId); navigate('/dashboard'); }}
            style={{
              backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px',
              padding: '20px 24px', display: 'flex', flexDirection: 'column', gap: '16px',
              cursor: 'pointer', transition: 'border-color 0.2s',
              opacity: isBelowThreshold ? 0.72 : 1,
            }}
            onMouseEnter={(e) => e.currentTarget.style.borderColor = '#3f3f46'}
            onMouseLeave={(e) => e.currentTarget.style.borderColor = '#27272a'}
          >
            {/* Ligne supérieure */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '24px' }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <span style={{
                    display: 'inline-flex', alignItems: 'center', gap: '6px',
                    padding: '4px 10px', borderRadius: '6px', fontSize: '11px', fontWeight: 'bold',
                    backgroundColor: actionStyle.bg, border: `1px solid ${actionStyle.border}`, color: actionStyle.color
                  }}>
                    {sig.action === 'ACHAT' && '↗'}
                    {sig.action === 'VENTE' && '↘'}
                    {sig.action === 'ATTENTE' && '◷'}
                    {sig.action}
                  </span>

                  <span style={{ fontSize: '15px', fontWeight: 'bold', color: '#fafafa' }}>{sig.pair}</span>

                  <span style={{ padding: '2px 8px', borderRadius: '4px', fontSize: '11px', backgroundColor: '#27272a', color: '#a1a1aa', fontWeight: 600 }}>
                    {sig.timeframe}
                  </span>

                  <span style={{ padding: '2px 8px', borderRadius: '4px', fontSize: '11px', backgroundColor: statusStyle.bg, color: statusStyle.color, fontWeight: 600 }}>
                    {sig.statusLabel}
                  </span>
                </div>

                {interfaceLevel !== 'expert' && (
                  <p style={{ margin: 0, fontSize: '13px', color: '#a1a1aa', lineHeight: 1.5 }}>{sig.description}</p>
                )}

                {interfaceLevel === 'beginner' && (
                  <span style={{ fontSize: '11px', color: '#60a5fa' }}>
                    Guide : Ce signal {sig.action} propose un ratio Risque/Rendement de {sig.riskReward} avec un stop à {sig.stop}.
                  </span>
                )}
              </div>

              {/* Prix Entrée / Stop / Cible / P&L */}
              <div style={{ display: 'flex', alignItems: 'center', gap: '24px', flexShrink: 0 }}>
                <div style={{ textAlign: 'right' }}>
                  <div style={{ fontSize: '11px', color: '#71717a', marginBottom: '2px' }}>Entrée</div>
                  <div style={{ fontSize: '13px', fontWeight: 'bold', color: '#fafafa', fontFamily: 'monospace' }}>{sig.entry}</div>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <div style={{ fontSize: '11px', color: '#71717a', marginBottom: '2px' }}>Stop</div>
                  <div style={{ fontSize: '13px', fontWeight: 'bold', color: '#f87171', fontFamily: 'monospace' }}>{sig.stop}</div>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <div style={{ fontSize: '11px', color: '#71717a', marginBottom: '2px' }}>Cible</div>
                  <div style={{ fontSize: '13px', fontWeight: 'bold', color: '#4ade80', fontFamily: 'monospace' }}>{sig.target}</div>
                </div>

                {sig.pnl !== undefined && (
                  <div style={{ textAlign: 'right', paddingLeft: '16px', borderLeft: '1px solid #27272a' }}>
                    <div style={{ fontSize: '11px', color: '#71717a', marginBottom: '2px' }}>P&L</div>
                    <div style={{ fontSize: '13px', fontWeight: 'bold', color: sig.pnl >= 0 ? '#4ade80' : '#f87171', fontFamily: 'monospace' }}>
                      {sig.pnl >= 0 ? `+$${sig.pnl}` : `-$${Math.abs(sig.pnl)}`}
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Ligne inférieure : Confiance, Force, R/R, Temps */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingTop: '12px', borderTop: '1px solid #27272a', fontSize: '12px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '20px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <span style={{ color: '#71717a' }}>Confiance</span>
                  <div style={{ width: '64px', height: '5px', backgroundColor: '#27272a', borderRadius: '99px', overflow: 'hidden' }}>
                    <div style={{ width: `${sig.confidence}%`, height: '100%', backgroundColor: barColor, borderRadius: '99px' }} />
                  </div>
                  <span style={{ color: '#fafafa', fontWeight: 'bold' }}>{sig.confidence}%</span>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <span style={{ color: '#71717a' }}>Force:</span>
                  <span style={{ fontWeight: 'bold', color: getStrengthColor(sig.strength) }}>{sig.strength}</span>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <span style={{ color: '#71717a' }}>R/R:</span>
                  <span style={{ fontWeight: 'bold', color: '#fafafa', fontFamily: 'monospace' }}>{sig.riskReward}</span>
                </div>
              </div>

              <span style={{ color: '#71717a', fontSize: '11px' }}>{sig.timeAgo}</span>
            </div>
          </div>
        );
      })}
    </div>
  );
}
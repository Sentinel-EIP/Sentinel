import React from 'react';
import { useAppStore } from '../../store/useAppStore';

const calcInputStyle: React.CSSProperties = {
  width: '100%',
  boxSizing: 'border-box',
  padding: '12px 14px',
  backgroundColor: '#09090b',
  border: '1px solid #27272a',
  borderRadius: '8px',
  color: '#fafafa',
  fontSize: '14px',
  fontFamily: 'monospace',
  outline: 'none',
};

export default function PositionCalculatorWidget() {
  const calc = useAppStore((state) => state.education?.calculator);
  const updateCalculator = useAppStore((state) => state.updatePositionCalculator);

  if (!calc) return null;

  const maxRiskUSD = (calc.accountCapital * calc.riskPercent) / 100;
  const slDistanceUSD = Math.abs(calc.entryPrice - calc.stopLossPrice);
  const slDistancePct = calc.entryPrice > 0 ? (slDistanceUSD / calc.entryPrice) * 100 : 0;
  const positionUnits = slDistanceUSD > 0 ? maxRiskUSD / slDistanceUSD : 0;
  const positionValueUSD = positionUnits * calc.entryPrice;

  return (
    <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '24px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#3b82f6" strokeWidth="2"><rect x="4" y="2" width="16" height="20" rx="2"/><line x1="8" y1="6" x2="16" y2="6"/><line x1="16" y1="14" x2="16.01" y2="14"/><line x1="12" y1="14" x2="12.01" y2="14"/><line x1="8" y1="14" x2="8.01" y2="14"/><line x1="16" y1="18" x2="16.01" y2="18"/><line x1="12" y1="18" x2="12.01" y2="18"/><line x1="8" y1="18" x2="8.01" y2="18"/></svg>
        <h3 style={{ margin: 0, fontSize: '16px', fontWeight: 'bold', color: '#fafafa' }}>Calculateur de taille de position</h3>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '24px', alignItems: 'start' }}>
        {/* Formulaire gauche */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
          <label style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '12px', color: '#a1a1aa' }}>
            Capital du compte ($)
            <input
              type="number"
              value={calc.accountCapital}
              onChange={(e) => updateCalculator({ accountCapital: Math.max(0, Number(e.target.value)) })}
              style={calcInputStyle}
            />
          </label>

          <label style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '12px', color: '#a1a1aa' }}>
            Risque par trade (%)
            <input
              type="number"
              step="0.1"
              value={calc.riskPercent}
              onChange={(e) => updateCalculator({ riskPercent: Math.max(0.1, Number(e.target.value)) })}
              style={calcInputStyle}
            />
          </label>

          <label style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '12px', color: '#a1a1aa' }}>
            Prix d'entrée ($)
            <input
              type="number"
              step="any"
              value={calc.entryPrice}
              onChange={(e) => updateCalculator({ entryPrice: Math.max(0.0001, Number(e.target.value)) })}
              style={calcInputStyle}
            />
          </label>

          <label style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '12px', color: '#a1a1aa' }}>
            Prix du Stop Loss ($)
            <input
              type="number"
              step="any"
              value={calc.stopLossPrice}
              onChange={(e) => updateCalculator({ stopLossPrice: Math.max(0.0001, Number(e.target.value)) })}
              style={calcInputStyle}
            />
          </label>
        </div>

        {/* Résultats droite */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
          <span style={{ fontSize: '11px', fontWeight: 'bold', letterSpacing: '1px', color: '#71717a', textTransform: 'uppercase' }}>Résultats</span>

          <div style={{ backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '10px', padding: '20px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '13px', color: '#a1a1aa' }}>Risque max ($)</span>
              <span style={{ fontSize: '14px', fontWeight: 'bold', color: '#f87171', fontFamily: 'monospace' }}>
                ${maxRiskUSD.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </span>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '13px', color: '#a1a1aa' }}>Distance du SL</span>
              <span style={{ fontSize: '14px', fontWeight: 'bold', color: '#f59e0b', fontFamily: 'monospace' }}>
                ${slDistanceUSD.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ({slDistancePct.toFixed(2)}%)
              </span>
            </div>

            <div style={{ height: '1px', backgroundColor: '#27272a' }} />

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '13px', color: '#a1a1aa' }}>Taille de position</span>
              <span style={{ fontSize: '16px', fontWeight: 'bold', color: '#3b82f6', fontFamily: 'monospace' }}>
                {positionUnits.toFixed(6)} units
              </span>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '13px', color: '#a1a1aa' }}>Valeur de la position</span>
              <span style={{ fontSize: '15px', fontWeight: 'bold', color: '#fafafa', fontFamily: 'monospace' }}>
                ${positionValueUSD.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </span>
            </div>
          </div>

          <div style={{ backgroundColor: 'rgba(37, 99, 235, 0.08)', border: '1px solid rgba(37, 99, 235, 0.25)', borderRadius: '10px', padding: '14px 16px', fontSize: '12px', color: '#60a5fa', lineHeight: 1.5 }}>
            Avec un risque de {calc.riskPercent}% et ce stop loss, vous pouvez acheter {positionUnits.toFixed(6)} unités. Si le SL est touché, vous perdez {maxRiskUSD.toFixed(2)} $ — soit exactement {calc.riskPercent}% de votre capital.
          </div>
        </div>
      </div>
    </div>
  );
}
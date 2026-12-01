import React, { useState } from 'react';
import { useAppStore } from '../../store/useAppStore';

interface AddPositionModalProps {
  isOpen: boolean;
  onClose: () => void;
}

const inputStyle: React.CSSProperties = {
  width: '100%',
  minWidth: 0,
  boxSizing: 'border-box',
  padding: '10px 12px',
  borderRadius: '8px',
  backgroundColor: '#09090b',
  border: '1px solid #27272a',
  color: '#fafafa',
  fontSize: '13px',
  outline: 'none',
};

export default function AddPositionModal({ isOpen, onClose }: AddPositionModalProps) {
  const tickers = useAppStore((state) => state.tickers);
  const addPosition = useAppStore((state) => state.addPortfolioPosition);

  const [assetId, setAssetId] = useState('btc');
  const [side, setSide] = useState<'Long' | 'Short'>('Long');
  const [investedUSD, setInvestedUSD] = useState('10000'); // Nouveau champ
  const [entryPrice, setEntryPrice] = useState('67000');
  const [stopLoss, setStopLoss] = useState('65000');
  const [takeProfit, setTakeProfit] = useState('71000');

  if (!isOpen) return null;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const ticker = tickers.find((t) => t.id === assetId) ?? tickers[0];
    addPosition({
      assetId: ticker.id,
      pair: ticker.pair,
      side,
      investedUSD: Number(investedUSD),
      entryPrice: Number(entryPrice),
      stopLoss: Number(stopLoss),
      takeProfit: Number(takeProfit),
    });
    onClose();
  };

  return (
    <div style={{ position: 'fixed', inset: 0, backgroundColor: 'rgba(0,0,0,0.75)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 200 }}>
      <form
        onSubmit={handleSubmit}
        style={{
          backgroundColor: '#18181b',
          border: '1px solid #27272a',
          borderRadius: '16px',
          padding: '24px',
          width: '400px',
          maxWidth: '92vw',
          boxSizing: 'border-box',
          display: 'flex',
          flexDirection: 'column',
          gap: '16px',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h3 style={{ margin: 0, fontSize: '16px', fontWeight: 'bold', color: '#fafafa' }}>Ajouter une position</h3>
          <button type="button" onClick={onClose} style={{ background: 'transparent', border: 'none', color: '#a1a1aa', fontSize: '18px', cursor: 'pointer' }}>×</button>
        </div>

        <label style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '12px', color: '#a1a1aa', minWidth: 0 }}>
          Actif
          <select
            value={assetId}
            onChange={(e) => {
              const t = tickers.find((tk) => tk.id === e.target.value);
              setAssetId(e.target.value);
              if (t) {
                setEntryPrice(String(t.price));
                setStopLoss(String(Number((t.price * 0.96).toFixed(2))));
                setTakeProfit(String(Number((t.price * 1.06).toFixed(2))));
              }
            }}
            style={inputStyle}
          >
            {tickers.map((t) => <option key={t.id} value={t.id}>{t.pair}</option>)}
          </select>
        </label>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px' }}>
          {(['Long', 'Short'] as const).map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setSide(s)}
              style={{
                padding: '10px', borderRadius: '8px', fontWeight: 'bold', fontSize: '13px', cursor: 'pointer',
                border: '1px solid #27272a',
                backgroundColor: side === s ? (s === 'Long' ? 'rgba(74, 222, 128, 0.18)' : 'rgba(248, 113, 113, 0.18)') : '#09090b',
                color: side === s ? (s === 'Long' ? '#4ade80' : '#f87171') : '#a1a1aa'
              }}
            >
              {s}
            </button>
          ))}
        </div>

        {/* Le champ manquant qui faisait planter le test */}
        <label style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '12px', color: '#a1a1aa', minWidth: 0 }}>
          Taille de position ($)
          <input type="number" step="any" required value={investedUSD} onChange={(e) => setInvestedUSD(e.target.value)} style={inputStyle} />
        </label>

        <label style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '12px', color: '#a1a1aa', minWidth: 0 }}>
          Prix d'entrée ($)
          <input type="number" step="any" required value={entryPrice} onChange={(e) => setEntryPrice(e.target.value)} style={inputStyle} />
        </label>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px', width: '100%' }}>
          <label style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '12px', color: '#a1a1aa', minWidth: 0 }}>
            Stop Loss ($)
            <input type="number" step="any" required value={stopLoss} onChange={(e) => setStopLoss(e.target.value)} style={inputStyle} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '12px', color: '#a1a1aa', minWidth: 0 }}>
            Take Profit ($)
            <input type="number" step="any" required value={takeProfit} onChange={(e) => setTakeProfit(e.target.value)} style={inputStyle} />
          </label>
        </div>

        <button type="submit" style={{ marginTop: '4px', padding: '12px', backgroundColor: '#2563eb', color: '#fafafa', border: 'none', borderRadius: '8px', fontWeight: 'bold', cursor: 'pointer' }}>
          Confirmer la position
        </button>
      </form>
    </div>
  );
}
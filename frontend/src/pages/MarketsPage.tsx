import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAppStore } from '../store/useAppStore';

export default function MarketsPage() {
  const allAssets = useAppStore((state) => state.marketAssets);
  const overview = useAppStore((state) => state.marketOverview);
  const setActiveTickerId = useAppStore((state) => state.setActiveTickerId);
  const toggleFavorite = useAppStore((state) => state.toggleFavorite);
  const navigate = useNavigate();

  const [filter, setFilter] = useState<'all' | 'crypto' | 'defi'>('all');
  const [searchQuery, setSearchQuery] = useState('');

  const filteredAssets = allAssets.filter((asset) => {
    const matchesFilter = filter === 'all' || asset.category === filter;
    const matchesSearch =
      asset.symbol.toLowerCase().includes(searchQuery.toLowerCase()) ||
      asset.name.toLowerCase().includes(searchQuery.toLowerCase());
    return matchesFilter && matchesSearch;
  });

  const handleAssetClick = (assetId: string) => {
    setActiveTickerId(assetId);
    navigate('/dashboard');
  };

  // Trace la vraie série de prix sur 7 jours normalisée entre min et max
  const renderSparkline = (prices: number[], isPositive: boolean) => {
    if (!prices || prices.length < 2) return null;
    const color = isPositive ? '#4ade80' : '#f87171';
    const fill = isPositive ? 'rgba(74, 222, 128, 0.12)' : 'rgba(248, 113, 113, 0.12)';

    const min = Math.min(...prices);
    const max = Math.max(...prices);
    const range = max - min || 1;
    const width = 88;
    const height = 26;
    const padY = 3;

    const coords = prices.map((p, idx) => {
      const x = (idx / (prices.length - 1)) * width;
      const y = height - padY - ((p - min) / range) * (height - padY * 2);
      return [Number(x.toFixed(2)), Number(y.toFixed(2))];
    });

    let pathD = `M ${coords[0][0]} ${coords[0][1]} `;
    coords.forEach((pt, idx) => {
      if (idx === 0) return;
      const prev = coords[idx - 1];
      const cx = Number(((prev[0] + pt[0]) / 2).toFixed(2));
      pathD += `C ${cx} ${prev[1]}, ${cx} ${pt[1]}, ${pt[0]} ${pt[1]} `;
    });

    return (
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} fill="none">
        <path d={`${pathD} L ${width} ${height} L 0 ${height} Z`} fill={fill} />
        <path d={pathD} stroke={color} strokeWidth="1.5" fill="none" strokeLinecap="round" />
      </svg>
    );
  };

  if (!overview) return null;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px', width: '100%', maxWidth: '1400px', margin: '0 auto', boxSizing: 'border-box' }}>
      <div>
        <h1 style={{ fontSize: '24px', fontWeight: 'bold', color: '#fafafa', margin: '0 0 8px 0' }}>Marchés</h1>
        <p style={{ fontSize: '14px', color: '#a1a1aa', margin: 0 }}>Prix des cryptomonnaies et données de marché en direct</p>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px' }}>
        <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '20px' }}>
          <div style={{ fontSize: '12px', color: '#a1a1aa', marginBottom: '8px' }}>Capitalisation totale</div>
          <div style={{ fontSize: '20px', fontWeight: 'bold', color: '#fafafa', marginBottom: '4px' }}>{overview.totalCap.value}</div>
          <div style={{ fontSize: '12px', fontWeight: 'bold', color: overview.totalCap.change >= 0 ? '#4ade80' : '#f87171' }}>{overview.totalCap.change >= 0 ? '+' : ''}{overview.totalCap.change}%</div>
        </div>
        <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '20px' }}>
          <div style={{ fontSize: '12px', color: '#a1a1aa', marginBottom: '8px' }}>Volume 24h</div>
          <div style={{ fontSize: '20px', fontWeight: 'bold', color: '#fafafa', marginBottom: '4px' }}>{overview.volume24h.value}</div>
          <div style={{ fontSize: '12px', fontWeight: 'bold', color: overview.volume24h.change >= 0 ? '#4ade80' : '#f87171' }}>{overview.volume24h.change >= 0 ? '+' : ''}{overview.volume24h.change}%</div>
        </div>
        <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '20px' }}>
          <div style={{ fontSize: '12px', color: '#a1a1aa', marginBottom: '8px' }}>Dominance BTC</div>
          <div style={{ fontSize: '20px', fontWeight: 'bold', color: '#fafafa', marginBottom: '4px' }}>{overview.btcDominance.value}</div>
          <div style={{ fontSize: '12px', fontWeight: 'bold', color: overview.btcDominance.change >= 0 ? '#4ade80' : '#f87171' }}>{overview.btcDominance.change >= 0 ? '+' : ''}{overview.btcDominance.change}%</div>
        </div>
        <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '20px' }}>
          <div style={{ fontSize: '12px', color: '#a1a1aa', marginBottom: '8px' }}>Peur & Avidité</div>
          <div style={{ fontSize: '20px', fontWeight: 'bold', color: '#fafafa', marginBottom: '4px' }}>{overview.fearAndGreed.value} / {overview.fearAndGreed.label}</div>
          <div style={{ fontSize: '12px', fontWeight: 'bold', color: overview.fearAndGreed.status === 'greed' ? '#4ade80' : '#f87171' }}>{overview.fearAndGreed.label}</div>
        </div>
      </div>

      <div style={{ display: 'flex', gap: '16px', alignItems: 'center' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '8px', padding: '8px 16px', width: '300px' }}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#71717a" strokeWidth="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
          <input
            type="text"
            placeholder="Rechercher un actif..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            style={{ backgroundColor: 'transparent', border: 'none', color: '#fafafa', fontSize: '14px', width: '100%', outline: 'none' }}
          />
        </div>

        <div style={{ display: 'flex', alignItems: 'center', backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '8px', padding: '4px' }}>
          <button onClick={() => setFilter('all')} style={{ padding: '6px 16px', fontSize: '13px', fontWeight: 'bold', borderRadius: '4px', backgroundColor: filter === 'all' ? '#2563eb' : 'transparent', color: filter === 'all' ? '#fafafa' : '#a1a1aa', border: 'none', cursor: 'pointer' }}>Tous Les Actifs</button>
          <button onClick={() => setFilter('crypto')} style={{ padding: '6px 16px', fontSize: '13px', fontWeight: 'bold', borderRadius: '4px', backgroundColor: filter === 'crypto' ? '#27272a' : 'transparent', color: filter === 'crypto' ? '#fafafa' : '#a1a1aa', border: 'none', cursor: 'pointer' }}>CRYPTO</button>
          <button onClick={() => setFilter('defi')} style={{ padding: '6px 16px', fontSize: '13px', fontWeight: 'bold', borderRadius: '4px', backgroundColor: filter === 'defi' ? '#27272a' : 'transparent', color: filter === 'defi' ? '#fafafa' : '#a1a1aa', border: 'none', cursor: 'pointer' }}>DEFI</button>
        </div>
      </div>

      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr 1fr 1fr 1fr 1fr', padding: '16px 24px', borderBottom: '1px solid #27272a', fontSize: '10px', fontWeight: 'bold', letterSpacing: '1px', color: '#71717a', textTransform: 'uppercase' }}>
          <div>Actif</div><div style={{ textAlign: 'right' }}>Prix</div><div style={{ textAlign: 'right' }}>Variation 24h</div><div style={{ textAlign: 'right' }}>Volume</div><div style={{ textAlign: 'right' }}>Capitalisation</div><div style={{ textAlign: 'right' }}>Graphique 7J</div>
        </div>

        <div>
          {filteredAssets.length === 0 ? (
            <div style={{ padding: '32px', textAlign: 'center', color: '#a1a1aa', fontSize: '14px' }}>Aucun actif ne correspond à votre recherche.</div>
          ) : (
            filteredAssets.map((asset) => (
              <div key={asset.id} onClick={() => handleAssetClick(asset.id)} style={{ display: 'grid', gridTemplateColumns: '2fr 1fr 1fr 1fr 1fr 1fr', padding: '16px 24px', alignItems: 'center', borderBottom: '1px solid #27272a', cursor: 'pointer', transition: 'background-color 0.2s' }} onMouseEnter={(e) => e.currentTarget.style.backgroundColor = 'rgba(255, 255, 255, 0.02)'} onMouseLeave={(e) => e.currentTarget.style.backgroundColor = 'transparent'}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
                  <div onClick={(e) => { e.stopPropagation(); toggleFavorite(asset.id); }} style={{ cursor: 'pointer', padding: '4px' }}>
                    <svg width="16" height="16" viewBox="0 0 24 24" fill={asset.isFavorite ? '#eab308' : 'none'} stroke={asset.isFavorite ? '#eab308' : '#71717a'} strokeWidth="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', width: '32px', height: '32px', borderRadius: '50%', backgroundColor: '#2563eb', color: '#fafafa', fontSize: '11px', fontWeight: 'bold' }}>{asset.symbol.substring(0, 2)}</div>
                  <div style={{ display: 'flex', flexDirection: 'column' }}><span style={{ fontSize: '14px', fontWeight: 'bold', color: '#fafafa' }}>{asset.symbol}</span><span style={{ fontSize: '12px', color: '#a1a1aa' }}>{asset.name}</span></div>
                </div>

                <div style={{ textAlign: 'right', fontSize: '14px', fontWeight: '600', color: '#fafafa', fontFamily: 'monospace' }}>${asset.price.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 4 })}</div>

                <div style={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: '4px', fontSize: '13px', fontWeight: 'bold', color: asset.change24h >= 0 ? '#4ade80' : '#f87171' }}>
                  {asset.change24h >= 0 ? <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg> : <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polyline points="22 17 13.5 8.5 8.5 13.5 2 7"/><polyline points="16 17 22 17 22 11"/></svg>}
                  {asset.change24h > 0 ? '+' : ''}{asset.change24h}%
                </div>

                <div style={{ textAlign: 'right', fontSize: '13px', color: '#a1a1aa' }}>{asset.volume24h}</div>
                <div style={{ textAlign: 'right', fontSize: '13px', color: '#a1a1aa' }}>{asset.marketCap}</div>
                <div style={{ display: 'flex', justifyContent: 'flex-end' }}>{renderSparkline(asset.sparkline7d, asset.change24h >= 0)}</div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
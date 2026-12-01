import { useState } from 'react';
import { useAppStore, Timeframe, InterfaceLevel, CandleColorScheme } from '../../store/useAppStore';

function ToggleSwitch({ checked, onChange }: { checked: boolean; onChange: (val: boolean) => void }) {
  return (
    <button
      type="button"
      onClick={() => onChange(!checked)}
      style={{
        width: '40px',
        height: '22px',
        borderRadius: '99px',
        backgroundColor: checked ? '#2563eb' : '#27272a',
        border: 'none',
        padding: '2px',
        cursor: 'pointer',
        display: 'flex',
        alignItems: 'center',
        justifyContent: checked ? 'flex-end' : 'flex-start',
        transition: 'background-color 0.2s',
        flexShrink: 0,
      }}
    >
      <span style={{ width: '18px', height: '18px', borderRadius: '50%', backgroundColor: '#ffffff' }} />
    </button>
  );
}

export default function AppearanceSettingsTab() {
  const appearance = useAppStore((state) => state.settings.appearance);
  const preferences = useAppStore((state) => state.preferences);
  const tickers = useAppStore((state) => state.tickers);
  const updateAppearance = useAppStore((state) => state.updateAppearanceSettings);
  const updatePreferences = useAppStore((state) => state.updatePreferences);
  const moveTickerOrder = useAppStore((state) => state.moveTickerOrder);
  const saveSection = useAppStore((state) => state.saveSettingsSection);
  const [savedToast, setSavedToast] = useState(false);

  if (!preferences) return null;

  const displayedCount = preferences.displayedTickersCount;

  const levels: { id: InterfaceLevel; title: string; badge: string; desc: string }[] = [
    {
      id: 'beginner',
      title: 'Débutant',
      badge: 'Guidé',
      desc: 'Indicateurs essentiels, explications en clair, signaux formulés en phrases simples.',
    },
    {
      id: 'intermediate',
      title: 'Intermédiaire',
      badge: 'Équilibré',
      desc: "Analyse complète et équilibrée. Mode actuel de l'interface.",
    },
    {
      id: 'expert',
      title: 'Expérimenté',
      badge: 'Technique',
      desc: 'RSI, MACD, moyennes mobiles, structure de marché. Valeurs brutes, aucune explication.',
    },
  ];

  const candleSchemes: { id: CandleColorScheme; label: string; up: string; down: string }[] = [
    { id: 'classic', label: 'Classique', up: '#22c55e', down: '#ef4444' },
    { id: 'monochrome', label: 'Monochrome', up: '#94a3b8', down: '#475569' },
    { id: 'blueRed', label: 'Bleu/Rouge', up: '#3b82f6', down: '#ef4444' },
  ];

  const handleSave = async () => {
    await saveSection('appearance');
    setSavedToast(true);
    setTimeout(() => setSavedToast(false), 2000);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', maxWidth: '520px' }}>
      <div>
        <h2 style={{ margin: '0 0 4px 0', fontSize: '18px', fontWeight: 'bold', color: '#fafafa' }}>Apparence</h2>
        <p style={{ margin: 0, fontSize: '13px', color: '#71717a' }}>Personnalisez l'apparence du tableau de bord</p>
      </div>

      {/* Affichage */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Affichage
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Mode compact</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Réduire l'espacement pour afficher plus d'informations</div>
          </div>
          <ToggleSwitch checked={appearance.compactMode} onChange={(v) => updateAppearance({ compactMode: v })} />
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Animations</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Activer les animations de graphique et d'interface</div>
          </div>
          <ToggleSwitch checked={appearance.animations} onChange={(v) => updateAppearance({ animations: v })} />
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Langue</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Choisir la langue d'affichage</div>
          </div>
          <div style={{ display: 'flex', backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '8px', padding: '3px' }}>
            <button
              type="button"
              onClick={() => updatePreferences({ language: 'FR' })}
              style={{
                padding: '5px 12px', fontSize: '11px', fontWeight: 'bold', borderRadius: '6px',
                backgroundColor: preferences.language === 'FR' ? '#2563eb' : 'transparent',
                color: preferences.language === 'FR' ? '#fafafa' : '#a1a1aa',
                border: 'none', cursor: 'pointer'
              }}
            >
              FRANÇAIS
            </button>
            <button
              type="button"
              onClick={() => updatePreferences({ language: 'EN' })}
              style={{
                padding: '5px 12px', fontSize: '11px', fontWeight: 'bold', borderRadius: '6px',
                backgroundColor: preferences.language === 'EN' ? '#2563eb' : 'transparent',
                color: preferences.language === 'EN' ? '#fafafa' : '#a1a1aa',
                border: 'none', cursor: 'pointer'
              }}
            >
              ENGLISH
            </button>
          </div>
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Unité de temps par défaut</span>
          <select
            value={appearance.defaultTimeframe}
            onChange={(e) => updateAppearance({ defaultTimeframe: e.target.value as Timeframe })}
            style={{ padding: '6px 12px', backgroundColor: '#27272a', border: '1px solid #3f3f46', borderRadius: '8px', color: '#fafafa', fontSize: '12px', outline: 'none' }}
          >
            {(['5M', '15M', '1H', '4H', '1D', '1W'] as Timeframe[]).map((tf) => (
              <option key={tf} value={tf}>{tf}</option>
            ))}
          </select>
        </div>

        <div style={{ padding: '14px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Décimales du prix</span>
          <select
            value={appearance.priceDecimals}
            onChange={(e) => updateAppearance({ priceDecimals: e.target.value as any })}
            style={{ padding: '6px 12px', backgroundColor: '#27272a', border: '1px solid #3f3f46', borderRadius: '8px', color: '#fafafa', fontSize: '12px', outline: 'none' }}
          >
            <option value="2">2</option>
            <option value="4">4</option>
            <option value="Auto">Auto</option>
          </select>
        </div>
      </div>

      {/* Niveau d'interface */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Niveau d'interface
        </div>

        <div style={{ padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          {levels.map((lvl) => {
            const isSelected = appearance.interfaceLevel === lvl.id;
            return (
              <div
                key={lvl.id}
                onClick={() => updateAppearance({ interfaceLevel: lvl.id })}
                style={{
                  padding: '14px 16px',
                  borderRadius: '10px',
                  backgroundColor: isSelected ? 'rgba(37, 99, 235, 0.1)' : '#09090b',
                  border: `1px solid ${isSelected ? '#3b82f6' : '#27272a'}`,
                  cursor: 'pointer',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '6px',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <span style={{
                      width: '14px', height: '14px', borderRadius: '50%',
                      border: `2px solid ${isSelected ? '#3b82f6' : '#52525b'}`,
                      display: 'inline-flex', alignItems: 'center', justifyContent: 'center'
                    }}>
                      {isSelected && <span style={{ width: '6px', height: '6px', borderRadius: '50%', backgroundColor: '#3b82f6' }} />}
                    </span>
                    <span style={{ fontSize: '13px', fontWeight: 'bold', color: '#fafafa' }}>{lvl.title}</span>
                  </div>
                  <span style={{
                    padding: '2px 8px', borderRadius: '4px', fontSize: '10px', fontWeight: 'bold',
                    backgroundColor: isSelected ? 'rgba(37, 99, 235, 0.25)' : '#27272a',
                    color: isSelected ? '#60a5fa' : '#a1a1aa'
                  }}>
                    {lvl.badge}
                  </span>
                </div>
                <p style={{ margin: '0 0 0 22px', fontSize: '11px', color: '#71717a', lineHeight: 1.4 }}>{lvl.desc}</p>
              </div>
            );
          })}
        </div>
      </div>

      {/* Barre des actifs */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Barre des actifs
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Actifs affichés</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Nombre de paires visibles dans la barre supérieure</div>
          </div>

          <div style={{ display: 'flex', backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '8px', padding: '3px', gap: '4px' }}>
            {[1, 2, 3, 5].map((num) => (
              <button
                key={num}
                type="button"
                onClick={() => updatePreferences({ displayedTickersCount: num })}
                style={{
                  width: '28px', height: '28px', borderRadius: '6px', fontSize: '12px', fontWeight: 'bold',
                  backgroundColor: displayedCount === num ? '#2563eb' : 'transparent',
                  color: displayedCount === num ? '#fafafa' : '#a1a1aa',
                  border: 'none', cursor: 'pointer'
                }}
              >
                {num}
              </button>
            ))}
          </div>
        </div>

        <div style={{ padding: '14px 20px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <span style={{ fontSize: '11px', color: '#71717a' }}>
            Ordre d'affichage — les {displayedCount} premiers sont visibles dans la barre
          </span>

          {tickers.slice(0, 5).map((ticker, idx) => {
            const isVisible = idx < displayedCount;
            const isPos = ticker.change24h >= 0;
            return (
              <div
                key={ticker.id}
                style={{
                  padding: '10px 14px',
                  backgroundColor: '#09090b',
                  border: '1px solid #27272a',
                  borderRadius: '10px',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                  <span style={{ fontSize: '11px', color: '#71717a', width: '12px' }}>{idx + 1}</span>
                  <div style={{ width: '28px', height: '28px', borderRadius: '6px', backgroundColor: '#18181b', border: '1px solid #27272a', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#a1a1aa' }}>
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>
                  </div>
                  <div>
                    <div style={{ fontSize: '13px', fontWeight: 'bold', color: '#fafafa' }}>{ticker.pair}</div>
                    <div style={{ fontSize: '11px', fontFamily: 'monospace', color: isPos ? '#4ade80' : '#f87171' }}>
                      ${ticker.price.toLocaleString('fr-FR')} · {isPos ? '+' : ''}{ticker.change24h}%
                    </div>
                  </div>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <span style={{
                    padding: '3px 8px', borderRadius: '4px', fontSize: '10px', fontWeight: 'bold',
                    backgroundColor: isVisible ? 'rgba(37, 99, 235, 0.18)' : '#27272a',
                    color: isVisible ? '#60a5fa' : '#71717a'
                  }}>
                    {isVisible ? 'Affiché' : 'Masqué'}
                  </span>

                  <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                    <button
                      type="button"
                      onClick={() => moveTickerOrder(idx, 'up')}
                      disabled={idx === 0}
                      style={{ background: 'transparent', border: 'none', color: idx === 0 ? '#3f3f46' : '#a1a1aa', cursor: idx === 0 ? 'default' : 'pointer', fontSize: '10px', lineHeight: 1, padding: '2px' }}
                    >
                      ▲
                    </button>
                    <button
                      type="button"
                      onClick={() => moveTickerOrder(idx, 'down')}
                      disabled={idx === 4}
                      style={{ background: 'transparent', border: 'none', color: idx === 4 ? '#3f3f46' : '#a1a1aa', cursor: idx === 4 ? 'default' : 'pointer', fontSize: '10px', lineHeight: 1, padding: '2px' }}
                    >
                      ▼
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Couleurs des graphiques */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Couleurs des graphiques
        </div>

        <div style={{ padding: '14px 20px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <span style={{ fontSize: '11px', color: '#71717a' }}>Schéma de couleur des chandeliers</span>

          {candleSchemes.map((sc) => {
            const isSelected = appearance.candleScheme === sc.id;
            return (
              <div
                key={sc.id}
                onClick={() => updateAppearance({ candleScheme: sc.id })}
                style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer', padding: '4px 0' }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <span style={{
                    width: '14px', height: '14px', borderRadius: '50%',
                    border: `2px solid ${isSelected ? '#3b82f6' : '#52525b'}`,
                    display: 'inline-flex', alignItems: 'center', justifyContent: 'center'
                  }}>
                    {isSelected && <span style={{ width: '6px', height: '6px', borderRadius: '50%', backgroundColor: '#3b82f6' }} />}
                  </span>
                  <span style={{ fontSize: '13px', color: '#fafafa', fontWeight: isSelected ? 600 : 400 }}>{sc.label}</span>
                </div>

                <div style={{ display: 'flex', gap: '4px' }}>
                  <span style={{ width: '14px', height: '14px', borderRadius: '3px', backgroundColor: sc.up }} />
                  <span style={{ width: '14px', height: '14px', borderRadius: '3px', backgroundColor: sc.down }} />
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
        <button
          onClick={handleSave}
          style={{ padding: '10px 22px', backgroundColor: '#2563eb', color: '#fafafa', border: 'none', borderRadius: '8px', fontSize: '13px', fontWeight: 'bold', cursor: 'pointer' }}
        >
          {savedToast ? 'Enregistré ✓' : 'Enregistrer'}
        </button>
      </div>
    </div>
  );
}
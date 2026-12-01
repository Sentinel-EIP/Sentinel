import { useState } from 'react';
import { useAppStore } from '../../store/useAppStore';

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

export default function RiskLimitsSettingsTab() {
  const risk = useAppStore((state) => state.settings.riskLimits);
  const updateRisk = useAppStore((state) => state.updateRiskLimitsSettings);
  const saveSection = useAppStore((state) => state.saveSettingsSection);
  const [savedToast, setSavedToast] = useState(false);

  const handleSave = async () => {
    await saveSection('risk');
    setSavedToast(true);
    setTimeout(() => setSavedToast(false), 2000);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', maxWidth: '520px' }}>
      <div>
        <h2 style={{ margin: '0 0 4px 0', fontSize: '18px', fontWeight: 'bold', color: '#fafafa' }}>Risque & Limites</h2>
        <p style={{ margin: 0, fontSize: '13px', color: '#71717a' }}>Protégez votre capital avec des garde-fous automatiques</p>
      </div>

      {/* Bannière d'avertissement */}
      <div style={{
        backgroundColor: 'rgba(249, 115, 22, 0.08)',
        border: '1px solid rgba(249, 115, 22, 0.28)',
        borderRadius: '10px',
        padding: '14px 16px',
        display: 'flex',
        alignItems: 'flex-start',
        gap: '12px',
      }}>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#f97316" strokeWidth="2" style={{ marginTop: '2px', flexShrink: 0 }}>
          <path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/>
        </svg>
        <span style={{ fontSize: '12px', color: '#fdba74', lineHeight: 1.5 }}>
          Ces limites sont appliquées par l'assistant IA. Les dépasser déclenchera un avertissement et bloquera les nouveaux trades jusqu'à confirmation.
        </span>
      </div>

      {/* Dimensionnement des positions */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Dimensionnement des positions
        </div>

        <div style={{ padding: '16px 20px', borderBottom: '1px solid #27272a', display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Risque max par trade</div>
              <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Pourcentage maximum du capital risqué sur un seul trade</div>
            </div>
            <span style={{ fontSize: '13px', fontWeight: 'bold', color: '#3b82f6' }}>{risk.maxRiskPerTrade}%</span>
          </div>
          <input
            type="range"
            min={0.5}
            max={5}
            step={0.5}
            value={risk.maxRiskPerTrade}
            onChange={(e) => updateRisk({ maxRiskPerTrade: Number(e.target.value) })}
            style={{ width: '100%', accentColor: '#2563eb', cursor: 'pointer' }}
          />
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '10px', color: '#71717a' }}>
            <span>0.5%</span>
            <span>5%</span>
          </div>
        </div>

        <div style={{ padding: '16px 20px', borderBottom: '1px solid #27272a', display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Stop Loss par défaut</div>
              <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Distance du stop loss suggérée automatiquement</div>
            </div>
            <span style={{ fontSize: '13px', fontWeight: 'bold', color: '#3b82f6' }}>{risk.defaultStopLoss}%</span>
          </div>
          <input
            type="range"
            min={1}
            max={10}
            step={0.5}
            value={risk.defaultStopLoss}
            onChange={(e) => updateRisk({ defaultStopLoss: Number(e.target.value) })}
            style={{ width: '100%', accentColor: '#2563eb', cursor: 'pointer' }}
          />
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '10px', color: '#71717a' }}>
            <span>1%</span>
            <span>10%</span>
          </div>
        </div>

        <div style={{ padding: '14px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Stop Loss automatique</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Placer automatiquement un stop loss sur chaque nouveau trade</div>
          </div>
          <ToggleSwitch checked={risk.autoStopLoss} onChange={(v) => updateRisk({ autoStopLoss: v })} />
        </div>
      </div>

      {/* Limites journalières */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Limites journalières
        </div>

        <div style={{ padding: '16px 20px', borderBottom: '1px solid #27272a', display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Trades max par jour</div>
              <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>L'assistant IA vous avertira quand vous approchez cette limite</div>
            </div>
            <span style={{ fontSize: '13px', fontWeight: 'bold', color: '#3b82f6' }}>{risk.maxDailyTrades}</span>
          </div>
          <input
            type="range"
            min={1}
            max={30}
            value={risk.maxDailyTrades}
            onChange={(e) => updateRisk({ maxDailyTrades: Number(e.target.value) })}
            style={{ width: '100%', accentColor: '#2563eb', cursor: 'pointer' }}
          />
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '10px', color: '#71717a' }}>
            <span>1</span>
            <span>30</span>
          </div>
        </div>

        <div style={{ padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Perte journalière max</div>
              <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Arrêter automatiquement le trading si la perte dépasse ce %</div>
            </div>
            <span style={{ fontSize: '13px', fontWeight: 'bold', color: '#3b82f6' }}>{risk.maxDailyLoss}%</span>
          </div>
          <input
            type="range"
            min={1}
            max={10}
            value={risk.maxDailyLoss}
            onChange={(e) => updateRisk({ maxDailyLoss: Number(e.target.value) })}
            style={{ width: '100%', accentColor: '#2563eb', cursor: 'pointer' }}
          />
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '10px', color: '#71717a' }}>
            <span>1%</span>
            <span>10%</span>
          </div>
        </div>
      </div>

      {/* Garde-fous comportementaux */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Garde-fous comportementaux
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Détection du surtrading</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Alerter quand la fréquence de trading suggère des décisions émotionnelles</div>
          </div>
          <ToggleSwitch checked={risk.overtradingDetection} onChange={(v) => updateRisk({ overtradingDetection: v })} />
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Confirmation des trades</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Exiger une étape de confirmation avant de placer des trades</div>
          </div>
          <ToggleSwitch checked={risk.tradeConfirmation} onChange={(v) => updateRisk({ tradeConfirmation: v })} />
        </div>

        <div style={{ padding: '14px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Sensibilité au risque de l'IA</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>À quel point l'assistant IA doit être prudent</div>
          </div>
          <select
            value={risk.aiRiskSensitivity}
            onChange={(e) => updateRisk({ aiRiskSensitivity: e.target.value as any })}
            style={{ padding: '6px 12px', backgroundColor: '#27272a', border: '1px solid #3f3f46', borderRadius: '8px', color: '#fafafa', fontSize: '12px', outline: 'none' }}
          >
            <option value="Conservatrice">Conservatrice</option>
            <option value="Modérée">Modérée</option>
            <option value="Agressive">Agressive</option>
          </select>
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
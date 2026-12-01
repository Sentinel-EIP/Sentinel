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

export default function NotificationsSettingsTab() {
  const notif = useAppStore((state) => state.settings.notifications);
  const updateNotif = useAppStore((state) => state.updateNotificationSettings);
  const saveSection = useAppStore((state) => state.saveSettingsSection);
  const [savedToast, setSavedToast] = useState(false);

  const handleSave = async () => {
    await saveSection('notifications');
    setSavedToast(true);
    setTimeout(() => setSavedToast(false), 2000);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', maxWidth: '520px' }}>
      <div>
        <h2 style={{ margin: '0 0 4px 0', fontSize: '18px', fontWeight: 'bold', color: '#fafafa' }}>Notifications</h2>
        <p style={{ margin: 0, fontSize: '13px', color: '#71717a' }}>Contrôlez les alertes que vous recevez et comment</p>
      </div>

      {/* Canaux de livraison */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Canaux de livraison
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Notifications push</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Alertes en temps réel dans l'application</div>
          </div>
          <ToggleSwitch checked={notif.pushEnabled} onChange={(v) => updateNotif({ pushEnabled: v })} />
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Notifications par e-mail</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Recevez des alertes à votre e-mail enregistré</div>
          </div>
          <ToggleSwitch checked={notif.emailEnabled} onChange={(v) => updateNotif({ emailEnabled: v })} />
        </div>

        <div style={{ padding: '14px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Alertes sonores</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Jouer un son pour les notifications haute priorité</div>
          </div>
          <ToggleSwitch checked={notif.soundEnabled} onChange={(v) => updateNotif({ soundEnabled: v })} />
        </div>
      </div>

      {/* Types de notifications */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Types de notifications
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Signaux IA de trading</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Nouveaux signaux achat/vente/attente du moteur IA</div>
          </div>
          <ToggleSwitch checked={notif.aiSignalsEnabled} onChange={(v) => updateNotif({ aiSignalsEnabled: v })} />
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Alertes de prix</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Quand un actif franchit vos niveaux configurés</div>
          </div>
          <ToggleSwitch checked={notif.priceAlertsEnabled} onChange={(v) => updateNotif({ priceAlertsEnabled: v })} />
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Avertissements de risque IA</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Surtrading, forte volatilité et avertissements de marché</div>
          </div>
          <ToggleSwitch checked={notif.riskWarningsEnabled} onChange={(v) => updateNotif({ riskWarningsEnabled: v })} />
        </div>

        <div style={{ padding: '14px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Résumé quotidien des performances</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Récapitulatif de fin de journée de vos trades</div>
          </div>
          <ToggleSwitch checked={notif.dailySummaryEnabled} onChange={(v) => updateNotif({ dailySummaryEnabled: v })} />
        </div>
      </div>

      {/* Filtres de signaux */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Filtres de signaux
        </div>

        <div style={{ padding: '16px 20px', borderBottom: '1px solid #27272a', display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Confiance minimale des signaux</div>
              <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Ne notifier que pour les signaux au-dessus de ce niveau</div>
            </div>
            <span style={{ fontSize: '13px', fontWeight: 'bold', color: '#3b82f6' }}>{notif.minConfidence}%</span>
          </div>
          <input
            type="range"
            min={50}
            max={95}
            value={notif.minConfidence}
            onChange={(e) => updateNotif({ minConfidence: Number(e.target.value) })}
            style={{ width: '100%', accentColor: '#2563eb', cursor: 'pointer' }}
          />
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '10px', color: '#71717a' }}>
            <span>50%</span>
            <span>95%</span>
          </div>
        </div>

        <div style={{ padding: '14px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Unités de temps des signaux</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Recevoir des signaux pour ces unités de temps</div>
          </div>
          <select
            value={notif.signalTimeframes}
            onChange={(e) => updateNotif({ signalTimeframes: e.target.value as any })}
            style={{ padding: '6px 12px', backgroundColor: '#27272a', border: '1px solid #3f3f46', borderRadius: '8px', color: '#fafafa', fontSize: '12px', outline: 'none' }}
          >
            <option value="1H + 4H">1H + 4H</option>
            <option value="15M + 1H">15M + 1H</option>
            <option value="4H + 1D">4H + 1D</option>
            <option value="Toutes">Toutes</option>
          </select>
        </div>
      </div>

      {/* Setups sur mes actifs */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Setups sur mes actifs
        </div>

        <div style={{ padding: '14px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Alertes de setup</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Notification quand un setup est détecté sur un actif suivi mais non affiché</div>
          </div>
          <ToggleSwitch checked={notif.hiddenAssetSetups} onChange={(v) => updateNotif({ hiddenAssetSetups: v })} />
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
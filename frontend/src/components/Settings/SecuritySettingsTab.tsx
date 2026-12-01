import { useState } from 'react';
import { useAppStore } from '../../store/useAppStore';

export default function SecuritySettingsTab() {
  const security = useAppStore((state) => state.settings.security);
  const toggle2FA = useAppStore((state) => state.toggleTwoFactorAuth);
  const revokeKey = useAppStore((state) => state.revokeApiKey);
  const addKey = useAppStore((state) => state.addApiKey);

  const [showAddKeyForm, setShowAddKeyForm] = useState(false);
  const [newKeyName, setNewKeyName] = useState('');
  const [newKeyPerm, setNewKeyPerm] = useState('Read-only');

  const handleAddKey = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newKeyName.trim()) return;
    addKey(newKeyName.trim(), newKeyPerm);
    setNewKeyName('');
    setShowAddKeyForm(false);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', maxWidth: '520px' }}>
      <div>
        <h2 style={{ margin: '0 0 4px 0', fontSize: '18px', fontWeight: 'bold', color: '#fafafa' }}>Sécurité</h2>
        <p style={{ margin: 0, fontSize: '13px', color: '#71717a' }}>Protégez votre compte et vos clés API</p>
      </div>

      {/* Authentification */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Authentification
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Changer le mot de passe</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>{security.passwordLastChanged}</div>
          </div>
          <span style={{ color: '#71717a', fontSize: '15px' }}>›</span>
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Authentification à deux facteurs</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Ajouter une couche de sécurité supplémentaire</div>
          </div>
          <button
            onClick={toggle2FA}
            style={{
              padding: '4px 10px', borderRadius: '6px', fontSize: '11px', fontWeight: 'bold',
              backgroundColor: security.twoFactorEnabled ? 'rgba(34, 197, 94, 0.16)' : 'rgba(239, 68, 68, 0.16)',
              color: security.twoFactorEnabled ? '#4ade80' : '#f87171',
              border: 'none', cursor: 'pointer'
            }}
          >
            {security.twoFactorEnabled ? 'Activé' : 'Non activé'}
          </button>
        </div>

        <div style={{ padding: '14px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Sessions actives</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Gérer les appareils connectés à votre compte</div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span style={{ padding: '3px 8px', borderRadius: '4px', fontSize: '10px', backgroundColor: '#27272a', color: '#e4e4e7' }}>
              appareils
            </span>
            <span style={{ color: '#71717a', fontSize: '15px' }}>›</span>
          </div>
        </div>
      </div>

      {/* Clés API */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Clés API
        </div>

        {security.apiKeys.map((key) => (
          <div
            key={key.id}
            style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}
          >
            <div>
              <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>{key.name}</div>
              <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>{key.subtitle}</div>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <span style={{ padding: '3px 8px', borderRadius: '4px', fontSize: '10px', fontWeight: 'bold', backgroundColor: 'rgba(34, 197, 94, 0.14)', color: '#4ade80' }}>
                {key.status}
              </span>
              <button
                onClick={() => revokeKey(key.id)}
                style={{ padding: '5px 10px', borderRadius: '6px', fontSize: '11px', backgroundColor: '#27272a', color: '#a1a1aa', border: 'none', cursor: 'pointer' }}
              >
                Révoquer
              </button>
            </div>
          </div>
        ))}

        {showAddKeyForm ? (
          <form onSubmit={handleAddKey} style={{ padding: '14px 20px', display: 'flex', gap: '8px', alignItems: 'center' }}>
            <input
              type="text"
              placeholder="Nom de la clé (ex: Kraken API)"
              value={newKeyName}
              onChange={(e) => setNewKeyName(e.target.value)}
              style={{ flex: 1, padding: '8px 10px', backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '6px', color: '#fafafa', fontSize: '12px' }}
            />
            <select
              value={newKeyPerm}
              onChange={(e) => setNewKeyPerm(e.target.value)}
              style={{ padding: '8px', backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '6px', color: '#fafafa', fontSize: '12px' }}
            >
              <option value="Read-only">Read-only</option>
              <option value="Webhook">Webhook</option>
            </select>
            <button type="submit" style={{ padding: '8px 12px', backgroundColor: '#2563eb', color: '#fafafa', border: 'none', borderRadius: '6px', fontSize: '12px', fontWeight: 'bold', cursor: 'pointer' }}>
              Ajouter
            </button>
          </form>
        ) : (
          <div
            onClick={() => setShowAddKeyForm(true)}
            style={{ padding: '14px 20px', display: 'flex', alignItems: 'center', gap: '8px', color: '#3b82f6', fontSize: '12px', fontWeight: 600, cursor: 'pointer' }}
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6"/><path d="m15.5 7.5 3 3L22 7l-3-3"/></svg>
            <span>Ajouter une clé API</span>
          </div>
        )}
      </div>

      {/* Journal d'audit */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Journal d'audit
        </div>

        {security.auditLog.map((log, idx) => (
          <div
            key={log.id}
            style={{
              padding: '12px 20px',
              borderBottom: idx < security.auditLog.length - 1 ? '1px solid #27272a' : 'none',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <span style={{ width: '5px', height: '5px', borderRadius: '50%', backgroundColor: '#52525b' }} />
              <div>
                <div style={{ fontSize: '12px', fontWeight: 600, color: '#fafafa' }}>{log.action}</div>
                <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>{log.detail}</div>
              </div>
            </div>
            <span style={{ fontSize: '11px', color: '#71717a' }}>{log.timeAgo}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
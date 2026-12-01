import { useState } from 'react';
import WalletKpiGrid from '../components/Wallet/WalletKpiGrid';
import PortfolioHistoryWidget from '../components/Wallet/PortfolioHistoryWidget';
import PortfolioAllocationWidget from '../components/Wallet/PortfolioAllocationWidget';
import OpenPositionsWidget from '../components/Wallet/OpenPositionsWidget';
import HoldingsWidget from '../components/Wallet/HoldingsWidget';
import AddPositionModal from '../components/Wallet/AddPositionModal';

export default function WalletPage() {
  const [isModalOpen, setIsModalOpen] = useState(false);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px', width: '100%', maxWidth: '1400px', margin: '0 auto', paddingBottom: '24px', boxSizing: 'border-box' }}>
      
      {/* En-tête + Bouton Ajouter une position */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <h1 style={{ fontSize: '24px', fontWeight: 'bold', color: '#fafafa', margin: '0 0 6px 0' }}>Portefeuille</h1>
          <p style={{ fontSize: '14px', color: '#a1a1aa', margin: 0 }}>Vos avoirs et leurs performances</p>
        </div>

        <button
          onClick={() => setIsModalOpen(true)}
          style={{
            display: 'flex', alignItems: 'center', gap: '8px',
            padding: '10px 18px', backgroundColor: '#2563eb', color: '#fafafa',
            border: 'none', borderRadius: '8px', fontSize: '13px', fontWeight: 'bold',
            cursor: 'pointer', transition: 'background-color 0.2s'
          }}
        >
          <span style={{ fontSize: '16px', lineHeight: 1 }}>+</span>
          Ajouter une position
        </button>
      </div>

      {/* Bloc 1 : 4 cartes KPI */}
      <WalletKpiGrid />

      {/* Bloc 2 : Historique du portefeuille + Donut d'Allocation */}
      <div style={{ display: 'grid', gridTemplateColumns: '1.85fr 1fr', gap: '20px' }}>
        <PortfolioHistoryWidget />
        <PortfolioAllocationWidget />
      </div>

      {/* Bloc 3 : Positions ouvertes */}
      <OpenPositionsWidget />

      {/* Bloc 4 : Avoirs */}
      <HoldingsWidget />

      {/* Modale d'ajout de position */}
      <AddPositionModal isOpen={isModalOpen} onClose={() => setIsModalOpen(false)} />
    </div>
  );
}
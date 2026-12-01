import React from 'react';
import { Sidebar } from './Sidebar';
import { useNavigate } from 'react-router-dom';
import { useAppStore } from '../store/useAppStore';

interface LayoutProps {
  children: React.ReactNode;
  topbarCenter?: React.ReactNode;
  topbarRight?: React.ReactNode;
}

export function Layout({ children, topbarCenter, topbarRight }: LayoutProps) {
  const navigate = useNavigate();
  const compactMode = useAppStore((state) => state.settings.appearance.compactMode);

  return (
    <div className="flex flex-col h-screen w-screen overflow-hidden font-sans" style={{ backgroundColor: '#09090b', color: '#fafafa' }}>
      
      {/* Topbar globale */}
      <header className="h-[68px] w-full flex-shrink-0 border-b flex items-center px-6 z-50 relative bg-[#09090b]" style={{ borderColor: '#27272a' }}>
        
        {/* GROUPE GAUCHE : Logo */}
        <div className="flex items-center flex-shrink-0 h-full">
          {/* Largeur réduite (220px -> 150px) et alignement à gauche */}
          <div onClick={() => navigate('/dashboard')} style={{ display: 'flex', justifyContent: 'flex-start', alignItems: 'center', width: '150px', height: '100%', cursor: 'pointer' }}>
            <img src="/sentinel-verrou-horizontal.svg" alt="Sentinel Logo" style={{ height: '32px' }} onError={(e) => { (e.target as HTMLImageElement).style.display = 'none'; }} />
          </div>
          {/* Marge droite fortement réduite (40px -> 16px) */}
          <div style={{ width: '1px', height: '32px', backgroundColor: '#27272a', marginRight: '16px' }}></div>
        </div>

        {/* GROUPE CENTRE : Stats du marché (strictement protégé de l'écrasement) */}
        <div className="flex-shrink-0 flex items-center whitespace-nowrap">
          {topbarCenter}
        </div>

        {/* Espace flexible qui absorbe le vide */}
        <div className="flex-1 min-w-0"></div>

        {/* GROUPE DROITE : Tickers (qui vont scroller) + Menus */}
        <div className="flex items-center min-w-0 ml-4 relative">
          {topbarRight}
        </div>
        
      </header>

      {/* Conteneur inférieur */}
      <div className="flex flex-grow relative z-10 w-full overflow-hidden">
        <Sidebar />
        <main
          className="flex-1 overflow-auto min-w-0"
          style={{
            backgroundColor: '#09090b',
            padding: compactMode ? '14px' : '24px',
          }}
        >
          {children}
        </main>
      </div>
      
    </div>
  );
}
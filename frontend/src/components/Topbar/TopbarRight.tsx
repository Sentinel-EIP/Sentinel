import { useState, useRef, useEffect } from "react";
import LanguageWidget from "./LanguageWidget";
import TickersWidget from "./TickersWidget";
import NotificationWidget from "./NotificationWidget";
import SettingsWidget from "./SettingsWidget";
import UserProfileWidget from "./UserProfileWidget";
import { Separator } from "./Separators";

export default function TopbarRight() {
  const [activeMenu, setActiveMenu] = useState<'none' | 'notif' | 'settings' | 'profile'>('none');
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setActiveMenu('none');
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const toggleMenu = (menu: 'notif' | 'settings' | 'profile') => {
    setActiveMenu(activeMenu === menu ? 'none' : menu);
  };

  return (
    <div className="flex items-center min-w-0" ref={containerRef}>
      <LanguageWidget />
      <Separator />

      {/* Tickers scrollables si manque d'espace */}
      <div className="flex items-center overflow-x-auto min-w-0" style={{ scrollbarWidth: 'none' }}>
        <TickersWidget />
      </div>
      
      {/* Menus protégés du rétrécissement */}
      <div className="flex-shrink-0 flex items-center">
        <Separator />
        <div className="flex items-center gap-4 relative">
          <NotificationWidget isOpen={activeMenu === 'notif'} onToggle={() => toggleMenu('notif')} />
          <SettingsWidget isOpen={activeMenu === 'settings'} onToggle={() => toggleMenu('settings')} />
        </div>
        <Separator />
        <UserProfileWidget isOpen={activeMenu === 'profile'} onToggle={() => toggleMenu('profile')} />
      </div>
    </div>
  );
}
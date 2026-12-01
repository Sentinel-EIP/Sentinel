import { useAppStore } from "../../store/useAppStore";

export default function LanguageWidget() {
  const preferences = useAppStore((state) => state.preferences);
  const updatePreferences = useAppStore((state) => state.updatePreferences);

  if (!preferences) return null;

  const lang = preferences.language;

  return (
    <div
      className="flex items-center rounded-full p-1"
      style={{ backgroundColor: "#09090b", border: "1px solid #27272a", height: "36px", boxSizing: "border-box" }}
    >
      <button
        onClick={() => updatePreferences({ language: "FR" })}
        className="px-3 py-1 text-[12px] font-bold rounded-full transition-all duration-300"
        style={{
          backgroundColor: lang === "FR" ? "#2563eb" : "transparent",
          color: lang === "FR" ? "#fafafa" : "#a1a1aa",
          border: "none",
          cursor: "pointer",
          outline: "none",
        }}
        onMouseEnter={(e) => {
          if (lang !== "FR") e.currentTarget.style.color = "#fafafa";
        }}
        onMouseLeave={(e) => {
          if (lang !== "FR") e.currentTarget.style.color = "#a1a1aa";
        }}
      >
        FR
      </button>
      <button
        onClick={() => updatePreferences({ language: "EN" })}
        className="px-3 py-1 text-[12px] font-bold rounded-full transition-all duration-300"
        style={{
          backgroundColor: lang === "EN" ? "#2563eb" : "transparent",
          color: lang === "EN" ? "#fafafa" : "#a1a1aa",
          border: "none",
          cursor: "pointer",
          outline: "none",
        }}
        onMouseEnter={(e) => {
          if (lang !== "EN") e.currentTarget.style.color = "#fafafa";
        }}
        onMouseLeave={(e) => {
          if (lang !== "EN") e.currentTarget.style.color = "#a1a1aa";
        }}
      >
        EN
      </button>
    </div>
  );
}
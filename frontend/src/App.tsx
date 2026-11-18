import { useEffect } from "react";
import { useTranslation } from "react-i18next";
import { HealthStatus } from "./components/HealthStatus.tsx";
import { LanguageSwitcher } from "./components/LanguageSwitcher.tsx";

export function App() {
  const { t } = useTranslation();

  useEffect(() => {
    document.title = t("app.name");
  }, [t]);

  return (
    <div className="page">
      <header className="page-header">
        <h1>{t("app.name")}</h1>
        <LanguageSwitcher />
      </header>
      <main className="page-main">
        <p className="tagline">{t("app.tagline")}</p>
        <HealthStatus />
      </main>
      <footer className="page-footer">{t("app.status")}</footer>
    </div>
  );
}

// Type-checks translation keys: t("health.titel") fails `tsc` instead of rendering a raw key.
import "i18next";
import type lv from "./locales/lv.json";

declare module "i18next" {
  interface CustomTypeOptions {
    defaultNS: "translation";
    resources: { translation: typeof lv };
  }
}

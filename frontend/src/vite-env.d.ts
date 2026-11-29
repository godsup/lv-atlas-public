/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** ArcGIS Location Platform API key for Esri World Imagery. Public in the page: restrict it by referrer. */
  readonly VITE_ESRI_API_KEY?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

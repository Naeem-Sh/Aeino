import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import fa from "./fa.json";

void i18n.use(initReactI18next).init({
  resources: { fa: { translation: fa } },
  lng: "fa",
  fallbackLng: "fa",
  interpolation: { escapeValue: false },
  returnNull: false,
});

export default i18n;

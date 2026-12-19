import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { getTheme, setTheme, THEME_ORDER, type Theme } from "../theme";
import { Auto, BrightSun, Moon, Sun } from "./icons";

const ICON = { auto: Auto, light: Sun, dark: Moon, sun: BrightSun } as const;

/**
 * The theme choice inside the account menu: Auto / Hell / Dunkel / Sonne
 * (the outdoor palette for direct sunlight).
 *
 * Three visible options instead of the old cycling icon, because the menu has
 * room for the words and an explicit choice is quicker than cycling. The icon
 * carries the choice as well, so the state never rests on colour alone.
 * `theme.ts` owns storage and the resolved `data-theme`; this component only
 * reports the chosen mode.
 */
export default function ThemeToggle() {
  const { t } = useTranslation();
  const [theme, setThemeState] = useState<Theme>(() => getTheme());

  /** The visible label of each choice. */
  const label = useMemo<Record<Theme, string>>(
    () => ({
      auto: t("ui:theme.auto"),
      light: t("ui:theme.light"),
      dark: t("ui:theme.dark"),
      sun: t("ui:theme.sun"),
    }),
    [t],
  );

  /** The tooltip: "Design: automatisch". */
  const title = useMemo<Record<Theme, string>>(
    () => ({
      auto: t("ui:theme.titleAuto"),
      light: t("ui:theme.titleLight"),
      dark: t("ui:theme.titleDark"),
      sun: t("ui:theme.titleSun"),
    }),
    [t],
  );

  return (
    <div aria-label={t("ui:theme.group")} className="themegroup" role="group">
      {THEME_ORDER.map((option) => {
        const Icon = ICON[option];
        const selected = option === theme;
        return (
          <button
            aria-pressed={selected}
            className={selected ? "sel" : undefined}
            key={option}
            onClick={() => {
              setTheme(option);
              setThemeState(option);
            }}
            title={title[option]}
            type="button"
          >
            <Icon className="themeicon" size={16} />
            <span>{label[option]}</span>
          </button>
        );
      })}
    </div>
  );
}

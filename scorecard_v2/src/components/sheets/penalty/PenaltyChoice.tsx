import type { PenaltySheetState } from "./usePenaltySheet";

/** The catalogue: search, the first five, and the rest on request. */
export function PenaltyChoice({ penalty }: { penalty: PenaltySheetState }) {
  const {
    posting,
    search,
    setSearch,
    searchRef,
    setExpanded,
    loading,
    loadError,
    matches,
    visible,
    hidden,
    selected,
    pickPenalty,
  } = penalty;
  return (
    <>
      <h3 className="sheetsection">Strafe suchen</h3>
      <input
        aria-label="Strafe suchen"
        autoComplete="off"
        className="sheetinput"
        disabled={posting}
        onChange={(event) => {
          setSearch(event.target.value);
          setExpanded(false);
        }}
        placeholder="Strafe eingeben …"
        ref={searchRef}
        type="search"
        value={search}
      />
      {loading ? (
        <p className="sheetnote" role="status">
          Strafen laden …
        </p>
      ) : loadError !== null ? (
        <p className="sheetwarn" role="alert">
          {loadError}
        </p>
      ) : matches.length === 0 ? (
        <p className="sheetnote" role="status">
          Keine Strafe gefunden.
        </p>
      ) : (
        <div aria-label="Strafen" className="penaltylist" role="group">
          {visible.map((penalty) => {
            const chosen = selected !== null && selected.name === penalty.name;
            return (
              <button
                aria-pressed={chosen}
                className={chosen ? "penalty sel" : "penalty"}
                disabled={posting}
                key={penalty.name}
                onClick={() => pickPenalty(penalty)}
                type="button"
              >
                <span className="penaltyname">
                  {penalty.name}
                  {penalty.short === undefined ? null : (
                    <span className="penaltyshort">{penalty.short}</span>
                  )}
                </span>
                <span className="penaltysub">{penalty.subtext}</span>
              </button>
            );
          })}
          {hidden > 0 ? (
            <button
              className="penaltymore"
              disabled={posting}
              onClick={() => setExpanded(true)}
              type="button"
            >
              Alle {matches.length} Strafen anzeigen
            </button>
          ) : null}
        </div>
      )}
    </>
  );
}

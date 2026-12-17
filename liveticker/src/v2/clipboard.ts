/**
 * Copy text to the clipboard, with the legacy textarea fallback for browsers
 * where the Clipboard API is missing or blocked (non-secure contexts, older
 * iOS). Returns whether the text made it.
 */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement("textarea");
    area.value = text;
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    return ok;
  }
}

export function getWidgetConfig() {
  const mount = document.getElementById("help-chat-react");
  const source = document.getElementById("help-chat") || mount;
  return source ? { ...source.dataset } : {};
}

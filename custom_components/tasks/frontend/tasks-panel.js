/* Tasks panel entry — loaded by panel_custom from PANEL_MODULE_URL.
 * Single source of truth for asset versioning: bump V together with
 * const.VERSION and every import below (sed-able pattern `?v=`). */
const V = "0.1.26";
window.tasksPanelCssUrl = `/tasks-assets/panel.css?v=${V}`;
await import(`./panel.js?v=${V}`);

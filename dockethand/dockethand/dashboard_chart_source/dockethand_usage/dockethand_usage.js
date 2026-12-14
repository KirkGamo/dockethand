// The charts on the Dockethand usage dashboard. The method answers System Managers only and picks
// the chart by the name the widget sends; the charts take no filters.
frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Dockethand usage"] = {
	method: "dockethand.usage.get_chart",
	filters: [],
};

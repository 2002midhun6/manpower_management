// Milestone 4 - extra buttons on the HRMS Leave Application form
frappe.ui.form.on("Leave Application", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.docstatus !== 0) return;

		const esc = frappe.utils.escape_html;
		const status = frm.doc.replacement_status;
		const is_hr = frappe.user.has_role(["HR Manager", "HR User", "System Manager"]);
		const is_am = frappe.user.has_role(["Allocation Manager", "System Manager"]);

		if (status === "Pending" || status === "AM Informed") {
			const lines = (frm.doc.clash_details || "").split("\n").map(esc).join("<br>");
			frm.dashboard.add_comment(
				`<b>${esc(frm.doc.employee_name)} has assigned work on these dates.</b><br>${lines}<br>
				Replacement status: <b>${esc(status)}</b>. Approval is blocked until a replacement is done.`,
				"orange",
				true
			);

			if (is_hr && status === "Pending") {
				frm.add_custom_button(__("Inform Allocation Manager"), () => {
					frappe
						.call("manpower_management.leave.inform_allocation_manager", {
							leave_application: frm.doc.name,
						})
						.then((r) => {
							const n = r.message.notified;
							frappe.show_alert({
								message: n
									? __("{0} Allocation Manager(s) notified", [n])
									: __("Marked as informed, but no user has the Allocation Manager role"),
								indicator: n ? "green" : "orange",
							});
							frm.reload_doc();
						});
				}).addClass("btn-primary");
			}

			if (is_am) {
				frm.add_custom_button(__("Replace Workers"), () => show_replace_dialog(frm));
			}
		} else if (status === "Replacement Done") {
			frm.dashboard.add_comment(
				__("Replacement done by the Allocation Manager. This leave can be approved."),
				"green",
				true
			);
		}
	},
});

function show_replace_dialog(frm) {
	frappe
		.call("manpower_management.leave.get_replacement_options", { leave_application: frm.doc.name })
		.then((r) => {
			const slots = r.message || [];
			if (!slots.length) {
				frappe.msgprint(__("No assigned work left on these dates."));
				frm.reload_doc();
				return;
			}

			const NONE = "__none__";
			const fields = [
				{
					fieldtype: "HTML",
					options: `<p>Pick a temporary worker for each slot. Choose <i>No replacement</i> to just remove
					${frappe.utils.escape_html(frm.doc.employee_name)} from that slot.</p>`,
				},
			];
			slots.forEach((s, i) => {
				fields.push({
					fieldname: `slot_${i}`,
					fieldtype: "Select",
					label: s.label,
					options: [
						...s.free.map((w) => ({ value: w.name, label: `${w.employee_name} (${w.name})` })),
						{ value: NONE, label: __("No replacement (remove worker)") },
					],
					default: s.free.length ? s.free[0].name : NONE,
				});
			});

			const d = new frappe.ui.Dialog({
				title: __("Replace {0}", [frm.doc.employee_name]),
				fields,
				size: "large",
				primary_action_label: __("Replace"),
				primary_action(values) {
					const replacements = slots.map((s, i) => ({
						assignment: s.assignment,
						employee: values[`slot_${i}`] === NONE ? "" : values[`slot_${i}`],
					}));
					frappe
						.call("manpower_management.leave.replace_workers", {
							leave_application: frm.doc.name,
							replacements,
						})
						.then((res) => {
							const out = res.message;
							d.hide();
							frappe.msgprint(
								__("Replaced: {0}, removed without replacement: {1}, still pending: {2}", [
									out.replaced,
									out.removed,
									out.remaining,
								])
							);
							frm.reload_doc();
						});
				},
			});
			d.show();
		});
}

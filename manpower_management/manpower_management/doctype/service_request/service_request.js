frappe.ui.form.on("Service Request", {
	refresh(frm) {
		// only show Cleaner / Car Washer in the Designation dropdown
		frm.set_query("designation", () => ({
			filters: { name: ["in", ["Cleaner", "Car Washer"]] },
		}));

		if (frm.is_new()) return;

		// new request -> the Allocation Manager accepts or rejects it first
		if (frm.doc.status === "Pending Approval") {
			frm.dashboard.set_headline(__("Waiting for the Allocation Manager to accept or reject this request."));
			if (frappe.user.has_role(["Allocation Manager", "System Manager"])) {
				frm.add_custom_button(__("Reject"), () => reject_request(frm));
				frm.add_custom_button(__("Accept"), () => accept_request(frm)).addClass("btn-primary");
			}
			return;
		}

		// still needs workers -> Assign
		if (["Open", "Partially Assigned"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Assign Workers"), () => show_assign_dialog(frm)).addClass(
				"btn-primary"
			);
		}
		// has workers -> Replace
		if (["Partially Assigned", "Assigned"].includes(frm.doc.status)) {
			const btn = frm.add_custom_button(__("Replace Worker"), () => show_replace_dialog(frm));
			if (frm.doc.status === "Assigned") btn.addClass("btn-primary");
		}
	},

	schedule_type(frm) {
		// clear values that don't apply to the chosen type
		if (frm.doc.schedule_type !== "Daily Routine") {
			frm.set_value("end_date", null);
		}
		if (frm.doc.schedule_type === "Full Day") {
			frm.set_value("from_time", null);
			frm.set_value("to_time", null);
		}
	},
});

function accept_request(frm) {
	frappe
		.call("manpower_management.allocation.accept_request", { service_request: frm.doc.name })
		.then(() => {
			frappe.show_alert({ message: __("Accepted. You can assign workers now."), indicator: "green" });
			frm.reload_doc();
		});
}

function reject_request(frm) {
	const d = new frappe.ui.Dialog({
		title: __("Reject request {0}?", [frm.doc.name]),
		fields: [
			{
				fieldtype: "HTML",
				options: `<div class="alert alert-danger" style="margin-bottom: 0">
					<b>${__("This cannot be undone.")}</b>
					${__("The request will be closed, no workers can be assigned to it, and the customer will have to send a new request.")}
				</div>`,
			},
			{
				fieldname: "reason",
				fieldtype: "Small Text",
				label: __("Reason (the customer will see this)"),
				reqd: 1,
			},
		],
		primary_action_label: __("Yes, reject"),
		primary_action(values) {
			frappe
				.call("manpower_management.allocation.reject_request", {
					service_request: frm.doc.name,
					reason: values.reason,
				})
				.then(() => {
					d.hide();
					frappe.show_alert({ message: __("Request rejected"), indicator: "red" });
					frm.reload_doc();
				});
		},
	});
	// red button: this is a destructive action
	d.get_primary_btn().removeClass("btn-primary").addClass("btn-danger");
	d.show();
}

function show_assign_dialog(frm) {
	if (frm.is_dirty()) {
		frappe.msgprint(__("Please save the request first."));
		return;
	}

	frappe
		.call("manpower_management.allocation.get_available_workers", {
			service_request: frm.doc.name,
		})
		.then((r) => {
			const data = r.message;
			const esc = frappe.utils.escape_html;

			const free = data.workers.filter((w) => w.free_days > 0);
			const busy = data.workers.filter((w) => w.free_days === 0);

			const summary = `
				<p>Need <b>${data.needed_per_day}</b> worker(s) per day for <b>${data.total_days}</b> day(s).
				Filled <b>${data.filled_total}</b> of <b>${data.needed_total}</b> worker-days.</p>`;

			const busy_html = busy.length
				? `<p class="text-muted">Not free:</p><ul class="text-muted">${busy
						.map((w) => `<li>${esc(w.employee_name)} - ${esc(w.busy[0])}</li>`)
						.join("")}</ul>`
				: "";

			const fields = [{ fieldtype: "HTML", options: summary }];
			if (free.length) {
				fields.push({
					fieldname: "employees",
					fieldtype: "MultiCheck",
					label: __("Free workers"),
					columns: 1,
					options: free.map((w) => ({
						value: w.employee,
						label:
							`${w.employee_name} (${w.employee}) - free ${w.free_days}/${data.total_days} day(s)` +
							(w.already_days ? ` - already on ${w.already_days} day(s)` : ""),
					})),
				});
			} else {
				fields.push({
					fieldtype: "HTML",
					options: `<p class="text-danger">No free ${esc(frm.doc.designation)} for this schedule.</p>`,
				});
			}
			fields.push({ fieldtype: "HTML", options: busy_html });

			const d = new frappe.ui.Dialog({
				title: __("Assign Workers - {0}", [frm.doc.name]),
				fields,
				primary_action_label: __("Assign"),
				primary_action(values) {
					const selected = values.employees || [];
					if (!selected.length) {
						frappe.msgprint(__("Select at least one worker."));
						return;
					}
					frappe
						.call("manpower_management.allocation.assign_workers", {
							service_request: frm.doc.name,
							employees: selected,
						})
						.then((res) => {
							const out = res.message;
							d.hide();
							let msg = `<p>Created <b>${out.created}</b> assignment(s). Request is now <b>${esc(out.status)}</b>.</p>`;
							if (out.skipped.length) {
								msg += `<p>Skipped:</p><ul>${out.skipped
									.map((s) => `<li>${esc(s)}</li>`)
									.join("")}</ul>`;
							}
							frappe.msgprint({ title: __("Assignment result"), message: msg });
							frm.reload_doc();
						});
				},
			});
			d.show();
		});
}

// Swap a worker on this request for a free worker of the same designation
function show_replace_dialog(frm) {
	if (frm.is_dirty()) {
		frappe.msgprint(__("Please save the request first."));
		return;
	}
	frappe
		.call("manpower_management.allocation.get_request_replacement_info", {
			service_request: frm.doc.name,
		})
		.then((r) => {
			const workers = r.message || [];
			if (!workers.length) {
				frappe.msgprint(__("No worker is assigned to this request yet."));
				return;
			}
			const esc = frappe.utils.escape_html;
			const multi_day = frm.doc.schedule_type === "Daily Routine";

			const candidate_options = (emp) => {
				const w = workers.find((x) => x.employee === emp);
				return (w ? w.candidates : []).map((c) => ({
					value: c.employee,
					label:
						`${c.employee_name} (${c.employee})` +
						(multi_day ? ` - free ${c.free_days}/${w.days} day(s)` : ""),
				}));
			};

			const first = workers[0].employee;
			const d = new frappe.ui.Dialog({
				title: __("Replace Worker - {0}", [frm.doc.name]),
				fields: [
					{
						fieldname: "old_employee",
						fieldtype: "Select",
						label: __("Current worker"),
						reqd: 1,
						options: workers.map((w) => ({
							value: w.employee,
							label: `${w.employee_name} (${w.employee})` + (multi_day ? ` - ${w.days} day(s)` : ""),
						})),
						default: first,
						onchange() {
							const opts = candidate_options(d.get_value("old_employee"));
							d.set_df_property("new_employee", "options", opts);
							d.set_value("new_employee", opts.length ? opts[0].value : "");
							d.get_field("no_free").$wrapper.toggle(!opts.length);
						},
					},
					{
						fieldname: "new_employee",
						fieldtype: "Select",
						label: __("New worker (free, same designation)"),
						reqd: 1,
						options: candidate_options(first),
					},
					{
						fieldname: "no_free",
						fieldtype: "HTML",
						options: `<p class="text-danger">${__("No free {0} for this worker's days.", [
							esc(frm.doc.designation),
						])}</p>`,
					},
					{
						fieldname: "from_date",
						fieldtype: "Date",
						label: __("Replace from date"),
						description: __("Days before this date keep the current worker"),
						default: frm.doc.start_date,
						hidden: multi_day ? 0 : 1,
					},
					{ fieldname: "reason", fieldtype: "Data", label: __("Reason (optional)") },
				],
				primary_action_label: __("Replace"),
				primary_action(values) {
					if (!values.new_employee) {
						frappe.msgprint(__("No free worker to replace with."));
						return;
					}
					frappe
						.call("manpower_management.allocation.replace_on_request", {
							service_request: frm.doc.name,
							old_employee: values.old_employee,
							new_employee: values.new_employee,
							from_date: multi_day ? values.from_date : null,
							reason: values.reason,
						})
						.then((res) => {
							const out = res.message;
							d.hide();
							let msg = `<p>Replaced on <b>${out.replaced}</b> day(s).</p>`;
							if (out.skipped.length) {
								msg += `<p>Skipped (new worker not free, current worker stays):</p><ul>${out.skipped
									.map((s) => `<li>${esc(s)}</li>`)
									.join("")}</ul>`;
							}
							frappe.msgprint({ title: __("Replace Worker"), message: msg });
							frm.reload_doc();
						});
				},
			});
			d.show();
			d.get_field("no_free").$wrapper.toggle(!candidate_options(first).length);
			if (candidate_options(first).length) d.set_value("new_employee", candidate_options(first)[0].value);
		});
}

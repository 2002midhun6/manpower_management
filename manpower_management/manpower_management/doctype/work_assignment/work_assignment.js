frappe.ui.form.on("Work Assignment", {
	refresh(frm) {
		// only list FREE employees with the designation the request needs
		// (hides anyone already working at that time or on approved leave)
		frm.set_query("employee", () => ({
			query: "manpower_management.allocation.free_employee_query",
			filters: {
				service_request: frm.doc.service_request,
				date: frm.doc.date,
				exclude: frm.is_new() ? "" : frm.doc.name, // a saved record doesn't block itself
			},
		}));
		// only accepted, not finished requests
		frm.set_query("service_request", () => ({
			filters: { status: ["not in", ["Pending Approval", "Rejected", "Completed", "Cancelled"]] },
		}));
		limit_date_to_request(frm, false);

		if (!frm.is_new() && frm.doc.status === "Assigned") {
			frm.add_custom_button(__("Replace Worker"), () => show_replace_dialog(frm)).addClass(
				"btn-primary"
			);
		}

		// "Replacing" can only be chosen on a new record; saved records just show it
		frm.set_df_property("replaces", "read_only", frm.is_new() ? 0 : 1);
		frm.set_query("replaces", () => ({
			filters: {
				service_request: frm.doc.service_request,
				date: frm.doc.date,
				status: "Assigned",
			},
		}));
		check_day_full(frm);
	},

	service_request(frm) {
		// From/To Time are filled by fetch_from; here we fill the date
		limit_date_to_request(frm, true);
		check_day_full(frm);
	},

	date(frm) {
		check_day_full(frm);
	},
});

// New record on a day that is already full -> must pick who is being replaced
function check_day_full(frm) {
	const show_section = (on) => {
		frm.toggle_display("replacement_section", on);
		frm.toggle_display("leave_application", !!frm.doc.leave_application);
		frm.toggle_display("replaced_by", !!frm.doc.replaced_by);
	};

	if (!frm.is_new()) {
		show_section(!!(frm.doc.replaces || frm.doc.replaced_by || frm.doc.leave_application));
		return;
	}
	frm.set_intro("");
	if (!frm.doc.service_request || !frm.doc.date) {
		show_section(false);
		return;
	}

	frappe
		.call("manpower_management.allocation.get_day_status", {
			service_request: frm.doc.service_request,
			date: frm.doc.date,
		})
		.then((r) => {
			const { needed, assigned, full } = r.message;
			show_section(full);
			frm.toggle_reqd("replaces", full);

			if (!full) {
				if (frm.doc.replaces) frm.set_value("replaces", null);
				frm.set_intro(
					__("{0} of {1} worker(s) assigned on this day. You can add a worker.", [
						assigned.length,
						needed,
					]),
					"green"
				);
				return;
			}

			const names = assigned.map((a) => frappe.utils.escape_html(a.employee_name)).join(", ");
			frm.set_intro(
				__(
					"This day is full ({0} of {1}): {2}. Choose who you are <b>Replacing</b>; they will be marked Replaced when you save.",
					[assigned.length, needed, names]
				),
				"blue"
			);
			// only one worker on the day -> fill it in
			if (assigned.length === 1 && frm.doc.replaces !== assigned[0].name) {
				frm.set_value("replaces", assigned[0].name);
			}
		});
}

// Date picker only allows days inside the request (Start Date .. End Date)
function limit_date_to_request(frm, set_default) {
	if (!frm.doc.service_request) return;

	frappe.db
		.get_value("Service Request", frm.doc.service_request, ["start_date", "end_date"])
		.then((r) => {
			const { start_date, end_date } = r.message || {};
			if (!start_date) return;

			const out_of_range =
				!frm.doc.date || frm.doc.date < start_date || frm.doc.date > (end_date || start_date);
			if (set_default && out_of_range) {
				frm.set_value("date", start_date);
			}

			const picker = frm.fields_dict.date.datepicker;
			if (picker) {
				picker.update({
					minDate: frappe.datetime.str_to_obj(start_date),
					maxDate: frappe.datetime.str_to_obj(end_date || start_date),
				});
			}
		});
}

// Replace the worker on this slot with a free worker of the same designation
function show_replace_dialog(frm) {
	if (frm.is_dirty()) {
		frappe.msgprint(__("Please save first."));
		return;
	}
	frappe
		.call("manpower_management.allocation.get_replacement_candidates", {
			work_assignment: frm.doc.name,
		})
		.then((r) => {
			const { free, later_days } = r.message;
			const esc = frappe.utils.escape_html;

			if (!free.length) {
				frappe.msgprint(
					__("No free {0} on {1} ({2} - {3}).", [
						esc(frm.doc.designation),
						frappe.datetime.str_to_user(frm.doc.date),
						frm.doc.from_time,
						frm.doc.to_time,
					])
				);
				return;
			}

			const fields = [
				{
					fieldtype: "HTML",
					options: `<p>Replace <b>${esc(frm.doc.employee_name)}</b> on
						<b>${frappe.datetime.str_to_user(frm.doc.date)}</b>
						(${frm.doc.from_time} - ${frm.doc.to_time}) with a free ${esc(frm.doc.designation)}.</p>`,
				},
				{
					fieldname: "new_employee",
					fieldtype: "Select",
					label: __("New worker"),
					reqd: 1,
					options: free.map((w) => ({ value: w.name, label: `${w.employee_name} (${w.name})` })),
					default: free[0].name,
				},
				{ fieldname: "reason", fieldtype: "Data", label: __("Reason (optional)") },
			];
			if (later_days) {
				fields.push({
					fieldname: "apply_to_later_days",
					fieldtype: "Check",
					label: __("Also replace {0} on the {1} later day(s) of this request", [
						esc(frm.doc.employee_name),
						later_days,
					]),
				});
			}

			const d = new frappe.ui.Dialog({
				title: __("Replace Worker"),
				fields,
				primary_action_label: __("Replace"),
				primary_action(values) {
					frappe
						.call("manpower_management.allocation.replace_assignment", {
							work_assignment: frm.doc.name,
							new_employee: values.new_employee,
							apply_to_later_days: values.apply_to_later_days ? 1 : 0,
							reason: values.reason,
						})
						.then((res) => {
							const out = res.message;
							d.hide();
							let msg = `<p>Replaced on <b>${out.replaced}</b> day(s).</p>`;
							if (out.skipped.length) {
								msg += `<p>Skipped (new worker not free):</p><ul>${out.skipped
									.map((s) => `<li>${esc(s)}</li>`)
									.join("")}</ul>`;
							}
							frappe.msgprint({ title: __("Replace Worker"), message: msg });
							frm.reload_doc();
						});
				},
			});
			d.show();
		});
}

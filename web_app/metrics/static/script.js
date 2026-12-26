document.addEventListener('submit', async event => {
	const form = event.target.closest('form[data-async-mutation]');
	if (!form) return;
	event.preventDefault();
	const submitButton = event.submitter;
	if (submitButton?.dataset.confirm && !confirm(submitButton.dataset.confirm)) return;
	const deletedSubplots = form.querySelectorAll('[name=subplot_delete]:checked').length;
	if (deletedSubplots && !confirm(`Delete ${deletedSubplots} subplot(s) and all of their data points? This cannot be undone.`)) return;
	const action = submitButton?.hasAttribute('formaction') ? submitButton.formAction : form.action;
	if (submitButton) submitButton.disabled = true;
	try {
		await refreshPageContent(action, { method: form.method, body: new FormData(form) });
	} catch (error) {
		if (submitButton) submitButton.disabled = false;
		alert(error.message);
	}
});

document.addEventListener('click', event => {
	const addButton = event.target.closest('[data-add-subplot]');
	if (addButton) {
		const editor = addButton.closest('[data-subplot-editor]');
		const row = editor.querySelector('[data-subplot-row-template]').content.firstElementChild.cloneNode(true);
		editor.querySelector('[data-subplot-rows]').append(row);
		row.querySelector('input[type=text]').focus();
		return;
	}
	const removeButton = event.target.closest('[data-remove-subplot-row]');
	if (removeButton) removeButton.closest('.input-group').remove();
});

document.addEventListener('show.bs.modal', event => {
	const modal = event.target;
	if (!modal.matches('[data-edit-data-point-modal]') || !event.relatedTarget) return;
	const point = event.relatedTarget.dataset;
	const form = modal.querySelector('form');
	form.elements.index.value = point.index;
	form.elements.original_date.value = point.originalDate;
	form.elements.value.value = point.value;
	form.elements.date.value = point.date;
	form.elements.note.value = point.note;
	const subplotSelect = form.querySelector('select[name=subplot]');
	if (subplotSelect) subplotSelect.value = point.subplot;
});

document.addEventListener('shown.bs.modal', event => {
	event.target.querySelector('[data-initial-focus]')?.focus();
});

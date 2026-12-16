async function refreshMetricsPage(url, options = {}) {
	const expandedIds = [...document.querySelectorAll('#app-main-content .accordion-collapse.show')].map(el => el.id);
	const response = await fetch(url, options);
	if (!response.ok) throw new Error('The metric update could not be saved.');

	const nextDocument = new DOMParser().parseFromString(await response.text(), 'text/html');
	const nextMain = nextDocument.getElementById('app-main-content');
	const nextModals = nextDocument.getElementById('app-actions-modals');
	const nextFlash = nextDocument.getElementById('app-flash-messages');
	if (!nextMain || !nextModals || !nextFlash) throw new Error('The updated metrics could not be displayed.');

	document.getElementById('app-main-content').replaceWith(nextMain);
	document.getElementById('app-actions-modals').replaceWith(nextModals);
	document.getElementById('app-flash-messages').replaceWith(nextFlash);
	document.querySelectorAll('.modal-backdrop').forEach(el => el.remove());
	document.body.classList.remove('modal-open');
	document.body.style.removeProperty('padding-right');
	document.body.style.removeProperty('overflow');
	expandedIds.forEach(id => {
		const collapse = document.getElementById(id);
		if (collapse) bootstrap.Collapse.getOrCreateInstance(collapse, { toggle: false }).show();
	});
}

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
		await refreshMetricsPage(action, { method: form.method, body: new FormData(form) });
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

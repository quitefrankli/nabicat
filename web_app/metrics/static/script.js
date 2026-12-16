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
	const action = submitButton?.hasAttribute('formaction') ? submitButton.formAction : form.action;
	if (submitButton) submitButton.disabled = true;
	try {
		await refreshMetricsPage(action, { method: form.method, body: new FormData(form) });
	} catch (error) {
		if (submitButton) submitButton.disabled = false;
		alert(error.message);
	}
});

function syncSubplotField(field) {
	const select = field.querySelector('[data-subplot-select]');
	const newInput = field.querySelector('[data-subplot-new-input]');
	const isNew = select.selectedOptions[0].hasAttribute('data-new-subplot');
	// Only one control may submit the "subplot" field.
	select.name = isNew ? '' : 'subplot';
	newInput.disabled = !isNew;
	newInput.required = isNew;
	newInput.classList.toggle('d-none', !isNew);
	if (isNew) newInput.focus();
}

document.addEventListener('change', event => {
	if (!event.target.matches('[data-subplot-select]')) return;
	syncSubplotField(event.target.closest('[data-subplot-field]'));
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
	const field = form.querySelector('[data-subplot-field]');
	field.querySelector('[data-subplot-select]').value = point.subplot;
	field.querySelector('[data-subplot-new-input]').value = '';
	syncSubplotField(field);
});

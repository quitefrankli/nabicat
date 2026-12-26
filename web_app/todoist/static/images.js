// Images on goals and progress entries: attaching them to forms, loading thumbnails and viewing them.

const goalImageUrl = id => `/todoist/images/${id}.webp`;

// ---- Attaching. A form's file input holds the images it will submit, so FormData(form) just works.

const attachedImages = new WeakMap(); // file input -> its Files

function initImageField(field) {
	field.dataset.ready = 'true';
	attachedImages.set(field.querySelector('input[type="file"]'), []);
	const previews = field.querySelector('[data-image-previews]');
	previews.replaceChildren(...field.dataset.storedImages.split(',').filter(Boolean).map(id => {
		const tile = imagePreview(goalImageUrl(id), 'stored image', () => {
			const removal = document.createElement('input');
			removal.type = 'hidden';
			removal.name = 'remove_images';
			removal.value = id;
			tile.replaceWith(removal);
			updateImageField(field);
		});
		return tile;
	}));
	setImages(field, []);
}

function imagePreview(url, label, onRemove) {
	const tile = document.createElement('div');
	tile.className = 'goal-image-preview';
	const image = document.createElement('img');
	image.src = url;
	image.alt = '';
	const button = document.createElement('button');
	button.type = 'button';
	button.setAttribute('aria-label', `Remove ${label}`);
	button.innerHTML = '<i class="bi bi-x-lg"></i>';
	button.addEventListener('click', () => onRemove());
	tile.append(image, button);
	return tile;
}

function setImages(field, files) {
	const input = field.querySelector('input[type="file"]');
	const transfer = new DataTransfer();
	files.forEach(file => transfer.items.add(file));
	input.files = transfer.files;
	attachedImages.set(input, files);

	const previews = field.querySelector('[data-image-previews]');
	previews.querySelectorAll('[data-attached]').forEach(tile => {
		URL.revokeObjectURL(tile.querySelector('img').src);
		tile.remove();
	});
	files.forEach((file, index) => {
		const tile = imagePreview(URL.createObjectURL(file), `attached image ${index + 1}`, () => {
			setImages(field, files.filter(other => other !== file));
		});
		tile.dataset.attached = '';
		previews.append(tile);
	});
	showImageError(field, '');
	updateImageField(field);
}

// Progress needs text only while it has no image.
function updateImageField(field) {
	const previews = field.querySelector('[data-image-previews]');
	const hasImages = previews.querySelector('.goal-image-preview') !== null;
	previews.hidden = !hasImages;
	const text = field.closest('form').querySelector('[data-text-or-image]');
	if (text) text.required = !hasImages;
}

function showImageError(field, message) {
	const error = field.querySelector('[data-image-error]');
	error.textContent = message;
	error.hidden = !message;
}

function addImages(field, added) {
	if (!field.dataset.ready) initImageField(field);
	const input = field.querySelector('input[type="file"]');
	const files = [...attachedImages.get(input), ...added];
	const maxCount = Number(field.dataset.maxCount);
	const maxBytes = Number(field.dataset.maxBytes);
	let error = '';
	if (added.some(file => !input.accept.split(',').includes(file.type))) {
		error = 'Only PNG, JPEG and WebP images can be attached';
	} else if (files.length > maxCount) {
		error = `Attach at most ${maxCount} images at a time`;
	} else if (files.reduce((total, file) => total + file.size, 0) > maxBytes) {
		error = `Attach at most ${maxBytes / (1024 * 1024)} MB of images at a time`;
	}
	// A rejected choice leaves what was attached before; choosing files replaced the input's own list.
	setImages(field, error ? attachedImages.get(input) : files);
	showImageError(field, error);
}

document.addEventListener('change', event => {
	const field = event.target.closest('[data-image-field]');
	if (field && event.target.type === 'file') addImages(field, [...event.target.files]);
});

document.addEventListener('paste', event => {
	const field = event.target.closest?.('form')?.querySelector('[data-image-field]');
	const images = [...event.clipboardData.files].filter(file => file.type.startsWith('image/'));
	// Spreadsheets and documents copy a picture of the text along with it; the text is what was meant.
	if (!field || !images.length || event.clipboardData.types.includes('text/plain')) return;
	event.preventDefault();
	addImages(field, images);
});

document.addEventListener('show.bs.modal', event => {
	const field = event.target.querySelector('[data-image-field]');
	if (!field) return;
	const stored = event.relatedTarget?.dataset.logImages;
	if (stored !== undefined) field.dataset.storedImages = stored; // the shared progress modal
	if (stored !== undefined || !field.dataset.ready) initImageField(field);
});

// ---- Thumbnails load one after another once visible, so images in collapsed goals are never requested.

const thumbnailQueue = [];
let thumbnailsLoading = false;
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

const thumbnailObserver = new IntersectionObserver(entries => {
	entries.filter(entry => entry.isIntersecting).forEach(({ target }) => {
		thumbnailObserver.unobserve(target);
		thumbnailQueue.push(target);
	});
	loadThumbnails();
});

function loadImage(image, url) {
	return new Promise((resolve, reject) => {
		image.onload = resolve;
		image.onerror = reject;
		image.src = url;
	});
}

async function loadThumbnails() {
	if (thumbnailsLoading) return;
	thumbnailsLoading = true;
	const { imageStaggerMs, imageMaxRetries, imageRetryDelayMs } = document.getElementById('goals-container').dataset;
	while (thumbnailQueue.length) {
		const image = thumbnailQueue.shift();
		if (!image.isConnected) continue;
		for (let attempt = 0; attempt <= Number(imageMaxRetries); attempt += 1) {
			try {
				await loadImage(image, attempt ? `${image.dataset.imageSrc}?retry=${attempt}` : image.dataset.imageSrc);
				break;
			} catch {
				if (attempt === Number(imageMaxRetries)) image.closest('.goal-image').classList.add('is-unavailable');
				else await wait(Number(imageRetryDelayMs));
			}
		}
		await wait(Number(imageStaggerMs));
	}
	thumbnailsLoading = false;
}

function observeGoalImages() {
	document.querySelectorAll('img[data-image-src]:not([data-observed])').forEach(image => {
		image.dataset.observed = '';
		thumbnailObserver.observe(image);
	});
}

document.addEventListener('DOMContentLoaded', observeGoalImages);

// ---- Viewer

document.addEventListener('show.bs.modal', event => {
	if (event.target.id !== 'goalImageModal') return;
	const url = event.relatedTarget.dataset.imageUrl;
	event.target.querySelector('[data-image-viewed]').src = url;
	event.target.querySelector('[data-image-full-size]').href = url;
});

document.addEventListener('hidden.bs.modal', event => {
	if (event.target.id === 'goalImageModal') event.target.querySelector('[data-image-viewed]').removeAttribute('src');
});

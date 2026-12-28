class MapView {
    constructor({ visitors, paths }) {
        this.visitors = visitors;
        this.paths = paths;
        this.country = null;
        this.filters = document.getElementById('map-filters');
        this.listEl = document.getElementById('map-list');
        this.chartCanvas = document.getElementById('map-hit-chart');
        this.chartRange = document.getElementById('map-chart-range');
        this.chartTooltip = document.getElementById('map-chart-tooltip');
        this.chartBars = [];
        this.markers = new Map();

        this.createMap();
        this.filters.addEventListener('input', () => this.update());
        this.filters.addEventListener('submit', e => e.preventDefault());
        this.listEl.addEventListener('click', e => this.selectRow(e.target.closest('.map-list-row')));
        this.chartCanvas.addEventListener('mousemove', e => this.showChartTooltip(e));
        this.chartCanvas.addEventListener('mouseleave', () => this.hideChartTooltip());
        window.addEventListener('resize', () => this.renderChart(this.series));
        this.update();
    }

    createMap() {
        this.map = L.map('client-map', { minZoom: 1, maxZoom: 7 }).setView([20, 0], 2);
        const countries = JSON.parse(document.getElementById('map-countries-data').textContent);
        L.geoJSON(countries, {
            attribution: 'Natural Earth',
            style: { color: '#87A878', weight: 1, fillColor: '#FAF9F6', fillOpacity: 1 },
        }).bindTooltip(country => this.esc(country.feature.properties.name), { sticky: true }).addTo(this.map);
        this.layer = L.layerGroup().addTo(this.map);
    }

    // '*' matches anything; text without it matches anywhere when `partial`.
    matcher(pattern, partial = false) {
        const source = pattern.split('*').map(part => part.replace(/[.+?^${}()|[\]\\]/g, '\\$&')).join('.*');
        return new RegExp(partial && !pattern.includes('*') ? source : `^${source}$`);
    }

    /** Visitors passing every filter but the country, each with the hits that match the path. */
    matchingVisitors({ kind, path, minimum, excluded }) {
        const pathMatcher = this.matcher(path.trim(), true);
        const pathMatches = this.paths.map(value => pathMatcher.test(value));
        const excludedMatchers = excluded.split(',').map(ip => ip.trim()).filter(Boolean).map(ip => this.matcher(ip));
        const matching = this.visitors
            .map(visitor => ({ visitor, hits: visitor.hits.filter(([, index]) => pathMatches[index]) }))
            .filter(({ visitor, hits }) => hits.length >= Math.max(1, Number(minimum))
                && !excludedMatchers.some(matcher => matcher.test(visitor.ip)))
            .sort((a, b) => b.hits.length - a.hits.length);
        const shown = matching.filter(({ visitor }) => kind === 'all' || visitor.bot === (kind === 'bots'));
        const hiddenBots = kind === 'people' ? matching.length - shown.length : 0;
        return { shown, hiddenBots };
    }

    update() {
        const filters = Object.fromEntries(new FormData(this.filters));
        const { shown, hiddenBots } = this.matchingVisitors(filters);
        const countries = new Map();
        shown.forEach(({ visitor }) => {
            const country = this.countryOf(visitor);
            countries.set(country, (countries.get(country) || 0) + 1);
        });
        if (!countries.has(this.country)) this.country = null;
        const selected = shown.filter(({ visitor }) => !this.country || this.countryOf(visitor) === this.country);

        const show = (id, value) => { document.getElementById(id).textContent = this.formatNumber(value); };
        show('map-visitors', selected.length);
        show('map-countries', new Set(selected.filter(({ visitor }) => visitor.location)
            .map(({ visitor }) => visitor.location.country)).size);
        show('map-requests', selected.reduce((total, { hits }) => total + hits.length, 0));
        show('map-bots-hidden', hiddenBots);

        this.renderMarkers(selected);
        this.renderList(countries, selected);
        this.series = this.buildSeries(selected, filters.interval);
        this.renderChart(this.series);
    }

    renderMarkers(selected) {
        this.layer.clearLayers();
        this.markers.clear();
        const located = selected.filter(({ visitor }) => visitor.location);
        located.forEach(({ visitor, hits }) => {
            const { lat, lon } = visitor.location;
            const marker = L.circleMarker([lat, lon], {
                radius: Math.max(6, Math.min(28, 5 + Math.sqrt(hits.length) * 2.2)),
                color: '#2D4A3E',
                weight: 1.5,
                fillColor: visitor.bot ? '#8A9A8A' : '#E07A5F',
                fillOpacity: 0.72,
            }).bindPopup(() => this.popupHtml(visitor, hits)).addTo(this.layer);
            this.markers.set(visitor.ip, marker);
        });
        if (located.length) {
            const bounds = located.map(({ visitor: { location } }) => [location.lat, location.lon]);
            this.map.fitBounds(bounds, { padding: [28, 28], maxZoom: 5 });
        }
    }

    renderList(countries, selected) {
        const row = (attributes, title, detail, count) => `
            <button type="button" class="map-list-row" ${attributes}>
                <span class="map-list-main"><strong>${this.esc(title)}</strong><span>${this.esc(detail)}</span></span>
                <span class="map-list-count">${this.formatNumber(count)}</span>
            </button>`;
        const countryRows = [...countries]
            .sort((a, b) => b[1] - a[1])
            .map(([country, count]) => row(
                `data-country="${this.esc(country)}" aria-pressed="${country === this.country}"`, country, '', count));
        const visitorRows = selected.map(({ visitor, hits }) => row(
            `data-ip="${this.esc(visitor.ip)}"`, visitor.ip,
            [visitor.bot ? 'Likely bot' : '', this.placeOf(visitor)].filter(Boolean).join(' · '), hits.length));
        this.listEl.innerHTML = selected.length
            ? `<h2>Visitors by country</h2>${countryRows.join('')}<h2>Requests by visitor</h2>${visitorRows.join('')}`
            : '<div class="map-note">No visitors match these filters.</div>';
    }

    selectRow(row) {
        if (!row) return;
        if (row.dataset.country) {
            this.country = row.dataset.country === this.country ? null : row.dataset.country;
            this.update();
            return;
        }
        const marker = this.markers.get(row.dataset.ip);
        if (marker) {
            this.map.setView(marker.getLatLng(), 6, { animate: false });
            marker.openPopup();
        }
    }

    popupHtml(visitor, hits) {
        const { location } = visitor;
        const visits = new Map();
        visitor.hits.forEach(([, index]) => visits.set(index, (visits.get(index) || 0) + 1));
        const topPaths = [...visits]
            .sort((a, b) => b[1] - a[1])
            .slice(0, 5)
            .map(([index, count]) => `<li>${this.esc(this.paths[index])} (${this.formatNumber(count)})</li>`);
        const times = hits.map(([time]) => time);
        const when = time => this.esc(new Date(time * 1000).toLocaleString());
        const signs = [...visitor.signs, location.proxy ? 'Uses a proxy or VPN' : ''].filter(Boolean);
        return `
            <div class="map-popup">
                <strong>${this.esc(visitor.ip)}</strong>
                <div>${this.esc(this.placeOf(visitor))}</div>
                <div>${this.esc(location.isp)}</div>
                ${visitor.users.length ? `<div>Signed in as ${this.esc(visitor.users.join(', '))}</div>` : ''}
                <div>${this.formatNumber(hits.length)} requests</div>
                <div>${when(times.reduce((a, b) => Math.min(a, b)))} to ${when(times.reduce((a, b) => Math.max(a, b)))}</div>
                ${signs.length ? `<div class="map-popup-flags">${this.esc(signs.join(' / '))}</div>` : ''}
                <ul>${topPaths.join('')}</ul>
            </div>`;
    }

    countryOf(visitor) {
        return visitor.location?.country || 'Unknown location';
    }

    placeOf({ location }) {
        return location
            ? [location.city, location.region, location.country].filter(Boolean).join(', ')
            : 'Unknown location';
    }

    esc(value) {
        const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
        return String(value).replace(/[&<>"']/g, char => entities[char]);
    }

    formatNumber(value) {
        return value.toLocaleString();
    }

    buildSeries(selected, interval) {
        let first = Infinity;
        let last = -Infinity;
        selected.forEach(({ hits }) => hits.forEach(([time]) => {
            first = Math.min(first, time * 1000);
            last = Math.max(last, time * 1000);
        }));
        const bucket = interval || (last - first > 4 * 24 * 60 * 60 * 1000 ? 'day' : 'hour');
        const floor = time => {
            const date = new Date(time);
            return bucket === 'day' ? date.setHours(0, 0, 0, 0) : date.setMinutes(0, 0, 0);
        };
        const next = time => {
            const date = new Date(time);
            // Days are not always 24 hours long.
            return bucket === 'day' ? date.setDate(date.getDate() + 1) : time + 60 * 60 * 1000;
        };
        const buckets = new Map();
        if (selected.length) {
            for (let time = floor(first); time <= last; time = next(time)) {
                buckets.set(time, { time, count: 0, ips: new Map() });
            }
        }
        selected.forEach(({ visitor, hits }) => hits.forEach(([time]) => {
            const point = buckets.get(floor(time * 1000));
            point.count += 1;
            point.ips.set(visitor.ip, (point.ips.get(visitor.ip) || 0) + 1);
        }));
        return { bucket, points: [...buckets.values()] };
    }

    renderChart(series) {
        const points = series.points;
        const ctx = this.chartCanvas.getContext('2d');
        const rect = this.chartCanvas.getBoundingClientRect();
        const dpr = window.devicePixelRatio || 1;
        const width = Math.max(320, Math.floor(rect.width || this.chartCanvas.clientWidth || 320));
        const height = Math.max(120, Math.floor(rect.height || 150));
        this.chartCanvas.width = width * dpr;
        this.chartCanvas.height = height * dpr;
        this.chartBars = [];
        this.hideChartTooltip();
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, width, height);

        if (!points.length) {
            this.chartRange.textContent = 'no hits';
            ctx.fillStyle = '#8A9A8A';
            ctx.font = '13px Nunito, sans-serif';
            ctx.textAlign = 'center';
            ctx.fillText('No matching hits over time', width / 2, height / 2);
            return;
        }

        const counts = points.map(p => Number(p.count || 0));
        const max = Math.max(1, ...counts);
        const pad = { left: 42, right: 14, top: 14, bottom: 28 };
        const plotW = width - pad.left - pad.right;
        const plotH = height - pad.top - pad.bottom;
        const barGap = points.length > 60 ? 1 : 2;
        const barW = Math.max(2, plotW / points.length - barGap);

        ctx.strokeStyle = 'rgba(135, 168, 120, 0.28)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        for (let i = 0; i <= 3; i++) {
            const y = pad.top + (plotH * i / 3);
            ctx.moveTo(pad.left, y);
            ctx.lineTo(width - pad.right, y);
        }
        ctx.stroke();

        ctx.fillStyle = '#6B8E5A';
        points.forEach((point, index) => {
            const value = Number(point.count || 0);
            const x = pad.left + index * (plotW / points.length) + barGap / 2;
            const h = Math.max(value ? 2 : 0, (value / max) * plotH);
            const y = pad.top + plotH - h;
            ctx.fillRect(x, y, barW, h);
            this.chartBars.push({ x, y, w: barW, h, point, bucket: series.bucket });
        });

        ctx.fillStyle = '#5A6B5A';
        ctx.font = '11px Nunito, sans-serif';
        ctx.textAlign = 'right';
        ctx.fillText(this.formatNumber(max), pad.left - 8, pad.top + 4);
        ctx.fillText('0', pad.left - 8, pad.top + plotH);

        const first = new Date(points[0].time);
        const last = new Date(points[points.length - 1].time);
        const labelOptions = series.bucket === 'day'
            ? { month: 'short', day: 'numeric' }
            : { month: 'short', day: 'numeric', hour: 'numeric' };
        ctx.textAlign = 'left';
        ctx.fillText(first.toLocaleString([], labelOptions), pad.left, height - 8);
        ctx.textAlign = 'right';
        ctx.fillText(last.toLocaleString([], labelOptions), width - pad.right, height - 8);
        this.chartRange.textContent = `${points.length} ${series.bucket} buckets`;
    }

    showChartTooltip(e) {
        const rect = this.chartCanvas.getBoundingClientRect();
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;
        const hit = this.chartBars.find(bar =>
            x >= bar.x && x <= bar.x + bar.w && y >= Math.min(bar.y, bar.y + bar.h) && y <= bar.y + bar.h
        );
        if (!hit) {
            this.hideChartTooltip();
            return;
        }

        const when = new Date(hit.point.time);
        const dateOptions = hit.bucket === 'day'
            ? { weekday: 'short', year: 'numeric', month: 'short', day: 'numeric' }
            : { weekday: 'short', year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric' };
        const ips = [...hit.point.ips].sort((a, b) => b[1] - a[1]);
        const ipRows = ips
            .slice(0, 8)
            .map(([ip, count]) => `<div><code>${this.esc(ip)}</code><span>${this.formatNumber(count)}</span></div>`)
            .join('');
        const more = ips.length > 8 ? '<div class="map-tooltip-muted">More IPs hidden</div>' : '';
        this.chartTooltip.innerHTML = `
            <strong>${this.esc(when.toLocaleString([], dateOptions))}</strong>
            <div class="map-tooltip-total">${this.formatNumber(hit.point.count)} hits</div>
            <div class="map-tooltip-ips">${ipRows || '<div class="map-tooltip-muted">No IP details</div>'}${more}</div>`;
        this.chartTooltip.style.display = 'block';
        const tooltipW = this.chartTooltip.offsetWidth || 220;
        const tooltipH = this.chartTooltip.offsetHeight || 120;
        const left = Math.min(rect.width - tooltipW - 8, Math.max(8, x + 12));
        const top = Math.min(rect.height - tooltipH - 8, Math.max(8, y - tooltipH - 10));
        this.chartTooltip.style.left = `${left}px`;
        this.chartTooltip.style.top = `${top}px`;
    }

    hideChartTooltip() {
        this.chartTooltip.style.display = 'none';
    }
}

new MapView(JSON.parse(document.getElementById('map-data').textContent));

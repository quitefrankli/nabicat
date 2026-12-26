document.addEventListener('click', event => {
    const button = event.target.closest('[data-chart-months]');
    if (!button) return;
    const chart = button.closest('[data-time-chart]');
    const plot = chart.querySelector('.js-plotly-plot');
    const months = Number(button.dataset.chartMonths);

    if (months) {
        const end = new Date();
        end.setHours(24, 0, 0, 0);
        const start = new Date(end);
        start.setMonth(start.getMonth() - months);
        Plotly.relayout(plot, { 'xaxis.range': [start, end] });
    } else {
        Plotly.relayout(plot, { 'xaxis.autorange': true });
    }
    chart.querySelectorAll('[data-chart-months]').forEach(option => {
        option.classList.toggle('active', option === button);
        option.setAttribute('aria-pressed', option === button);
    });
});

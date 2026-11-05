// Keeps the place counts on the activity list live by polling a small JSON endpoint.
(function () {
    var table = document.getElementById('activity-table');
    if (!table) {
        return;
    }
    var url = table.getAttribute('data-availability-url');

    function setText(selector, text) {
        var element = table.querySelector(selector);
        if (element) {
            element.textContent = text;
        }
    }

    function refresh() {
        if (document.hidden) {
            return;
        }
        fetch(url, { credentials: 'same-origin' })
            .then(function (response) { return response.ok ? response.json() : []; })
            .then(function (rows) {
                rows.forEach(function (row) {
                    setText('.js-free[data-id="' + row.id + '"]', row.free_seats + ' of ' + row.capacity);
                    setText('.js-waiting[data-id="' + row.id + '"]', row.waitlist_length);
                    setText('.js-action[data-id="' + row.id + '"]', row.free_seats === 0 ? 'Join waiting list' : 'Book');
                });
            })
            .catch(function () { /* offline: keep showing the last figures */ });
    }

    setInterval(refresh, 5000);
})();

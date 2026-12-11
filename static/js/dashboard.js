document.addEventListener('DOMContentLoaded', function () {
    const sidebar = document.querySelector('.sidebar');
    const toggle = document.querySelector('.sidebar-toggle');
    if (toggle && sidebar) {
        toggle.addEventListener('click', () => {
            sidebar.classList.toggle('hidden');
            sidebar.classList.toggle('active');
        });
    }

    const messages = document.querySelectorAll('.messages .message');
    messages.forEach(message => {
        const type = message.classList.contains('success') ? 'success' :
            message.classList.contains('error') ? 'error' : 'info';
        Swal.fire({
            icon: type,
            title: type.charAt(0).toUpperCase() + type.slice(1),
            text: message.textContent,
            confirmButtonColor: '#0071E3'
        });
    });

    const forms = document.querySelectorAll('form');
    forms.forEach(form => {
        form.addEventListener('submit', function (e) {
            const inputs = form.querySelectorAll('input[required], select[required]');
            let valid = true;
            inputs.forEach(input => {
                if (!input.value) {
                    valid = false;
                    input.classList.add('border-red-500');
                } else {
                    input.classList.remove('border-red-500');
                }
            });
            if (!valid) {
                e.preventDefault();
                Swal.fire({
                    icon: 'warning',
                    title: 'Missing Fields',
                    text: 'Please fill in all required fields.',
                    confirmButtonColor: '#0071E3'
                });
            }
        });
    });

    const blockFilters = document.querySelectorAll('select[name="block"]');
    blockFilters.forEach(filter => {
        filter.addEventListener('change', function () {
            if (this.form) this.form.submit();
        });
    });

    const dateInputs = document.querySelectorAll('input[type="date"]');
    const timeInputs = document.querySelectorAll('input[type="time"]');
    dateInputs.forEach(input => {
        input.addEventListener('change', function () {
            const today = new Date().toISOString().split('T')[0];
            if (this.value < today) {
                this.value = today;
                Swal.fire({
                    icon: 'warning',
                    title: 'Invalid Date',
                    text: 'Cannot select a past date.',
                    confirmButtonColor: '#0071E3'
                });
            }
        });
    });
    timeInputs.forEach(input => {
        input.addEventListener('change', function () {
            const form = this.form;
            const startTime = form.querySelector('input[name="start_time"]');
            const endTime = form.querySelector('input[name="end_time"]');
            if (startTime && endTime && startTime.value && endTime.value) {
                if (startTime.value >= endTime.value) {
                    endTime.value = '';
                    Swal.fire({
                        icon: 'warning',
                        title: 'Invalid Time',
                        text: 'End time must be after start time.',
                        confirmButtonColor: '#0071E3'
                    });
                }
            }
        });
    });

    const dropzone = document.querySelector('.dropzone');
    const fileInput = document.getElementById('fileInput');
    const filePreview = document.getElementById('filePreview');
    if (dropzone && fileInput && filePreview) {
        dropzone.addEventListener('dragover', (e) => {
            e.preventDefault();
            dropzone.classList.add('dragover');
        });
        dropzone.addEventListener('dragleave', () => {
            dropzone.classList.remove('dragover');
        });
        dropzone.addEventListener('drop', (e) => {
            e.preventDefault();
            dropzone.classList.remove('dragover');
            const files = e.dataTransfer.files;
            if (files.length) {
                fileInput.files = files;
                filePreview.classList.remove('hidden');
                filePreview.textContent = `Selected file: ${files[0].name}`;
            }
        });
        fileInput.addEventListener('change', () => {
            if (fileInput.files.length) {
                filePreview.classList.remove('hidden');
                filePreview.textContent = `Selected file: ${fileInput.files[0].name}`;
            }
        });
    }

    const darkModeToggle = document.getElementById('darkModeToggle');
    const darkModeIcon = document.getElementById('darkModeIcon');
    if (darkModeToggle) {
        const isDarkMode = localStorage.getItem('darkMode') === 'true';
        document.body.classList.toggle('dark', isDarkMode);
        updateDarkModeIcon(isDarkMode);

        darkModeToggle.addEventListener('click', () => {
            const isDark = document.body.classList.toggle('dark');
            localStorage.setItem('darkMode', isDark);
            updateDarkModeIcon(isDark);
            fetch('/toggle-dark-mode/', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': getCSRFToken(),
                },
                body: JSON.stringify({ dark_mode: isDark }),
            }).catch(error => console.error('Error saving dark mode:', error));
        });
    }
    function updateDarkModeIcon(isDark) {
        darkModeIcon.innerHTML = isDark
            ? '<path d="M12 3v2.25m0 13.5V21m-8.25-9h2.25m13.5 0h-2.25m-9-9l2.25 2.25m4.5 4.5l-2.25 2.25m0-9l-2.25 2.25m4.5 4.5l2.25-2.25"></path>'
            : '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path>';
    }

    function handleBookingAction(bookingId, action) {
        Swal.fire({
            title: 'Processing...',
            allowOutsideClick: false,
            didOpen: () => Swal.showLoading()
        });
        const url = action === 'approve'
            ? `/admin-dashboard/api/bookings/approve/${bookingId}/`
            : `/admin-dashboard/api/bookings/reject/${bookingId}/`;
        fetch(url, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCSRFToken(),
            },
        })
            .then(response => response.json())
            .then(data => {
                Swal.close();
                if (data.error) {
                    Swal.fire({
                        icon: 'error',
                        title: 'Error',
                        text: data.error,
                    });
                } else {
                    Swal.fire({
                        icon: 'success',
                        title: 'Success',
                        text: data.message,
                    });
                    const row = document.querySelector(`#booking-${bookingId}`);
                    const statusElement = row.querySelector('.status');
                    if (statusElement) {
                        statusElement.textContent = action === 'approve' ? 'Approved' : 'Rejected';
                        statusElement.className = `status badge ${action === 'approve' ? 'bg-success' : 'bg-danger'}`;
                    }
                    const actionsCell = row.querySelector('td:last-child');
                    if (actionsCell) {
                        actionsCell.innerHTML = '';
                    }
                }
            })
            .catch(error => {
                Swal.close();
                Swal.fire({
                    icon: 'error',
                    title: 'Error',
                    text: 'An error occurred while processing the request.',
                });
                console.error('Error:', error);
            });
    }

    document.querySelectorAll('.approve-btn').forEach(button => {
        button.addEventListener('click', (e) => {
            const bookingId = e.target.dataset.bookingId;
            handleBookingAction(bookingId, 'approve');
        });
    });
    document.querySelectorAll('.reject-btn').forEach(button => {
        button.addEventListener('click', (e) => {
            const bookingId = e.target.dataset.bookingId;
            handleBookingAction(bookingId, 'reject');
        });
    });

    let usageChart = null;
    let peakHoursChart = null;
    let mostBookedClassroomsChart = null;

    const blockFilter = document.getElementById('blockFilter');
    const dayFilter = document.getElementById('dayFilter');

    function getFilters() {
        return {
            block: blockFilter ? blockFilter.value : '',
            day: dayFilter ? dayFilter.value : ''
        };
    }

    function buildUrl(url, params) {
        const usp = new URLSearchParams();
        for (const key in params) {
            if (params[key]) usp.append(key, params[key]);
        }
        return url + (usp.toString() ? '?' + usp.toString() : '');
    }

    function loadUsageChart() {
        if (!document.getElementById('usageChart')) return;
        const { block, day } = getFilters();
        fetch(buildUrl('/admin-dashboard/api/stats/usage/', { block, day }), { credentials: 'same-origin' })
            .then(response => {
                if (!response.ok) throw new Error();
                return response.json();
            })
            .then(data => {
                const ctx = document.getElementById('usageChart').getContext('2d');
                if (usageChart) usageChart.destroy();
                usageChart = new Chart(ctx, {
                    type: 'bar',
                    data: {
                        labels: data.labels,
                        datasets: [{
                            label: 'Usage Count',
                            data: data.data,
                            backgroundColor: 'rgba(54, 162, 235, 0.7)'
                        }]
                    },
                    options: {
                        responsive: true,
                        scales: { y: { beginAtZero: true } }
                    }
                });
            })
            .catch(() => {
                console.warn('Failed to load Classroom Usage chart.');
            });
    }

    function loadPeakHoursChart() {
        if (!document.getElementById('peakHoursChart')) return;
        const { day } = getFilters();
        fetch(buildUrl('/admin-dashboard/api/stats/peakhours/', { day }), { credentials: 'same-origin' })
            .then(response => {
                if (!response.ok) throw new Error();
                return response.json();
            })
            .then(data => {
                const ctx = document.getElementById('peakHoursChart').getContext('2d');
                if (peakHoursChart) peakHoursChart.destroy();
                peakHoursChart = new Chart(ctx, {
                    type: 'bar',
                    data: {
                        labels: data.labels,
                        datasets: [{
                            label: 'Classes',
                            data: data.data,
                            backgroundColor: 'rgba(255, 159, 64, 0.7)'
                        }]
                    },
                    options: {
                        responsive: true,
                        scales: { y: { beginAtZero: true } }
                    }
                });
            })
            .catch(() => {
                console.warn('Failed to load Peak Hours chart.');
            });
    }

    function loadMostBookedClassroomsChart() {
        if (!document.getElementById('mostBookedClassroomsChart')) return;
        fetch('/admin-dashboard/api/stats/most-booked/', { credentials: 'same-origin' })
            .then(response => {
                if (!response.ok) throw new Error();
                return response.json();
            })
            .then(data => {
                const ctx = document.getElementById('mostBookedClassroomsChart').getContext('2d');
                if (mostBookedClassroomsChart) mostBookedClassroomsChart.destroy();
                mostBookedClassroomsChart = new Chart(ctx, {
                    type: 'bar',
                    data: {
                        labels: data.labels,
                        datasets: [{
                            label: 'Bookings',
                            data: data.data,
                            backgroundColor: 'rgba(153, 102, 255, 0.7)'
                        }]
                    },
                    options: {
                        responsive: true,
                        scales: { y: { beginAtZero: true } }
                    }
                });
            })
            .catch(() => {
                console.warn('Failed to load Most Booked Classrooms chart.');
            });
    }

    function loadAllCharts() {
        loadUsageChart();
        loadPeakHoursChart();
        loadMostBookedClassroomsChart();
    }

    if (blockFilter) blockFilter.addEventListener('change', loadAllCharts);
    if (dayFilter) dayFilter.addEventListener('change', loadAllCharts);

    loadAllCharts();

    function getCSRFToken() {
        const name = 'csrftoken';
        const cookies = document.cookie.split(';');
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.startsWith(name + '=')) {
                return decodeURIComponent(cookie.substring(name.length + 1));
            }
        }
        return '';
    }
});


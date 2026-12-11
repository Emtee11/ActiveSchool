document.addEventListener('DOMContentLoaded', function () {
    const calendarEl = document.getElementById('teacherCalendar');
    if (calendarEl) {
        const calendar = new FullCalendar.Calendar(calendarEl, {
            initialView: 'timeGridWeek',
            headerToolbar: {
                left: 'prev,next today',
                center: 'title',
                right: 'timeGridWeek,timeGridDay'
            },
            events: function (fetchInfo, successCallback, failureCallback) {
                fetch('/timetable/api/all/')
                    .then(res => res.json())
                    .then(data => {
                        const days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
                        const date = fetchInfo.startStr.split('T')[0];
                        successCallback(data.filter(entry => entry.teacher === calendarEl.dataset.teacher).map(entry => ({
                            title: `${entry.classroom} - ${entry.subject_name || 'N/A'}`,
                            start: `${date}T${entry.start_time}`,
                            end: `${date}T${entry.end_time}`,
                            daysOfWeek: [days.indexOf(entry.day)],
                            extendedProps: { description: `Classroom: ${entry.classroom}
Subject: ${entry.subject_name || 'N/A'}` }
                        })));
                    })
                    .catch(failureCallback);
            },
            eventClick: function (info) {
                Swal.fire({
                    title: info.event.title,
                    text: info.event.extendedProps.description || 'No description available',
                    icon: 'info',
                    confirmButtonColor: '#0071E3'
                });
            },
            slotMinTime: '08:00:00',
            slotMaxTime: '22:00:00',
            allDaySlot: false,
            responsive: true
        });
        calendar.render();
    }
});

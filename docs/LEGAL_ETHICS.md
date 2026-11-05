# Legal, social and ethical considerations

## Licensing and attribution

The base project, [Rakshak-D/CLASSROOMS](https://github.com/Rakshak-D/CLASSROOMS), is
released under the **MIT licence** (Copyright (c) 2025 Rakshak D). MIT permits use,
modification and redistribution, including in derivative works, on one condition: the
copyright and permission notice must be kept. It is kept unchanged in [`LICENSE`](../LICENSE).
This fork is released under the same MIT licence, and the README attributes the original.

Direct dependencies (licence text taken from each installed package's own metadata):

| Package | Version | Licence |
|---|---|---|
| Django | 5.2.19 | BSD-3-Clause |
| djangorestframework | 3.18.3 | BSD-3-Clause |
| django-cors-headers | 4.9.0 | MIT |
| pandas | 3.1.0 | BSD-3-Clause |
| numpy | 2.5.4 | BSD-3-Clause (with 0BSD, MIT, Zlib and CC0 components) |
| openpyxl | 3.1.5 | MIT |
| python-dateutil | 3.0.0 | Dual: BSD and Apache-2.0 |
| Pillow | 13.0.0 | MIT-CMU |
| python-dotenv | 1.2.4 | BSD-3-Clause |
| whitenoise | 6.12.0 | MIT |
| gunicorn | 26.2.0 | MIT |
| **ortools** (added) | 9.15.6755 | Apache-2.0 |
| coverage, radon, ruff (development only) | 7.6.10, 6.0.1, 0.8.6 | Apache-2.0, MIT, MIT |

All are permissive and compatible with an MIT project. No copyleft (GPL or AGPL)
dependency was introduced, which was a deliberate selection criterion: a copyleft
dependency would have placed conditions on how the combined work could be shared. The one
addition, OR-Tools, is Apache-2.0, which requires keeping its licence and notices when
redistributing it and includes an express patent grant.

## Data protection (UK GDPR and the Data Protection Act 2018)

The users are children, so the Information Commissioner's Age Appropriate Design Code
(the "Children's Code") applies in spirit to any real deployment. How the design responds:

| Principle | Design response |
|---|---|
| Data minimisation | Eligibility uses a **year group (1 to 13)** instead of a date of birth |
| Purpose limitation | Choices and bookings are used only to allocate places and notify the student |
| Transparency | The staff page shows exactly which method ran, what it did and the result; every run is recorded |
| Default settings | Allocation defaults to a **preview** that changes nothing |
| Human oversight | An algorithm proposes; staff choose whether to apply. A student is never silently excluded: unplaced students join a visible waiting list |
| Profiling | The recommender only uses activity choices, never personal characteristics, and explains every suggestion |
| Security | Production deployment checks reduced to two optional HSTS warnings (see KNOWN_LIMITATIONS) |

All demonstration data is **synthetic** and labelled as such. No real student data was
used, and none should be loaded without a lawful basis, a privacy notice and a retention
policy. Real email addresses are personal data; the demo uses `@activeschool.local` addresses.

Not done: a data protection impact assessment, a retention and deletion mechanism, and a
parental consent flow. A real school deployment would need all three.

## Fairness of automated allocation

Allocating scarce places is a decision with consequences for children, so the method is
deliberately simple to explain: *first, give as many students as possible a place; then give
them their best-ranked choices.* This rule is documented, the result is auditable, and the
first-come-first-served alternative is kept for comparison. Limits of the fairness claim:
the solver treats all students equally and does not consider need, prior allocation or
siblings; the benchmark measures fairness only as coverage and rank on synthetic data.

## Security

Authentication and CSRF protection come from Django. API endpoints require authentication;
allocation and forecast endpoints require staff. Booking enforces eligibility server-side
(a student cannot book out-of-range activities by crafting a request). Input validation
rejects malformed preferences and parameters, and parameters that change data (the
allocation `apply` flag) fail safe to a preview. A student can cancel only their own place.
Not done: rate limiting, a third-party security review, and dependency vulnerability
scanning in CI.

## Statement on AI-assisted development

This enhancement was developed with substantial assistance from an AI coding assistant
(Anthropic Claude), including code, tests, benchmarks and documentation. Universities
generally require such use to be declared, and the module's policy on AI use and academic
integrity applies to this coursework. **The group is responsible for checking the current
UEL policy and making the declaration the policy requires**, and for understanding and being
able to explain every part of the work, since the module is assessed on that understanding.
The commit history records the assistant as a co-author on commits it contributed to.

Separately, the features named "AI" in the product are small, classical methods
(collaborative filtering, exponential smoothing). They are not large language models and
use no external AI service, so no student data leaves the application.

## Accessibility and inclusion

Not audited (see KNOWN_LIMITATIONS). Pages use standard HTML forms and labels, so the basics
work with a keyboard and assistive technology, but no testing with real users or tools has
been done.

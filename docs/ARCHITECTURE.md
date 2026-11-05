# Architecture

The upstream project is a conventional Django monolith: server-rendered templates plus a
Django REST Framework API, SQLite by default, six apps (`accounts`, `classroom`,
`timetable`, `booking`, `admin_dashboard`, `public_views`). The enhancement adds one app,
`activities`, and keeps the same layering: models, a service layer holding the business
rules, and thin views and API endpoints on top. Business logic lives only in
`activities/services/`, so the web pages, the JSON API and the management commands all
share one tested implementation.

## Components

```mermaid
flowchart TD
    B[Browser or API client] --> U[URL routing]
    U --> V[Page views]
    U --> A[JSON API]
    V --> SVC
    A --> SVC
    C[Management commands] --> SVC
    subgraph SVC[Service layer in activities.services]
        BK[booking: book, cancel, fill seats]
        AL[allocation: FCFS and CP-SAT]
        AG[allocate: database glue]
        RC[recommend]
        FC[forecast]
        IC[ical]
        NT[notify]
    end
    BK --> M[(Models and database)]
    AG --> BK
    AG --> AL
    RC --> M
    FC --> M
    NT --> E[Email backend]
    BK --> NT
    M --> D[(SQLite)]
```

## Data model

```mermaid
erDiagram
    USER ||--o| STUDENTPROFILE : has
    USER ||--o{ ENROLMENT : holds
    USER ||--o{ PREFERENCE : ranks
    ACTIVITY ||--o{ ENROLMENT : has
    ACTIVITY ||--o{ PREFERENCE : ranked_in
    CLASSROOM |o--o{ ACTIVITY : hosts
    USER |o--o{ ACTIVITY : organises
    USER |o--o{ ALLOCATIONRUN : started
    ACTIVITY {
        string name
        string day
        time start_time
        time end_time
        int capacity
        int seats_taken
        int min_year
        int max_year
        bool is_open
    }
    ENROLMENT {
        string status
        string source
        datetime created_at
    }
    PREFERENCE {
        int rank
    }
    STUDENTPROFILE {
        int year_group
    }
    ALLOCATIONRUN {
        string method
        string solver_status
        float first_choice_rate
        bool applied
    }
```

## Booking and waiting list

```mermaid
sequenceDiagram
    participant S as Student
    participant V as View or API
    participant B as booking.book
    participant DB as Database
    S->>V: book activity
    V->>B: book(student, activity)
    B->>DB: BEGIN IMMEDIATE
    B->>DB: check open, year group, duplicate, time clash
    B->>DB: insert enrolment as waitlisted
    B->>DB: claim seat, update seats_taken where seats_taken is below capacity
    alt one row updated
        B->>DB: mark enrolment confirmed
    else no row updated
        Note over B,DB: student stays on the waiting list
    end
    B->>DB: COMMIT
    B-->>V: enrolment
    V-->>S: confirmed, or waiting list position
```

## Enrolment life cycle

```mermaid
stateDiagram-v2
    [*] --> Waitlisted: book
    Waitlisted --> Confirmed: seat claimed
    Waitlisted --> Cancelled: leave
    Confirmed --> Cancelled: leave, next student promoted
    Cancelled --> [*]
```

## Allocation

```mermaid
flowchart LR
    W[Ranked choices] --> P[build problem: drop ineligible, held and clashing wishes]
    P --> M{method}
    M -->|fcfs| F[allocate_fcfs]
    M -->|optimal| O[allocate_optimal with CP-SAT]
    F --> SM[summarise metrics]
    O --> SM
    SM --> R[(AllocationRun record)]
    SM --> AP{apply?}
    AP -->|no| PV[preview only]
    AP -->|yes| WR[claim seats atomically, create enrolments, send email]
```

## Delivery pipeline

```mermaid
flowchart LR
    G[git push or pull request] --> L[ruff lint]
    L --> K[Django system checks]
    K --> MG[migrations are up to date]
    MG --> T[tests with coverage gate 85 percent]
    T --> CX[complexity gate]
    CX --> MT[metrics report]
    MT --> AR[upload coverage and metrics]
```

## Design decisions

| Decision | Reason |
|---|---|
| Atomic conditional `UPDATE` for capacity | Works the same on every database and needs no explicit lock; the CHECK constraint is a second line of defence |
| Booking and promotion share one function (`fill_seats`) | One path to test and reason about; keeps the queue strictly first-come-first-served |
| Allocation algorithm is a pure function | Testable and benchmarkable without a database; the database glue is thin |
| Keep first-come-first-served beside the solver | The improvement is measurable against what happens without it |
| Polling instead of WebSockets for live counts | No new infrastructure (Channels, Redis); counts stay near real time |
| Year group instead of date of birth | Data minimisation for children's data |
| Django 5.2 LTS | Supported to April 2028 and provides `transaction_mode` for SQLite; 4.2 LTS is end of life |

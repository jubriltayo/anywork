# 💼 AnyWork

> **Job board REST API with role-based access control, full-text search, private resume storage, atomic analytics and email notifications**

AnyWork is a full-featured job board backend built with Django and PostgreSQL. It serves two distinct user types (job seekers and employers), each with their own isolated data surface, permissions, and notification pipeline. The API is fully deployed and documented via an interactive Swagger UI.

[![Django](https://img.shields.io/badge/Django-6.0-green.svg)](https://www.djangoproject.com/)
[![Python](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-18.3-blue.svg)](https://www.postgresql.org/)
[![Celery](https://img.shields.io/badge/Celery-5.6-brightgreen.svg)](https://docs.celeryq.dev/)
[![RabbitMQ](https://img.shields.io/badge/RabbitMQ-3.13-orange.svg)](https://www.rabbitmq.com/)

**Live App:** [anywork-frontend-pi.vercel.app](https://anywork-frontend-pi.vercel.app)  
**Live API:** [anywork.onrender.com](https://anywork.onrender.com/)
**API Docs:** [anywork.onrender.com](https://anywork.onrender.com/)
**Frontend:** [AnyWork Frontend Repository](https://github.com/jubriltayo/anywork_frontend)

### Try the demo

| Role | Email | Password |
|------|-------|----------|
| Job seeker | `demo.seeker@example.com` | `anywork-demo` |
| Employer | `demo.employer@example.com` | `anywork-demo` |

All jobs, companies and applicants are fictional.
---

## 📋 Table of Contents

- [Overview](#-overview)
- [Technical Highlights](#-technical-highlights)
- [System Architecture](#-system-architecture)
- [API Surface](#-api-surface)
- [Key Implementation Details](#-key-implementation-details)
- [Project Structure](#-project-structure)
- [Setup & Installation](#-setup--installation)
- [Running the Project](#-running-the-project)
- [Demo](#-demo)
- [Tech Stack](#-tech-stack)

---

## 🎯 Overview

AnyWork connects job seekers with employers through a structured REST API with role enforcement at the queryset and permission layers. The system handles the hiring workflow: job postings, resume uploads, applications, status updates, and email notifications.

### What This API Does

- ✅ Role-based authentication (job seeker / employer / admin), with self-registration for seekers and employers
- ✅ JWT authentication in an httpOnly cookie, with a Bearer header fallback
- ✅ PostgreSQL full-text search with ranking, plus category, city, type and date filters
- ✅ Salary ranges with currency and pay period
- ✅ Dual job viewset — public browsing (`/jobs/`) and employer management (`/employer/jobs/`)
- ✅ Private S3-compatible resume storage with signed URLs, duplicate detection and soft delete
- ✅ Application tracking with role-restricted status updates
- ✅ Atomic view and application count tracking using database-level `F()` expressions
- ✅ In-app and email notifications on new applications (seeker and employer) and status changes
- ✅ Async email delivery via Celery + RabbitMQ, with graceful synchronous fallback
- ✅ Per-role skill visibility (job seekers see their own; employers see skills of their applicants)
- ✅ Management command to seed the database with realistic demo data
- ✅ Interactive Swagger UI with Bearer auth support

---

## ⚙️ Technical Highlights

### Dual-Surface Permission Architecture

Two separate viewsets serve the same `Job` model with completely different permission and queryset logic:

```python
# Public browsing — anyone reads, only employers write
class JobViewSet(viewsets.ModelViewSet):
    permission_classes = [IsEmployerWriteOnly]

    def get_queryset(self):
        return Job.objects.filter(is_active=True)  # All active jobs, no owner filter


# Employer management — employer-only, scoped to their own jobs
class EmployerJobViewSet(viewsets.ModelViewSet):
    permission_classes = [IsEmployerReadWrite]

    def get_queryset(self):
        return Job.objects.filter(employer=user.employer)  # Only their jobs
```

`IsEmployerReadWrite` enforces object-level ownership, an employer cannot update another employer's posting even with a valid token.

---

### Atomic Analytics Tracking

View and application counts are incremented at the database level to prevent race conditions under concurrent load:

```python
def track_job_view(job):
    with transaction.atomic():
        analytics, created = Analytics.objects.select_for_update().get_or_create(
            job=job,
            date=today,
            defaults={'views': 1}
        )
        if not created:
            Analytics.objects.filter(
                analytics_id=analytics.analytics_id
            ).update(views=F('views') + 1)
```

Using `select_for_update()` + `F()` expressions ensures no two concurrent requests overwrite each other's increment, a correctness issue that naive `obj.views += 1` approaches miss entirely.

---

### SHA-256 Resume Deduplication

Duplicate resume uploads are caught before hitting the database. The checksum is computed in the serializer at validation time:

```python
def validate(self, data):
    sha256 = hashlib.sha256()
    for chunk in file.chunks():
        sha256.update(chunk)
    checksum = sha256.hexdigest()

    if Resume.objects.filter(checksum=checksum, job_seeker=job_seeker, removed_at__isnull=True).exists():

        raise serializers.ValidationError(
            "You have already uploaded a resume with the same content."
        )
    data['checksum'] = checksum
    return data
```

Deleting a resume that an application still uses only hides it from the seeker's library, so the employer keeps access. Otherwise the record and the stored file are removed. Files are private, and their signed URLs expire after 5 minutes.

---

### Graceful Async Degradation

Email tasks are dispatched via Celery in environments where a broker is available. In constrained deployments (e.g. free-tier hosting without a managed broker), a `USE_ASYNC_TASKS` flag routes tasks synchronously through the same interface, no code changes required at the call site:

```python
# utils/async_handler.py
def run_task(task, *args, **kwargs):
    if settings.USE_ASYNC_TASKS:
        return task.delay(*args, **kwargs)
    return task.run(*args, **kwargs)

# Usage — identical regardless of environment
run_task(send_application_creation_email, user.email, job.title)
```

This pattern decouples task dispatch from infrastructure availability, making the service deployable without a broker while preserving full async capability when one is present.

---

### Status-Triggered Notification Pipeline

When an employer updates an application status, two things happen automatically: an in-app notification is created and an async email is dispatched, without any coupling to the view layer:

```python
# applications/models.py
def save(self, *args, **kwargs):
    old_status = None
    if self.pk:
        try:
            old_status = Application.objects.get(pk=self.pk).status
        except Application.DoesNotExist:
            pass

    super().save(*args, **kwargs)

    if old_status is not None and old_status != self.status and self.status != 'pending':
        Notification.objects.create(
            user=self.job_seeker.user,
            message=f"Your application for {self.job.title} has been {self.status}"
        )
        run_task(send_application_status_change_notification, self.application_id)
```

---

## 🏗️ System Architecture

### Application Layer Diagram

```mermaid
graph TD
    Client[Client / Frontend] --> Auth[Auth Layer<br/>register · login]
    Auth --> |JWT Token| API[Django REST API]

    API --> Users[Users App<br/>User · JobSeeker · Employer]
    API --> Jobs[Jobs App<br/>Job · Location · Category]
    API --> Applications[Applications App<br/>Application]
    API --> Resumes[Resumes App<br/>Resume · Checksum]
    API --> Notifications[Notifications App<br/>Notification]
    API --> Skills[Skills App<br/>Skill]
    API --> Analytics[Analytics App]

    Applications --> |create| AppTracker[Atomic Application Counter]
    Applications --> |create: seeker and employer emails| AsyncHandler[run_task]
    Applications --> |create: in-app notifications| Notifications
    Resumes --> S3[(S3-compatible storage)]
    Applications --> |save: status changed| NotifPipeline[Status-Change Pipeline]
    NotifPipeline --> |Notification.objects.create| Notifications
    NotifPipeline --> |status email| AsyncHandler

    AsyncHandler --> |USE_ASYNC_TASKS=True<br/>task.delay| RabbitMQ[RabbitMQ Broker]
    RabbitMQ --> Celery[Celery Worker]
    Celery --> SMTP[SMTP Provider]
    AsyncHandler --> |USE_ASYNC_TASKS=False<br/>task.run| SyncEmail[Synchronous Email]
    SyncEmail --> SMTP

    Jobs --> |retrieve| AnalyticsTracker[Atomic View Counter]
    AnalyticsTracker --> DB[(PostgreSQL)]
    AppTracker --> DB
    Notifications --> DB

    Resumes --> |SHA-256 in serializer| DupeCheck[Duplicate Detection]
    DupeCheck --> DB

    style API fill:#e3f2fd,stroke:#2196f3,stroke-width:2px
    style NotifPipeline fill:#fff3cd,stroke:#ffc107,stroke-width:2px
    style AsyncHandler fill:#fff3cd,stroke:#ffc107,stroke-width:2px
    style DB fill:#f3e5f5,stroke:#9c27b0,stroke-width:2px
```

### Role-Based Data Isolation

```mermaid
graph LR
    subgraph "Anonymous"
        AN_Jobs[Browse active jobs, categories, locations]
    end

    subgraph "Job Seeker"
        JS_Profile[View and edit own profile]
        JS_Apply[Submit and view own applications]
        JS_Resume[Upload and manage own resumes]
        JS_Skills[Manage own skills]
        JS_Notif[View own notifications]
        JS_Analytics[View analytics for applied jobs]
    end

    subgraph "Employer"
        EM_Profile[View and edit own profile]
        EM_PostJob[Post and manage own jobs]
        EM_ViewApps[View applications to own jobs]
        EM_UpdateStatus[Update application status]
        EM_ViewSkills[View applicant skills]
        EM_Analytics[View analytics for own jobs]
    end

    subgraph "Admin"
        AD_Users[List all users and profiles]
    end

    subgraph "Data Boundary"
        DB_Users[(Users and profiles)]
        DB_Jobs[(Jobs)]
        DB_Apps[(Applications)]
        DB_Resumes[(Resumes)]
        DB_Skills[(Skills)]
        DB_Notifs[(Notifications)]
        DB_Analytics[(Analytics)]
    end

    AN_Jobs --> DB_Jobs
    JS_Profile --> DB_Users
    JS_Apply --> DB_Apps
    JS_Resume --> DB_Resumes
    JS_Skills --> DB_Skills
    JS_Notif --> DB_Notifs
    JS_Analytics --> DB_Analytics
    EM_Profile --> DB_Users
    EM_PostJob --> DB_Jobs
    EM_ViewApps --> DB_Apps
    EM_UpdateStatus --> DB_Apps
    EM_UpdateStatus -.-> |notifies job seeker| DB_Notifs
    EM_ViewApps -.-> |resume file URL only| DB_Resumes
    EM_ViewSkills --> DB_Skills
    EM_Analytics --> DB_Analytics
    AD_Users --> DB_Users
```

### Request Flow: Application Status Change

```mermaid
sequenceDiagram
    participant Employer
    participant API as ApplicationViewSet
    participant Model as Application.save()
    participant DB as PostgreSQL
    participant Handler as run_task()
    participant MQ as RabbitMQ
    participant Celery
    participant SMTP

    Employer->>API: PATCH /api/applications/{id}/ with status accepted
    API->>API: IsAuthenticated + IsJobSeekerOrEmployer
    API->>DB: get_queryset() filters job__employer = user.employer
    Note over API,DB: Not the owner means not in queryset, so 404
    API->>API: perform_update rejects job_seeker sending status (403)
    API->>Model: serializer.save()
    Model->>DB: SELECT old status
    Model->>DB: UPDATE application

    opt status changed and not pending
        Model->>DB: INSERT Notification for job_seeker.user
        Model->>Handler: run_task(send_application_status_change_notification, application_id)

        alt USE_ASYNC_TASKS=True
            Handler->>MQ: task.delay(application_id)
            MQ->>Celery: deliver task
            Celery->>DB: Fetch application + job seeker email
            Celery->>SMTP: Send status update email
        else USE_ASYNC_TASKS=False
            Handler->>DB: Fetch application + job seeker email
            Handler->>SMTP: Send email synchronously (task.run)
        end
    end

    API-->>Employer: 200 OK with updated application
```

---

## 📖 API Surface

### Authentication

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/auth/register/` | Register a new user (job_seeker or employer) |
| `POST` | `/api/auth/login/` | Set the auth cookie and return tokens |
| `POST` | `/api/auth/logout/` | Clear the auth cookie |
| `GET` | `/api/auth/me/` | Current logged-in user |

### Users

| Method | Endpoint | Description | Access |
|--------|----------|-------------|--------|
| `GET` | `/api/jobseekers/` | View own profile (admin sees all) | Job seeker / admin |
| `PUT/PATCH` | `/api/jobseekers/{user_id}/` | Update own profile | Job seeker only |
| `GET` | `/api/employers/` | View own profile (admin sees all) | Employer / admin |
| `PUT/PATCH` | `/api/employers/{user_id}/` | Update own profile | Employer only |
| `DELETE` | `/api/users/delete-account/` | Delete own account (not demo accounts) | Authenticated |

### Jobs

| Method | Endpoint | Description | Access |
|--------|----------|-------------|--------|
| `GET` | `/api/jobs/` | Browse all active jobs (supports search + filter) | Public |
| `GET` | `/api/jobs/{job_id}/` | View job details (increments view counter) | Public |
| `POST` | `/api/jobs/` | Create a job posting | Employer only |
| `GET` | `/api/employer/jobs/` | List own job postings | Employer only |
| `PUT/PATCH/DELETE` | `/api/employer/jobs/{job_id}/` | Manage own job (delete closes it) | Employer (owner only) |
| `GET` | `/api/categories/` | List job categories | Public |
| `GET` | `/api/locations/` | List locations | Public |

**Search & Filter:** `GET /api/jobs/?search=engineer&job_type=remote&location__city=Lagos`

### Applications

| Method | Endpoint | Description | Access |
|--------|----------|-------------|--------|
| `POST` | `/api/applications/` | Submit an application | Job seeker only |
| `GET` | `/api/applications/` | List own applications | Role-scoped |
| `PATCH` | `/api/applications/{id}/` | Status (employer) or cover letter (seeker) | Role-scoped |
| `DELETE` | `/api/applications/{id}/` | Withdraw an application | Job seeker only |

### Resumes, Skills, Notifications, Analytics

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/resumes/` | Upload a resume (PDF, max 10MB, deduped by SHA-256) |
| `GET` | `/api/resumes/` | List own resumes |
| `DELETE` | `/api/resumes/{id}/` | Remove from library (file kept if an application uses it) |
| `GET` | `/api/skills/` | View skills (own for job seekers; applicants' for employers) |
| `POST` | `/api/skills/` | Add a skill (job seekers only) |
| `GET` | `/api/notifications/` | List own notifications |
| `POST` | `/api/notifications/{id}/mark-as-read/` | Mark one as read |
| `POST` | `/api/notifications/mark-all-as-read/` | Mark all as read |
| `DELETE` | `/api/notifications/{id}/` | Delete a notification |
| `GET` | `/api/analytics/` | View analytics (role-scoped to own jobs or applied jobs) |

---

## 🛠️ Key Implementation Details

### Custom User Model

Username field is removed entirely. Email is the sole identifier, enforced at the manager level:

```python
class User(AbstractUser):
    username = None
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []
    objects = UserManager()
```

Registration atomically creates both the `User` and their role-specific profile (`JobSeeker` or `Employer`) in a single call via `create_user()` in `users/auth.py`.

### Job Search and Filtering

PostgreSQL full-text search covers title, category, location, company, job type and description, with title matches ranked highest. It matches word prefixes, tries all words first, then falls back to any word. `django-filters` handles title, category, city, job type and posted date.

### Application Duplicate Prevention

A database-level `UniqueConstraint` on `(job_seeker, job)` combined with a view-level check prevents double applications:

```python
class Meta:
    constraints = [
        models.UniqueConstraint(
            fields=['job_seeker', 'job'],
            name='unique_application_per_job'
        )
    ]
```

### Analytics Constraint

One analytics record per job per day, enforced at the database level:

```python
constraints = [
    models.UniqueConstraint(fields=['job', 'date'], name='unique_job_date')
]
```

---

## 📁 Project Structure

```
anywork_backend/
├── core/
│   ├── settings.py          # Environment config, Celery, JWT, logging
│   ├── celery.py            # Celery app with Django settings integration
│   └── urls.py              # Root URLs, Swagger config
│
├── users/
│   ├── models.py            # User (email-only), JobSeeker, Employer
│   ├── manager.py           # Custom UserManager with email validation
│   ├── auth.py              # create_user(), tokens, cookie authentication
│   ├── serializers.py       # User, JobSeeker, Employer serializers
│   └── views.py             # Auth views, profile management
│
├── jobs/
│   ├── models.py            # Job, Location, Category
│   ├── views.py             # JobViewSet (public), EmployerJobViewSet (scoped)
│   ├── permissions.py       # IsEmployerWriteOnly, IsEmployerReadWrite
│   ├── search.py            # Ranked full-text search
│   └── filters.py           # JobFilter (title, city, type, date range)
│
├── applications/
│   ├── models.py            # Application with status-triggered notification on save()
│   ├── tasks.py             # Seeker, employer and status emails
│   ├── permissions.py       # IsJobSeekerOrEmployer
│   └── views.py             # Role-scoped queryset, employer-only status update
│
├── resumes/
│   ├── models.py            # Resume checksum, soft delete, storage cleanup
│   ├── serializers.py       # Checksum validation, duplicate detection
│   └── validators.py        # PDF-only, max 10MB
│
├── analytics/
│   ├── models.py            # Analytics (job + date unique constraint)
│   └── utils.py             # track_job_view(), track_job_application() — atomic F()
│
├── notifications/
│   └── views.py             # User-scoped list, read and delete
│
├── skills/
│   └── views.py             # Job seeker sees own; employer sees applicants' skills
│
└── utils/
    ├── async_handler.py
    └── management/
        └── commands/
            └── seed.py      # Full database seeder for demo and testing

```

---

## 🚀 Setup & Installation

### Prerequisites

- Python 3.12+
- PostgreSQL 18.3+
- Docker, for SeaweedFS (storage), Mailpit (email) and RabbitMQ
- [uv](https://docs.astral.sh/uv/) *(package manager)*

### 1. Clone the Repository

```bash
git clone https://github.com/jubriltayo/anywork.git
cd anywork
```

### 2. Install Dependencies

uv handles the virtual environment and dependencies automatically:

```bash
uv sync
```

### 3. Configure Environment Variables

Create a `.env` file in the project root:

```bash

# Django
SECRET_KEY=your-django-secret-key
DEBUG=True

# Database
DB_NAME=anywork
DB_USER=postgres
DB_PASSWORD=postgres
DB_HOST=localhost
DB_PORT=5432

# Celery (optional — set USE_ASYNC_TASKS=False to run synchronously)
USE_ASYNC_TASKS=False
CELERY_BROKER_URL=amqp://guest:guest@localhost:5672/

# Email (Mailpit for development, inbox at http://localhost:8025)
EMAIL_HOST=localhost
EMAIL_PORT=1025
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
EMAIL_USE_TLS=False
DEFAULT_FROM_EMAIL=noreply@anywork.com

# S3 storage (SeaweedFS for development)
S3_ENDPOINT_URL=http://localhost:8333
S3_ACCESS_KEY=localkey
S3_SECRET_KEY=localsecret
S3_BUCKET=anywork-resumes
S3_REGION=us-east-1

# Frontend and cookie
CORS_ALLOWED_ORIGINS=http://localhost:3000

# Seeding
DEMO_PASSWORD=choose-a-local-password
```

Start the local services and create the bucket:

```bash
docker compose up -d
echo "s3.bucket.create -name anywork-resumes" | docker compose exec -T s3 weed shell
```

### 4. Run Migrations

```bash
uv run manage.py migrate
```

### 5. Seed Demo Data *(optional)*

```bash
uv run manage.py seed --users 30
```

This creates fictional users, 30 jobs (5 expired, 25 open for two years), applications, notifications, skills and analytics. `DEMO_PASSWORD` sets the password for the two demo accounts. The command stops if jobs already exist.


---

## ▶️ Running the Project

### Without Celery (synchronous mode)

```bash
# Set USE_ASYNC_TASKS=False in .env, then:
python manage.py runserver
```

### With Celery (full async)

```bash
# Terminal 1 — Django server
python manage.py runserver

# Terminal 2 — Celery worker
celery -A core worker --loglevel=info
```

### Access the API

- **Swagger UI:** `http://localhost:8000/`
- **ReDoc:** `http://localhost:8000/redoc/`
- **Admin:** `http://localhost:8000/admin/`

---

## 🧪 Demo

### Async Email Notifications

![Celery worker processing both email tasks](demo/celery_logs.png)

*Celery worker receiving and completing both notification tasks (application confirmation
and status change), dispatched via RabbitMQ.*

### Email Delivery

![Mailpit inbox showing delivered notification emails](demo/mailpit_email.png)

*Notification emails captured locally by Mailpit.*

---

## 🛠️ Tech Stack

| Component | Technology |
|-----------|-----------|
| **Language** | Python 3.12 |
| **Framework** | Django 6.0 + Django REST Framework |
| **Database** | PostgreSQL 18.3 |
| **Auth** | simplejwt (JWT — email/password) |
| **Async Tasks** | Celery 5.6 + RabbitMQ 3.13 |
| **Email** | Brevo SMTP (prod), Mailpit (dev) |
| **Search/Filter** | PostgreSQL full-text search + django-filters |
| **API Docs** | drf-yasg (Swagger + ReDoc) |
| **File Storage** | django-storages: Backblaze B2 (prod), SeaweedFS (dev) |
| **Static Files** | WhiteNoise |

---

## 👤 Author

**Tayo Jubril**  
Backend Engineer

- **Email:** jubriltayo@gmail.com
- **GitHub:** [@jubriltayo](https://github.com/jubriltayo)
- **LinkedIn:** [jubril-tayo](https://www.linkedin.com/in/jubril-tayo/)

import os
import random
from collections import Counter
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from faker import Faker

from users.models import User, JobSeeker, Employer
from skills.models import Skill
from resumes.models import Resume
from notifications.models import Notification
from jobs.models import Job, Location, Category
from applications.models import Application
from analytics.models import Analytics
from django.core.files.base import ContentFile


DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD")

DESCRIPTIONS = {
    "Backend Engineer": "Build and maintain REST APIs, design database schemas and improve performance.",
    "Frontend Developer": "Turn designs into fast, accessible interfaces with React and TypeScript.",
    "Fullstack Engineer": "Own features from database to UI and help ship releases.",
    "Data Scientist": "Explore product data, build models and explain findings to the team.",
    "DevOps Engineer": "Look after CI/CD pipelines, containers and monitoring.",
    "Product Manager": "Talk to users, set priorities and deliver the roadmap with the team.",
    "UI/UX Designer": "Research user needs, sketch flows and produce clear prototypes.",
    "Growth Marketer": "Run campaigns, track results and find channels that bring in users.",
}

COVER_LETTERS = [
    "I have worked on similar problems and would enjoy bringing that experience to your team.",
    "This role matches my skills well and I like shipping work that people use.",
    "I am interested in this position and would welcome the chance to discuss it.",
]

# smallest blank one-page PDF that common viewers will open
SAMPLE_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]>>endobj\n"
    b"trailer<</Root 1 0 R>>\n%%EOF\n"
)

# country: (currency, period, lowest minimum, highest minimum), in thousands
SALARIES = {
    "Nigeria": ("NGN", "month", 300, 900),
    "USA": ("USD", "year", 90, 150),
    "UK": ("GBP", "year", 45, 90),
}


class Command(BaseCommand):
    help = "Seed database with clean, deterministic demo data"

    def add_arguments(self, parser):
        parser.add_argument("--users", type=int, default=10)
        parser.add_argument("--jobs", type=int, default=30)
        parser.add_argument("--clear", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        fake = Faker()

        if not DEMO_PASSWORD:
            raise CommandError("Set DEMO_PASSWORD first")

        if options["clear"]:
            if os.environ.get("ALLOW_CLEAR") != "1":
                raise CommandError("Set ALLOW_CLEAR=1 to wipe the database")
            self.clear()
        elif Job.objects.exists():
            raise CommandError("Jobs already exist, not seeding again")

        self.stdout.write("Seeding reference data...")
        locations = self.seed_locations()
        categories = self.seed_categories()

        self.stdout.write("Seeding users...")
        job_seekers = self.seed_job_seekers(fake, int(options["users"] * 0.7))
        employers = self.seed_employers(fake, int(options["users"] * 0.25))

        self.stdout.write("Seeding user assets...")
        self.seed_skills(job_seekers)
        self.seed_resumes(fake, job_seekers)

        self.stdout.write("Seeding jobs + applications...")
        jobs = self.seed_jobs(fake, options["jobs"], employers, locations, categories)
        self.seed_applications(job_seekers, jobs)

        self.stdout.write("Seeding analytics...")
        self.seed_analytics(jobs)

        self.stdout.write(self.style.SUCCESS("Seeding completed successfully"))

    # -------------------------
    # CLEAR
    # -------------------------
    def clear(self):
        Analytics.objects.all().delete()
        Application.objects.all().delete()
        Notification.objects.all().delete()
        for resume in Resume.objects.all():
            resume.delete()
        Skill.objects.all().delete()
        Job.objects.all().delete()
        Location.objects.all().delete()
        Category.objects.all().delete()
        JobSeeker.objects.all().delete()
        Employer.objects.all().delete()
        User.objects.all().delete()

        self.stdout.write("Database cleared")

    # -------------------------
    # REFERENCE DATA
    # -------------------------
    def seed_locations(self):
        data = [
            ("Lagos", "Lagos", "Nigeria"),
            ("Abuja", "FCT", "Nigeria"),
            ("Kano", "Kano", "Nigeria"),
            ("Port Harcourt", "Rivers", "Nigeria"),
            ("Ibadan", "Oyo", "Nigeria"),
            ("New York", "New York", "USA"),
            ("London", "England", "UK"),
        ]

        locations = []
        for city, state, country in data:
            loc, _ = Location.objects.get_or_create(
                city=city,
                state=state,
                country=country,
            )
            locations.append(loc)

        return locations

    def seed_categories(self):
        data = [
            ("Software Engineering", "Backend, frontend, fullstack roles"),
            ("Data Science", "ML, AI, analytics roles"),
            ("Design", "UI/UX and product design"),
            ("Product Management", "Product roles"),
            ("DevOps", "Infrastructure and cloud roles"),
            ("Marketing", "Growth and marketing roles"),
        ]

        categories = []
        for name, desc in data:
            cat, _ = Category.objects.get_or_create(
                name=name,
                defaults={"description": desc},
            )
            categories.append(cat)

        return categories

    # -------------------------
    # USERS
    # -------------------------
    def seed_job_seekers(self, fake, count):
        seekers = []
        for i in range(count):
            user = User.objects.create_user(
                email="demo.seeker@example.com" if i == 0 else fake.unique.safe_email(),
                password=DEMO_PASSWORD if i == 0 else None,
                role="job_seeker",
            )
            seekers.append(
                JobSeeker.objects.create(
                    user=user,
                    first_name=fake.first_name(),
                    last_name=fake.last_name(),
                    phone_number=fake.phone_number()[:15],
                )
            )
        return seekers

    def seed_employers(self, fake, count):
        employers = []
        for i in range(count):
            user = User.objects.create_user(
                email="demo.employer@example.com" if i == 0 else fake.unique.safe_email(),
                password=DEMO_PASSWORD if i == 0 else None,
                role="employer",
            )
            employers.append(
                Employer.objects.create(
                    user=user,
                    company_name=fake.company(),
                    company_description="A fictional company created for this demo.",
                    website="https://example.com",
                )
            )
        return employers


    # -------------------------
    # JOB DATA
    # -------------------------
    def seed_jobs(self, fake, count, employers, locations, categories):
        jobs = []
        now = timezone.now()

        title_category = [
            ("Backend Engineer", "Software Engineering"),
            ("Frontend Developer", "Software Engineering"),
            ("Fullstack Engineer", "Software Engineering"),
            ("Data Scientist", "Data Science"),
            ("DevOps Engineer", "DevOps"),
            ("Product Manager", "Product Management"),
            ("UI/UX Designer", "Design"),
            ("Growth Marketer", "Marketing"),
        ]
        category_map = {c.name: c for c in categories}

        for i in range(count):
            title, category_name = random.choice(title_category)

            # first 5 jobs are expired (to demo the feature), the rest stay open for 2 years
            if i < 5:
                expires_at = now - timedelta(days=random.randint(1, 10))
            else:
                expires_at = now + timedelta(days=730)

            location = random.choice(locations)
            currency, period, floor, ceiling = SALARIES[location.country]
            salary_min = random.randint(floor, ceiling) * 1000

            job = Job.objects.create(
                employer=employers[i % len(employers)],
                title=title,
                description=DESCRIPTIONS[title],
                location=location,
                category=category_map[category_name],
                salary_min=salary_min,
                salary_max=salary_min * 14 // 10,
                salary_currency=currency,
                salary_period=period,
                job_type=random.choice(["full-time", "part-time", "remote"]),
                expires_at=expires_at,
                is_active=True,
            )
            job.posted_at = min(now, expires_at) - timedelta(days=random.randint(5, 30))
            Job.objects.filter(pk=job.pk).update(posted_at=job.posted_at)
            jobs.append(job)

        return jobs

    # -------------------------
    # APPLICATIONS
    # -------------------------
    def seed_applications(self, seekers, jobs):
        now = timezone.now()
        for job in jobs:
            applicants = random.sample(seekers, k=random.randint(2, min(6, len(seekers))))
            end = min(now, job.expires_at)

            for seeker in applicants:
                resume = seeker.resumes.first()
                if not resume:
                    continue

                status = random.choice(["pending", "reviewed", "rejected", "accepted"])
                application = Application.objects.create(
                    job_seeker=seeker,
                    job=job,
                    resume=resume,
                    cover_letter=random.choice(COVER_LETTERS),
                    status=status,
                )
                applied_at = job.posted_at + (end - job.posted_at) * random.random()
                Application.objects.filter(pk=application.pk).update(applied_at=applied_at)
                self.notify(seeker, job, status, applied_at)

    def notify(self, seeker, job, status, when):
        messages = [
            (seeker.user, f"Your application for {job.title} has been submitted.", when),
            (job.employer.user, f"{seeker.first_name} {seeker.last_name} applied for {job.title}.", when),
        ]
        if status != "pending":
            later = when + (timezone.now() - when) * random.random()
            messages.append((seeker.user, f"Your application for {job.title} has been {status}", later))

        for user, message, created_at in messages:
            note = Notification.objects.create(
                user=user, message=message, is_read=random.choice([True, False])
            )
            Notification.objects.filter(pk=note.pk).update(created_at=created_at)

    # -------------------------
    # SKILLS
    # -------------------------
    def seed_skills(self, seekers):
        skills = ["Python", "Django", "React", "SQL", "AWS", "Docker"]

        for seeker in seekers:
            for skill in random.sample(skills, k=3):
                Skill.objects.create(name=skill, user=seeker.user)

    # -------------------------
    # RESUMES
    # -------------------------
    def seed_resumes(self, fake, seekers):
        for seeker in seekers:
            resume = Resume(
                job_seeker=seeker,
                original_name=f"{seeker.first_name}_{seeker.last_name}_CV.pdf"
            )
            resume.file_path.save("resume.pdf", ContentFile(SAMPLE_PDF))

    # -------------------------
    # ANALYTICS
    # -------------------------
    def seed_analytics(self, jobs):
        for job in jobs:
            applied = job.applications.values_list("applied_at", flat=True)
            for day, count in sorted(Counter(d.date() for d in applied).items()):
                row = Analytics.objects.create(
                    job=job, applications=count, views=count * random.randint(4, 15)
                )
                Analytics.objects.filter(pk=row.pk).update(date=day)
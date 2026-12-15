import hashlib
from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from departments.models import Category, Department, Landmark, Ward
from issues.models import Assignment, Issue, Status, StatusHistory

DEPARTMENTS = {
    "roads": "Roads",
    "sanitation": "Sanitation",
    "water": "Water supply",
    "electrical": "Electrical",
    "drainage": "Drainage",
    "parks": "Parks",
}

CATEGORIES = (
    ("road_damage", "Road damage", "சாலை சேதம்", "roads"),
    ("traffic", "Traffic issues", "போக்குவரத்து பிரச்சினை", "roads"),
    ("garbage", "Garbage collection", "குப்பை அகற்றுதல்", "sanitation"),
    ("pollution", "Pollution", "மாசுபாடு", "sanitation"),
    ("water_leakage", "Water leakage", "குடிநீர் கசிவு", "water"),
    ("streetlight", "Streetlight failure", "தெருவிளக்கு பழுது", "electrical"),
    ("electrical_hazard", "Electrical hazards", "மின்சார ஆபத்து", "electrical"),
    ("drainage", "Drainage problems", "வடிகால் பிரச்சினை", "drainage"),
    ("sewage", "Sewage problems", "கழிவுநீர் பிரச்சினை", "drainage"),
    ("fallen_tree", "Fallen trees", "சாய்ந்த மரங்கள்", "parks"),
    ("public_property", "Public property damage", "பொதுச் சொத்து சேதம்", None),
    ("other", "Other civic issues", "பிற பிரச்சினைகள்", None),
)

LANDMARKS = (
    ("Bus stand entrance", "1 Station Road", 77.2383, 11.5052),
    ("Market Road junction", "Market Road and Lake Street", 77.2358, 11.514),
    ("Town park gate", "12 Garden Street", 77.255, 11.52),
    ("Town hall", "4 Central Avenue", 77.245, 11.51),
    ("Library", "8 College Road", 77.2504, 11.5143),
    ("Sports ground", "6 River Road", 77.2541, 11.5066),
)

MAP_REPORTS = (
    ("road_damage", "Cracked paving", 77.2382, 11.5061),
    ("road_damage", "Damaged kerb", 77.2383, 11.5056),
    ("traffic", "Faded crossing", 77.2387, 11.5059),
    ("garbage", "Full bins", 77.2504, 11.5143),
    ("drainage", "Blocked drain", 77.2507, 11.5141),
    ("streetlight", "Broken lamp", 77.2358, 11.5138),
    ("fallen_tree", "Branch across path", 77.2541, 11.5066),
    ("water_leakage", "Leaking standpipe", 77.2463, 11.5025),
)


def demo_user(role, department=None, *, alias=None, first_name=""):
    alias = alias or role
    user, _ = User.objects.get_or_create(
        id=uuid5(NAMESPACE_URL, f"https://example.test/demo/users/{alias}"),
        defaults={
            "email": f"{alias}@example.test",
            "first_name": first_name,
            "password": make_password(None),
            "role": role,
            "department": department,
        },
    )
    return user


def add_report(
    *,
    category,
    title,
    description,
    location,
    ward,
    steps,
    worker=None,
    public=False,
    due_at=None,
):
    reporter = steps[0][1]
    started = timezone.now() - timedelta(hours=len(steps))
    key = f"map/{title}" if public else category.slug
    issue, created = Issue.objects.get_or_create(
        reported_by=reporter,
        submission_key=uuid5(NAMESPACE_URL, f"https://example.test/demo/{key}"),
        defaults={
            "is_public": public,
            "title": title,
            "description": description,
            "location": Point(*location, srid=4326),
            "category": category,
            "ward": ward,
            "due_at": due_at,
            "department": category.default_department if worker else None,
            "request_hash": hashlib.sha256(
                f"{title}|{description}|{location}|{category.slug}".encode()
            ).hexdigest(),
            "status": steps[-1][0],
            "version": len(steps),
            "created_at": started,
        },
    )
    if not created:
        return

    previous = None
    for version, (status, actor) in enumerate(steps, start=1):
        timestamp = started + timedelta(hours=version - 1)
        StatusHistory.objects.create(
            issue=issue,
            version=version,
            previous_status=previous,
            status=status,
            actor=actor,
            created_at=timestamp,
        )
        if status == Status.ASSIGNED:
            Assignment.objects.create(
                issue=issue,
                department=issue.department,
                assigned_by=actor,
                worker=worker,
                started_at=timestamp,
            )
        previous = status


class Command(BaseCommand):
    help = "Add synthetic reference data, accounts and reports to a local database."

    def add_arguments(self, parser):
        parser.add_argument(
            "--map", action="store_true", help="Add public map samples."
        )
        parser.add_argument(
            "--queue",
            action="store_true",
            help="Add a Roads team and an overdue ticket.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if not getattr(settings, "ALLOW_DEMO_DATA", False):
            raise CommandError("Demo data is enabled only in development.")

        teams = {}
        for code, name in DEPARTMENTS.items():
            teams[code], _ = Department.objects.get_or_create(
                code=code, defaults={"name": name}
            )
        categories = {}
        for slug, english, tamil, team in CATEGORIES:
            categories[slug], _ = Category.objects.get_or_create(
                slug=slug,
                defaults={
                    "name_en": english,
                    "name_ta": tamil,
                    "default_department": teams.get(team),
                },
            )

        square = Polygon.from_bbox((77.22, 11.49, 77.27, 11.53))
        ward, _ = Ward.objects.get_or_create(
            code="demo-central",
            defaults={
                "name": "Demo Central",
                "boundary": MultiPolygon(square, srid=4326),
            },
        )
        for name, address, lon, lat in LANDMARKS:
            Landmark.objects.get_or_create(
                name=name,
                defaults={"address": address, "location": Point(lon, lat, srid=4326)},
            )
        resident = demo_user(User.Role.CITIZEN)
        admin = demo_user(User.Role.ADMIN)
        officer = demo_user(User.Role.OFFICER, teams["electrical"])
        worker = demo_user(User.Role.WORKER, teams["electrical"])
        submitted = [(Status.SUBMITTED, resident)]
        add_report(
            category=categories["streetlight"],
            ward=ward,
            location=(77.2386, 11.5052),
            title="Streetlight out at the crossing",
            description="The lamp beside the crossing stays dark at night.",
            worker=worker,
            steps=[
                *submitted,
                (Status.UNDER_REVIEW, admin),
                (Status.VERIFIED, officer),
                (Status.ASSIGNED, officer),
                (Status.IN_PROGRESS, worker),
            ],
        )
        add_report(
            category=categories["road_damage"],
            ward=ward,
            location=(77.2383, 11.5052),
            title="Pothole near the bus stand",
            description="The left lane has a deep pothole beside the entrance.",
            steps=submitted,
        )
        add_report(
            category=categories["water_leakage"],
            ward=ward,
            location=(77.255, 11.52),
            title="Leaking tap at the park",
            description="A steady leak has formed a puddle at the north gate.",
            steps=submitted,
        )
        if options["queue"]:
            roads = teams["roads"]
            demo_user(User.Role.OFFICER, roads, alias="roads-officer")
            demo_user(User.Role.WORKER, roads, alias="roads-worker", first_name="Anu")
            demo_user(User.Role.WORKER, roads, alias="roads-relief", first_name="Dev")
            add_report(
                category=categories["traffic"],
                ward=ward,
                location=(77.2358, 11.514),
                title="Faded crossing by the market",
                description="The paint has worn off the crossing at the junction.",
                steps=[*submitted, (Status.UNDER_REVIEW, admin)],
                due_at=timezone.now() - timedelta(minutes=30),
            )
        if options["map"]:
            for slug, title, lon, lat in MAP_REPORTS:
                steps = (
                    submitted
                    if slug == "road_damage"
                    else [*submitted, (Status.UNDER_REVIEW, admin)]
                )
                add_report(
                    category=categories[slug],
                    ward=ward,
                    location=(lon, lat),
                    title=title,
                    description="Synthetic example for the nearby map.",
                    steps=steps,
                    public=True,
                )
        self.stdout.write("Demo data is ready.")

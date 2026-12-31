from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import Department, Membership, Organization, User
from proposals import services
from proposals.models import AIModel, AIVendor, Application, Category, TeamMember
from trustbar.services import add_default_controls

PASSWORD = "demo-password-123"
PEOPLE = [
    ("admin@demo.local", "Asha Rao", "IT", "Governance lead", {"is_admin": True, "is_manager": True}),
    ("manager@demo.local", "Daniel Kim", "Finance", "Finance operations manager", {}),
    ("support@demo.local", "Lena Fischer", "Customer Support", "Support director", {}),
    ("responsible@demo.local", "Marcus Bell", "Engineering", "Platform engineering manager", {}),
    ("accountable@demo.local", "Sofia Alvarez", "Finance", "Chief financial officer", {}),
    ("consulted@demo.local", "Tom Okafor", "Legal", "Privacy counsel", {}),
    ("informed@demo.local", "Grace Lin", "Operations", "Operations director", {}),
    ("cio@demo.local", "Priya Nair", "IT", "Chief information officer", {"is_cio": True}),
]


class DemoRequest:
    """Stands in for a web request so demo data goes through the normal rules and audit log."""

    def __init__(self, user):
        self.user = user
        self.META = {}


class Command(BaseCommand):
    help = "Add demo people and proposals. Development only: the password is public."

    @transaction.atomic
    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data can only be added when DEBUG is on.")
        if User.objects.filter(email="admin@demo.local").exists():
            raise CommandError("Demo data has already been added.")

        organization = Organization.objects.create(name="Demo organization")

        def department_named(name):
            return Department.objects.get_or_create(organization=organization, name=name)[0]

        users = {}
        for email, name, department, title, flags in PEOPLE:
            user = User.objects.create_user(
                email, name, PASSWORD, is_platform_operator=email.startswith("admin@")
            )
            user.membership = Membership.objects.create(
                organization=organization, user=user, job_title=title,
                department=department_named(department), **flags,
            )
            users[email.split("@")[0]] = user
        # A second organization, with nothing in it, that one person also belongs to.
        other = Organization.objects.create(name="Second demo organization")
        for each in (organization, other):
            add_default_controls(each)
        Membership.objects.create(organization=other, user=users["admin"], is_admin=True, is_manager=True)
        Membership.objects.create(organization=other, user=users["consulted"])

        apps = {
            name: Application.objects.create(
                organization=organization, name=name, kind=kind, is_verified=True, created_by=users["admin"]
            )
            for name, kind in [("SAP Invoicing", "system"), ("Customer Help Center", "application"),
                               ("Contract Repository", "service")]
        }
        # Example addresses, for the compliance tools.
        invoicing = apps["SAP Invoicing"]
        for name in ["sap-invoicing", "invoice-matcher"]:
            invoicing.repositories.create(url=f"https://git.example.com/finance/{name}")
        invoicing.deployments.create(environment="test", url="https://invoicing-test.example.com")
        invoicing.deployments.create(environment="production", url="https://invoicing.example.com")
        # Example levels only. Models not listed here haven't been tested.
        tested = {"Claude Opus 5.5": "high", "Claude Sonnet 5.5": "high", "Claude Haiku 5.5": "medium"}
        models = {}
        for vendor, names in [
            ("Anthropic", ["Claude Opus 5.5", "Claude Sonnet 5.5", "Claude Haiku 5.5"]),
            ("Microsoft", ["Azure AI Document Intelligence"]),
        ]:
            maker = AIVendor.objects.create(organization=organization, name=vendor)
            for name in names:
                models[name] = AIModel.objects.create(
                    vendor=maker, name=name, **dict.fromkeys(AIModel.CONTENT_RISKS, tested.get(name, ""))
                )

        team = [
            (users["responsible"], TeamMember.Role.RESPONSIBLE),
            (users["accountable"], TeamMember.Role.ACCOUNTABLE),
            (users["consulted"], TeamMember.Role.CONSULTED),
            (users["informed"], TeamMember.Role.INFORMED),
        ]

        def propose(who, title, app, department, category, **extra):
            data = {
                "title": title, "application": apps[app],
                "department": department_named(department),
                "category": Category.objects.get_or_create(organization=organization, name=category)[0], **extra,
            }
            benefits = data.pop("benefits")
            sources = data.pop("data_sources")
            return services.create(DemoRequest(users[who]), data, benefits, team, sources)

        invoice = propose(
            "manager", "Match supplier invoices to purchase orders", "SAP Invoicing", "Finance",
            "Document processing", audience="internal",
            use_case="Clerks compare about 4,000 supplier invoices a month with purchase orders by hand.",
            ai_approach="A language model extracts line items and suggests a match. A clerk confirms each one.",
            implementation_weeks=14, upfront_cost=85000, ai_cost=1200, ai_cost_period="monthly",
            risk_level=2, data_sensitivity="confidential", uses_personal_data=False,
            uses_pii=False, uses_financial_data=True, uses_phi=False,
            hate_sensitivity="medium", sexual_sensitivity="medium",
            self_harm_sensitivity="medium", violence_sensitivity="medium",
            ai_model=models["Claude Sonnet 5.5"],
            data_sources=[
                {"kind": "database", "name": "SAP invoice and purchase order tables",
                 "location": "sap-prod-db / FIN schema: BKPF, BSEG, EKKO, EKPO", "data_sensitivity": "confidential",
                 "purpose": "Read open invoices and the purchase orders to match them against."},
                {"kind": "sharepoint_folder", "name": "Scanned supplier invoices",
                 "location": "https://example.sharepoint.com/sites/finance/AP/Invoices",
                 "data_sensitivity": "confidential", "purpose": "Read invoice PDFs that arrive by mail."},
            ],
            security_risks="Supplier pricing could leak. A crafted invoice could try to mislead the model.",
            mitigations="Private endpoint, no retention, and the model has no permission to approve payments.",
            human_oversight="A clerk approves every match. Finance samples 5% each week.",
            people_affected="Twelve accounts payable clerks and our suppliers.",
            benefits=[
                {"kind": "time", "description": "Matching drops from 6 minutes to 2 per invoice", "annual_value": 140000},
                {"kind": "quality", "description": "Fewer duplicate payments", "annual_value": 30000},
            ],
        )
        services.submit(DemoRequest(users["manager"]), invoice.pk)
        services.set_team(DemoRequest(users["admin"]), invoice.pk, team, confirm=True)
        services.review(DemoRequest(users["consulted"]), invoice.pk, 1, "concerns",
                        "Please confirm where the vendor stores data before launch.")

        duplicates = propose(  # a second use case for the same application
            "manager", "Flag duplicate supplier payments", "SAP Invoicing", "Finance", "Document processing",
            audience="internal",
            use_case="About 30 duplicate payments a year are found only when a supplier tells us.",
            ai_approach="A model compares each payment run with past payments and lists likely duplicates to check.",
            implementation_weeks=6, upfront_cost=30000, ai_cost=90, ai_cost_period="weekly",
            risk_level=1, data_sensitivity="confidential", uses_personal_data=False,
            uses_pii=False, uses_financial_data=True, uses_phi=False,
            hate_sensitivity="low", sexual_sensitivity="low", self_harm_sensitivity="low",
            violence_sensitivity="low", ai_model=models["Claude Haiku 5.5"],
            data_sources=[
                {"kind": "database", "name": "SAP payment runs", "location": "sap-prod-db / FIN schema: REGUH, REGUP",
                 "data_sensitivity": "confidential", "purpose": "Compare new payments with past ones."},
            ],
            security_risks="Payment history could leak.",
            mitigations="Read-only access and no retention. The model can't stop or release a payment.",
            human_oversight="A clerk checks every flagged payment before it is held.",
            people_affected="The accounts payable team and suppliers.",
            benefits=[{"kind": "cost", "description": "Duplicates caught before payment", "annual_value": 45000}],
        )
        services.submit(DemoRequest(users["manager"]), duplicates.pk)

        assistant = propose(
            "support", "Answer common questions in the help center", "Customer Help Center",
            "Customer Support", "Customer service", audience="external",
            use_case="Customers wait about 9 hours for answers that are already in our help articles.",
            ai_approach="An assistant answers from published articles and hands over to a person when unsure.",
            implementation_weeks=20, upfront_cost=140000, ai_cost=180, ai_cost_period="daily",
            risk_level=3, data_sensitivity="internal", uses_personal_data=True, any_ai_model=True,
            uses_pii=True, uses_financial_data=False, uses_phi=False,
            hate_sensitivity="high", sexual_sensitivity="high",
            self_harm_sensitivity="high", violence_sensitivity="medium",
            data_sources=[
                {"kind": "external_url", "name": "Public help center", "location": "https://help.example.com",
                 "data_sensitivity": "public", "purpose": "The only source of answers."},
            ],
            security_risks="Prompt injection, and customers pasting account details into the chat.",
            mitigations="Answers only from approved articles. Account numbers are masked before processing.",
            human_oversight="Customers can reach a person at any time. Supervisors review flagged chats daily.",
            people_affected="All customers who use the help center, and the support team.",
            external_disclosure="The chat says it is an AI assistant before the first message.",
            external_failure_impact="A wrong answer could delay a fix. Billing and safety topics go to a person.",
            benefits=[
                {"kind": "time", "description": "First answer in seconds instead of hours"},
                {"kind": "cost", "description": "30% fewer repeat tickets", "annual_value": 210000},
            ],
        )
        services.submit(DemoRequest(users["support"]), assistant.pk)
        self.stdout.write(self.style.SUCCESS(f"Demo data added. Everyone's password is {PASSWORD}"))
        for email, name, *_ in PEOPLE:
            self.stdout.write(f"  {email:<26}{name}")

from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    id: str
    service: str


@dataclass(frozen=True)
class Environment:
    name: str
    steps: tuple[Step, ...]
    subjects: tuple[dict[str, str | int], ...]


ENVIRONMENTS = {
    "education": Environment(
        name="Education",
        steps=(
            Step("payment_initiated", "student_portal"),
            Step("payment_confirmed", "payment_gateway"),
            Step("erp_updated", "campus_erp"),
            Step("receipt_generated", "receipt_service"),
            Step("confirmation_sent", "notification_service"),
        ),
        subjects=(
            {"reference": "TUITION-DEMO-1042", "student": "Mira Sample",
             "program": "Applied Statistics", "amount_minor": 284500, "currency": "USD",
             "email": "mira.sample@example.invalid"},
            {"reference": "TUITION-DEMO-1043", "student": "Leon Example",
             "program": "Urban Planning", "amount_minor": 312000, "currency": "USD",
             "email": "leon.example@example.invalid"},
        ),
    ),
    "e-commerce": Environment(
        name="E-commerce",
        steps=(
            Step("order_placed", "storefront"),
            Step("order_cancelled", "order_management"),
            Step("refund_initiated", "refund_service"),
            Step("refund_completed", "payment_gateway"),
            Step("customer_notified", "notification_service"),
        ),
        subjects=(
            {"reference": "ORDER-DEMO-2087", "customer": "Sam Sample",
             "item": "Adjustable desk lamp", "amount_minor": 6499, "currency": "USD",
             "email": "sam.sample@example.invalid"},
            {"reference": "ORDER-DEMO-2088", "customer": "Ari Example",
             "item": "Ceramic pour-over set", "amount_minor": 4250, "currency": "USD",
             "email": "ari.example@example.invalid"},
        ),
    ),
    "recruitment": Environment(
        name="Recruitment",
        steps=(
            Step("application_submitted", "careers_portal"),
            Step("assessment_assigned", "assessment_platform"),
            Step("assessment_completed", "assessment_platform"),
            Step("ats_updated", "ats"),
            Step("candidate_notified", "notification_service"),
        ),
        subjects=(
            {"reference": "APP-DEMO-3011", "candidate": "Nila Sample",
             "role": "Operations Analyst", "assessment": "Data interpretation",
             "email": "nila.sample@example.invalid"},
            {"reference": "APP-DEMO-3012", "candidate": "Jo Example",
             "role": "Support Specialist", "assessment": "Customer responses",
             "email": "jo.example@example.invalid"},
        ),
    ),
}

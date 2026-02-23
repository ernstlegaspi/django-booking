from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from bookings.models import Booking, Profile, Service, Staff, StaffAvailability


class Command(BaseCommand):
    help = "Seed sample services, staff, availability, users, and a sample booking."

    def handle(self, *args, **options):
        self.stdout.write("Seeding sample data...")

        admin_user = self._upsert_user(
            username="adminops",
            email="adminops@example.com",
            first_name="Admin",
            last_name="Ops",
            password="AdminOps@123",
            is_staff=True,
            is_superuser=True,
        )
        customer_user = self._upsert_user(
            username="customer1",
            email="customer1@example.com",
            first_name="Casey",
            last_name="Customer",
            password="Customer@123",
        )
        staff_user_1 = self._upsert_user(
            username="staffalex",
            email="staffalex@example.com",
            first_name="Alex",
            last_name="Turner",
            password="StaffAlex@123",
        )
        staff_user_2 = self._upsert_user(
            username="staffmia",
            email="staffmia@example.com",
            first_name="Mia",
            last_name="Lopez",
            password="StaffMia@123",
        )

        for user in [admin_user, customer_user, staff_user_1, staff_user_2]:
            Profile.objects.get_or_create(user=user)

        services = self._seed_services()
        staff_1, staff_2 = self._seed_staff(staff_user_1, staff_user_2, services)
        self._seed_availability(staff_1, staff_2)
        booking = self._seed_booking(customer_user, staff_1, services[0])

        self.stdout.write(self.style.SUCCESS("Sample data is ready."))
        self.stdout.write("Credentials:")
        self.stdout.write("  Admin: adminops / AdminOps@123")
        self.stdout.write("  Customer: customer1 / Customer@123")
        self.stdout.write("  Staff A: staffalex / StaffAlex@123")
        self.stdout.write("  Staff B: staffmia / StaffMia@123")
        self.stdout.write("Seeded IDs:")
        self.stdout.write(f"  Service IDs: {', '.join(str(s.id) for s in services)}")
        self.stdout.write(f"  Staff IDs: {staff_1.id}, {staff_2.id}")
        self.stdout.write(f"  Booking ID: {booking.id}")

    def _upsert_user(
        self,
        *,
        username: str,
        email: str,
        first_name: str,
        last_name: str,
        password: str,
        is_staff: bool = False,
        is_superuser: bool = False,
    ) -> User:
        user, _ = User.objects.get_or_create(username=username, defaults={"email": email})
        user.email = email
        user.first_name = first_name
        user.last_name = last_name
        user.is_staff = is_staff
        user.is_superuser = is_superuser
        user.set_password(password)
        user.save()
        return user

    def _seed_services(self):
        service_specs = [
            {
                "name": "Haircut",
                "description": "Classic haircut and styling.",
                "duration_minutes": 30,
                "price": Decimal("25.00"),
            },
            {
                "name": "Beard Trim",
                "description": "Shape and clean beard line.",
                "duration_minutes": 20,
                "price": Decimal("15.00"),
            },
            {
                "name": "Full Grooming",
                "description": "Haircut, beard trim, and wash.",
                "duration_minutes": 60,
                "price": Decimal("55.00"),
            },
        ]

        services = []
        for spec in service_specs:
            service, _ = Service.objects.update_or_create(
                name=spec["name"],
                defaults={
                    "description": spec["description"],
                    "duration_minutes": spec["duration_minutes"],
                    "price": spec["price"],
                    "is_active": True,
                },
            )
            services.append(service)
        return services

    def _seed_staff(self, staff_user_1: User, staff_user_2: User, services):
        staff_1, _ = Staff.objects.get_or_create(
            user=staff_user_1,
            defaults={
                "display_name": "Alex Turner",
                "bio": "Senior barber with 8 years of experience.",
                "is_active": True,
            },
        )
        staff_1.display_name = "Alex Turner"
        staff_1.bio = "Senior barber with 8 years of experience."
        staff_1.is_active = True
        staff_1.save()

        staff_2, _ = Staff.objects.get_or_create(
            user=staff_user_2,
            defaults={
                "display_name": "Mia Lopez",
                "bio": "Style specialist focused on grooming and fades.",
                "is_active": True,
            },
        )
        staff_2.display_name = "Mia Lopez"
        staff_2.bio = "Style specialist focused on grooming and fades."
        staff_2.is_active = True
        staff_2.save()

        staff_1.services.set(services)
        staff_2.services.set(services[:2])
        return staff_1, staff_2

    def _seed_availability(self, staff_1: Staff, staff_2: Staff):
        # Monday-Friday
        for weekday in range(5):
            StaffAvailability.objects.update_or_create(
                staff=staff_1,
                weekday=weekday,
                start_time=time(9, 0),
                end_time=time(17, 0),
                defaults={"is_available": True},
            )
            StaffAvailability.objects.update_or_create(
                staff=staff_2,
                weekday=weekday,
                start_time=time(10, 0),
                end_time=time(18, 0),
                defaults={"is_available": True},
            )

        # Saturday
        StaffAvailability.objects.update_or_create(
            staff=staff_1,
            weekday=5,
            start_time=time(9, 0),
            end_time=time(13, 0),
            defaults={"is_available": True},
        )
        StaffAvailability.objects.update_or_create(
            staff=staff_2,
            weekday=5,
            start_time=time(10, 0),
            end_time=time(14, 0),
            defaults={"is_available": True},
        )

    def _seed_booking(self, customer_user: User, staff: Staff, service: Service):
        start_date = timezone.localdate() + timedelta(days=1)
        if start_date.weekday() == 6:
            start_date = start_date + timedelta(days=1)
        start_at = timezone.make_aware(
            datetime.combine(start_date, time(11, 0)),
            timezone.get_current_timezone(),
        )

        booking = Booking.objects.filter(notes="Seeded booking record.").first()
        if booking:
            booking.customer = customer_user
            booking.service = service
            booking.staff = staff
            booking.start_at = start_at
            booking.status = Booking.STATUS_CONFIRMED
            booking.save()
        else:
            booking = Booking.objects.create(
                customer=customer_user,
                service=service,
                staff=staff,
                start_at=start_at,
                status=Booking.STATUS_CONFIRMED,
                notes="Seeded booking record.",
            )
        return booking

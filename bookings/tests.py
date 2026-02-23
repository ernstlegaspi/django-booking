from datetime import timedelta

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Booking, Service, Staff, StaffAvailability
from .services import get_available_slots


class BookingModelTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username="customer",
            password="testpass123",
            email="customer@example.com",
        )
        self.staff_user = User.objects.create_user(
            username="staff",
            password="testpass123",
            email="staff@example.com",
        )
        self.service = Service.objects.create(
            name="Haircut",
            duration_minutes=30,
            price="25.00",
        )
        self.staff = Staff.objects.create(user=self.staff_user, display_name="Alice Barber")
        self.staff.services.add(self.service)

        tomorrow = timezone.localdate() + timedelta(days=1)
        StaffAvailability.objects.create(
            staff=self.staff,
            weekday=tomorrow.weekday(),
            start_time=timezone.datetime(2024, 1, 1, 9, 0).time(),
            end_time=timezone.datetime(2024, 1, 1, 12, 0).time(),
            is_available=True,
        )
        self.tomorrow = tomorrow

    def test_available_slots_exclude_booked_time(self):
        initial_slots = get_available_slots(self.staff, self.tomorrow, self.service.duration_minutes)
        self.assertIn(timezone.datetime(2024, 1, 1, 9, 0).time(), initial_slots)

        start_at = timezone.make_aware(
            timezone.datetime.combine(
                self.tomorrow,
                timezone.datetime(2024, 1, 1, 9, 0).time(),
            ),
            timezone.get_current_timezone(),
        )
        Booking.objects.create(
            customer=self.customer,
            service=self.service,
            staff=self.staff,
            start_at=start_at,
            status=Booking.STATUS_CONFIRMED,
        )

        slots_after_booking = get_available_slots(self.staff, self.tomorrow, self.service.duration_minutes)
        self.assertNotIn(timezone.datetime(2024, 1, 1, 9, 0).time(), slots_after_booking)

    def test_booking_overlap_validation(self):
        start_at = timezone.make_aware(
            timezone.datetime.combine(
                self.tomorrow,
                timezone.datetime(2024, 1, 1, 10, 0).time(),
            ),
            timezone.get_current_timezone(),
        )
        Booking.objects.create(
            customer=self.customer,
            service=self.service,
            staff=self.staff,
            start_at=start_at,
            status=Booking.STATUS_CONFIRMED,
        )

        conflicting = Booking(
            customer=self.customer,
            service=self.service,
            staff=self.staff,
            start_at=start_at + timedelta(minutes=15),
            status=Booking.STATUS_CONFIRMED,
        )
        with self.assertRaises(ValidationError):
            conflicting.full_clean()


class BookingViewTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username="customer",
            password="testpass123",
            email="customer@example.com",
        )
        self.staff_user = User.objects.create_user(
            username="staff",
            password="testpass123",
            email="staff@example.com",
        )
        self.ops_user = User.objects.create_user(
            username="ops",
            password="testpass123",
            email="ops@example.com",
            is_staff=True,
        )

        self.service = Service.objects.create(
            name="Consultation",
            duration_minutes=30,
            price="50.00",
            is_active=True,
        )
        self.staff = Staff.objects.create(user=self.staff_user, display_name="Dr. Lane", is_active=True)
        self.staff.services.add(self.service)

        self.tomorrow = timezone.localdate() + timedelta(days=1)
        StaffAvailability.objects.create(
            staff=self.staff,
            weekday=self.tomorrow.weekday(),
            start_time=timezone.datetime(2024, 1, 1, 9, 0).time(),
            end_time=timezone.datetime(2024, 1, 1, 11, 0).time(),
            is_available=True,
        )

    def test_public_pages_render(self):
        self.assertEqual(self.client.get(reverse("bookings:home")).status_code, 200)
        self.assertEqual(self.client.get(reverse("bookings:service_catalog")).status_code, 200)
        self.assertEqual(self.client.get(reverse("bookings:signup")).status_code, 200)

    def test_booking_flow_happy_path(self):
        self.client.login(username="customer", password="testpass123")

        start_resp = self.client.post(
            reverse("bookings:booking_start"),
            {"service": self.service.id},
        )
        self.assertEqual(start_resp.status_code, 302)
        self.assertEqual(start_resp.url, reverse("bookings:booking_schedule"))

        schedule_resp = self.client.post(
            reverse("bookings:booking_schedule"),
            {
                "staff": self.staff.id,
                "date": self.tomorrow.isoformat(),
                "time": "09:00",
            },
        )
        self.assertEqual(schedule_resp.status_code, 302)
        self.assertEqual(schedule_resp.url, reverse("bookings:booking_confirm"))

        confirm_resp = self.client.post(
            reverse("bookings:booking_confirm"),
            {
                "notes": "No fragrance products please.",
                "confirm": "on",
            },
        )
        self.assertEqual(confirm_resp.status_code, 302)

        booking = Booking.objects.get(customer=self.customer)
        self.assertEqual(booking.status, Booking.STATUS_CONFIRMED)
        self.assertEqual(booking.service, self.service)
        self.assertEqual(booking.staff, self.staff)

        detail_resp = self.client.get(reverse("bookings:booking_detail", args=[booking.id]))
        self.assertEqual(detail_resp.status_code, 200)

    def test_ops_pages_require_staff(self):
        self.client.login(username="customer", password="testpass123")
        denied = self.client.get(reverse("bookings:ops_dashboard"))
        self.assertIn(denied.status_code, [302, 403])

        self.client.logout()
        self.client.login(username="ops", password="testpass123")
        allowed = self.client.get(reverse("bookings:ops_dashboard"))
        self.assertEqual(allowed.status_code, 200)

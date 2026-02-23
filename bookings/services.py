import os
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Tuple

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from .models import Booking, Payment, Staff, StaffAvailability


def get_available_slots(
    staff: Staff, day, duration_minutes: int, step_minutes: int = 30
):
    """Return available local times for a given staff member and day."""
    if not staff or not day:
        return []

    weekday = day.weekday()
    availability_windows = StaffAvailability.objects.filter(
        staff=staff,
        weekday=weekday,
        is_available=True,
    ).order_by("start_time")

    if not availability_windows.exists():
        return []

    duration = timedelta(minutes=duration_minutes)
    step = timedelta(minutes=step_minutes)
    now = timezone.now()
    tz = timezone.get_current_timezone()

    existing_bookings = list(
        Booking.objects.exclude(status=Booking.STATUS_CANCELED)
        .filter(staff=staff, start_at__date=day)
        .values_list("start_at", "end_at")
    )

    slots = []
    for window in availability_windows:
        pointer = timezone.make_aware(datetime.combine(day, window.start_time), tz)
        window_end = timezone.make_aware(datetime.combine(day, window.end_time), tz)
        while pointer + duration <= window_end:
            slot_end = pointer + duration
            overlaps = any(
                existing_start < slot_end and existing_end > pointer
                for existing_start, existing_end in existing_bookings
            )
            if pointer > now and not overlaps:
                slots.append(pointer.time().replace(second=0, microsecond=0))
            pointer += step

    unique_slots = sorted(set(slots))
    return unique_slots


def send_booking_email(booking: Booking, event_type: str):
    """Send booking notification email to customer."""
    if not booking.customer.email:
        return

    when_local = timezone.localtime(booking.start_at).strftime("%Y-%m-%d %H:%M")

    if event_type == "confirmed":
        subject = f"Booking confirmed #{booking.id}"
        message = (
            f"Hi {booking.customer.get_full_name() or booking.customer.username},\n\n"
            f"Your booking is confirmed.\n"
            f"Service: {booking.service.name}\n"
            f"Staff: {booking.staff}\n"
            f"When: {when_local}\n"
            f"Status: {booking.status}\n\n"
            "Thank you."
        )
    elif event_type == "canceled":
        subject = f"Booking canceled #{booking.id}"
        message = (
            f"Hi {booking.customer.get_full_name() or booking.customer.username},\n\n"
            f"Your booking has been canceled.\n"
            f"Service: {booking.service.name}\n"
            f"When: {when_local}\n"
            f"Reason: {booking.cancellation_reason or 'Not provided'}\n\n"
            "Please contact us to reschedule."
        )
    else:
        return

    send_mail(
        subject=subject,
        message=message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[booking.customer.email],
        fail_silently=True,
    )


def create_stripe_payment_intent(booking: Booking) -> Tuple[Payment | None, str | None]:
    """Create a Stripe PaymentIntent when Stripe is configured."""
    stripe_secret_key = os.getenv("STRIPE_SECRET_KEY")
    if not stripe_secret_key:
        return None, "Stripe is not configured (missing STRIPE_SECRET_KEY)."

    try:
        import stripe
    except ImportError:
        return None, "stripe package is not installed."

    stripe.api_key = stripe_secret_key
    amount_cents = int((booking.service.price * Decimal("100")).quantize(Decimal("1")))
    intent = stripe.PaymentIntent.create(
        amount=amount_cents,
        currency=os.getenv("STRIPE_CURRENCY", "usd"),
        metadata={
            "booking_id": booking.id,
            "service": booking.service.name,
            "customer_id": booking.customer_id,
        },
    )
    payment, _ = Payment.objects.update_or_create(
        booking=booking,
        defaults={
            "amount": booking.service.price,
            "currency": intent.currency,
            "stripe_payment_intent_id": intent.id,
            "stripe_client_secret": intent.client_secret or "",
            "status": intent.status,
        },
    )
    return payment, None

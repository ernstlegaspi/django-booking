from datetime import date, datetime
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    BookingCancelForm,
    BookingConfirmForm,
    BookingScheduleForm,
    BookingStartForm,
    BookingStatusForm,
    ProfileForm,
    ReviewForm,
    ServiceForm,
    SignUpForm,
    StaffAvailabilityForm,
)
from .models import Booking, Profile, Review, Service, Staff, StaffAvailability
from .services import create_stripe_payment_intent, get_available_slots, send_booking_email

BOOKING_SESSION_KEYS = [
    "booking_service_id",
    "booking_staff_id",
    "booking_date",
    "booking_time",
]


def clear_booking_session(request):
    for key in BOOKING_SESSION_KEYS:
        request.session.pop(key, None)


def staff_required(view_func):
    return user_passes_test(lambda user: user.is_authenticated and user.is_staff)(view_func)


def can_access_booking(user, booking: Booking) -> bool:
    return user.is_staff or booking.customer_id == user.id


def home(request):
    return render(request, "bookings/home.html")


def signup_view(request):
    if request.user.is_authenticated:
        return redirect("bookings:home")

    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        Profile.objects.get_or_create(user=user)
        login(request, user)
        messages.success(request, "Your account is ready.")
        return redirect("bookings:profile")

    return render(request, "bookings/signup.html", {"form": form})


@login_required
def profile_view(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    form = ProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile updated.")
        return redirect("bookings:profile")

    return render(
        request,
        "bookings/profile.html",
        {
            "form": form,
            "bookings": request.user.bookings.select_related("service", "staff__user")
            .order_by("-start_at")[:10],
        },
    )


def service_catalog(request):
    services = Service.objects.filter(is_active=True).order_by("name")
    return render(request, "bookings/service_list.html", {"services": services})


@login_required
def booking_start(request):
    initial = {}
    service_hint = request.GET.get("service")
    if request.method == "GET" and service_hint:
        initial["service"] = service_hint

    form = BookingStartForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        clear_booking_session(request)
        request.session["booking_service_id"] = form.cleaned_data["service"].id
        return redirect("bookings:booking_schedule")
    return render(request, "bookings/booking_start.html", {"form": form})


@login_required
def booking_schedule(request):
    service_id = request.session.get("booking_service_id")
    if not service_id:
        messages.warning(request, "Start by selecting a service.")
        return redirect("bookings:booking_start")

    service = get_object_or_404(Service, pk=service_id, is_active=True)
    form = BookingScheduleForm(service, request.POST or None)

    if request.method == "POST" and form.is_valid():
        request.session["booking_staff_id"] = form.cleaned_data["staff"].id
        request.session["booking_date"] = form.cleaned_data["date"].isoformat()
        request.session["booking_time"] = form.cleaned_data["time"]
        return redirect("bookings:booking_confirm")

    available_times = [label for value, label in form.fields["time"].choices if value]
    return render(
        request,
        "bookings/booking_schedule.html",
        {
            "form": form,
            "service": service,
            "available_times": available_times,
        },
    )


@login_required
def booking_confirm(request):
    service_id = request.session.get("booking_service_id")
    staff_id = request.session.get("booking_staff_id")
    date_value = request.session.get("booking_date")
    time_value = request.session.get("booking_time")
    if not all([service_id, staff_id, date_value, time_value]):
        messages.warning(request, "Please complete service and schedule selection first.")
        return redirect("bookings:booking_start")

    service = get_object_or_404(Service, pk=service_id, is_active=True)
    staff = get_object_or_404(Staff.objects.select_related("user"), pk=staff_id, is_active=True)

    try:
        booking_date = date.fromisoformat(date_value)
        booking_time = datetime.strptime(time_value, "%H:%M").time()
    except ValueError:
        clear_booking_session(request)
        messages.error(request, "Saved booking draft is invalid. Please start again.")
        return redirect("bookings:booking_start")

    fresh_slot_keys = {
        slot.strftime("%H:%M")
        for slot in get_available_slots(staff, booking_date, service.duration_minutes)
    }
    slot_key = booking_time.strftime("%H:%M")
    if slot_key not in fresh_slot_keys:
        messages.error(request, "Selected slot is no longer available. Choose another time.")
        return redirect("bookings:booking_schedule")

    start_at = timezone.make_aware(
        datetime.combine(booking_date, booking_time),
        timezone.get_current_timezone(),
    )

    form = BookingConfirmForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        booking = Booking(
            customer=request.user,
            service=service,
            staff=staff,
            start_at=start_at,
            status=Booking.STATUS_CONFIRMED,
            notes=form.cleaned_data.get("notes", ""),
        )
        try:
            booking.full_clean()
            booking.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            send_booking_email(booking, "confirmed")
            if form.cleaned_data.get("pay_now"):
                payment, payment_error = create_stripe_payment_intent(booking)
                if payment:
                    messages.info(request, f"Stripe payment intent created: {payment.status}.")
                elif payment_error:
                    messages.warning(request, payment_error)
            clear_booking_session(request)
            messages.success(request, "Booking confirmed.")
            return redirect("bookings:booking_detail", booking_id=booking.id)

    return render(
        request,
        "bookings/booking_confirm.html",
        {
            "form": form,
            "service": service,
            "staff": staff,
            "start_at": start_at,
        },
    )


@login_required
def booking_detail(request, booking_id: int):
    booking = get_object_or_404(
        Booking.objects.select_related(
            "customer",
            "service",
            "staff__user",
        ).prefetch_related("review"),
        pk=booking_id,
    )
    if not can_access_booking(request.user, booking):
        raise Http404

    try:
        review = booking.review
    except Review.DoesNotExist:
        review = None

    can_review = (
        request.user.id == booking.customer_id
        and booking.status != Booking.STATUS_CANCELED
        and booking.end_at <= timezone.now()
    )
    return render(
        request,
        "bookings/booking_detail.html",
        {
            "booking": booking,
            "can_review": can_review,
            "review": review,
        },
    )


@login_required
def booking_cancel(request, booking_id: int):
    booking = get_object_or_404(
        Booking.objects.select_related("service", "customer", "staff__user"),
        pk=booking_id,
    )
    if not can_access_booking(request.user, booking):
        raise Http404

    if booking.status == Booking.STATUS_CANCELED:
        messages.info(request, "Booking is already canceled.")
        return redirect("bookings:booking_detail", booking_id=booking.id)

    form = BookingCancelForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        booking.cancel(form.cleaned_data["cancellation_reason"])
        send_booking_email(booking, "canceled")
        messages.success(request, "Booking canceled.")
        return redirect("bookings:booking_detail", booking_id=booking.id)

    return render(
        request,
        "bookings/booking_cancel.html",
        {"booking": booking, "form": form},
    )


@login_required
def review_create(request, booking_id: int):
    booking = get_object_or_404(Booking.objects.select_related("service"), pk=booking_id)
    if booking.customer_id != request.user.id:
        raise Http404

    if booking.status == Booking.STATUS_CANCELED or booking.end_at > timezone.now():
        messages.error(request, "This booking is not eligible for review yet.")
        return redirect("bookings:booking_detail", booking_id=booking.id)

    existing = getattr(booking, "review", None)
    form = ReviewForm(request.POST or None, instance=existing)
    if request.method == "POST" and form.is_valid():
        review = form.save(commit=False)
        review.booking = booking
        review.customer = request.user
        try:
            review.full_clean()
            review.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Review submitted.")
            return redirect("bookings:booking_detail", booking_id=booking.id)

    return render(
        request,
        "bookings/review_form.html",
        {"booking": booking, "form": form},
    )


@staff_required
def ops_dashboard(request):
    now = timezone.now()
    today = timezone.localdate()
    upcoming = (
        Booking.objects.exclude(status=Booking.STATUS_CANCELED)
        .filter(start_at__gte=now)
        .select_related("customer", "staff__user", "service")
        .order_by("start_at")[:10]
    )
    revenue = (
        Booking.objects.filter(status__in=[Booking.STATUS_CONFIRMED, Booking.STATUS_COMPLETED])
        .aggregate(total=Sum("service__price"))
        .get("total")
        or Decimal("0.00")
    )
    context = {
        "total_bookings": Booking.objects.count(),
        "pending_bookings": Booking.objects.filter(status=Booking.STATUS_PENDING).count(),
        "today_bookings": Booking.objects.exclude(status=Booking.STATUS_CANCELED)
        .filter(start_at__date=today)
        .count(),
        "active_staff": Staff.objects.filter(is_active=True).count(),
        "estimated_revenue": revenue,
        "upcoming": upcoming,
    }
    return render(request, "bookings/ops_dashboard.html", context)


@staff_required
def ops_services(request):
    form = ServiceForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Service created.")
        return redirect("bookings:ops_services")

    services = Service.objects.all().order_by("name")
    return render(
        request,
        "bookings/ops_services.html",
        {"form": form, "services": services},
    )


@staff_required
def ops_service_edit(request, service_id: int):
    service = get_object_or_404(Service, pk=service_id)
    form = ServiceForm(request.POST or None, instance=service)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Service updated.")
        return redirect("bookings:ops_services")
    return render(
        request,
        "bookings/ops_service_edit.html",
        {"form": form, "service": service},
    )


@staff_required
def ops_availability(request):
    form = StaffAvailabilityForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Availability entry created.")
        return redirect("bookings:ops_availability")

    availability_items = StaffAvailability.objects.select_related("staff__user").order_by(
        "staff__user__username",
        "weekday",
        "start_time",
    )
    return render(
        request,
        "bookings/ops_availability.html",
        {
            "form": form,
            "availability_items": availability_items,
        },
    )


@staff_required
def ops_availability_edit(request, availability_id: int):
    availability = get_object_or_404(StaffAvailability, pk=availability_id)
    form = StaffAvailabilityForm(request.POST or None, instance=availability)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Availability updated.")
        return redirect("bookings:ops_availability")

    return render(
        request,
        "bookings/ops_availability_edit.html",
        {"form": form, "availability": availability},
    )


@staff_required
def ops_bookings(request):
    status_filter = request.GET.get("status", "").strip()
    qs = Booking.objects.select_related("customer", "service", "staff__user").order_by("-start_at")
    valid_statuses = {choice[0] for choice in Booking.STATUS_CHOICES}
    if status_filter in valid_statuses:
        qs = qs.filter(status=status_filter)

    return render(
        request,
        "bookings/ops_bookings.html",
        {
            "bookings": qs,
            "status_filter": status_filter,
            "status_choices": Booking.STATUS_CHOICES,
        },
    )


@staff_required
@require_POST
def ops_booking_status(request, booking_id: int):
    booking = get_object_or_404(Booking, pk=booking_id)
    previous_status = booking.status
    form = BookingStatusForm(request.POST, instance=booking)
    if form.is_valid():
        updated = form.save(commit=False)
        if updated.status == Booking.STATUS_CANCELED and previous_status != Booking.STATUS_CANCELED:
            updated.canceled_at = timezone.now()
        elif updated.status != Booking.STATUS_CANCELED:
            updated.canceled_at = None
            updated.cancellation_reason = ""
        try:
            updated.full_clean()
            updated.save()
        except ValidationError as exc:
            messages.error(request, f"Could not update booking: {exc}")
        else:
            if updated.status == Booking.STATUS_CANCELED and previous_status != Booking.STATUS_CANCELED:
                send_booking_email(updated, "canceled")
            messages.success(request, "Booking updated.")
    else:
        error_text = "; ".join(
            f"{field}: {', '.join(errors)}" for field, errors in form.errors.items()
        )
        messages.error(request, f"Could not update booking. {error_text}")

    return redirect("bookings:ops_bookings")

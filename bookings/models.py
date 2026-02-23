from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Profile(TimeStampedModel):
    CONTACT_EMAIL = "email"
    CONTACT_PHONE = "phone"
    CONTACT_CHOICES = [
        (CONTACT_EMAIL, "Email"),
        (CONTACT_PHONE, "Phone"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    phone = models.CharField(max_length=30, blank=True)
    preferred_contact = models.CharField(
        max_length=10,
        choices=CONTACT_CHOICES,
        default=CONTACT_EMAIL,
    )

    def __str__(self) -> str:
        return f"Profile: {self.user.username}"


class Service(TimeStampedModel):
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=130, unique=True, blank=True)
    description = models.TextField(blank=True)
    duration_minutes = models.PositiveIntegerField(
        default=30,
        validators=[MinValueValidator(10), MaxValueValidator(480)],
    )
    price = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name) or "service"
            candidate = base_slug
            suffix = 1
            while Service.objects.exclude(pk=self.pk).filter(slug=candidate).exists():
                suffix += 1
                candidate = f"{base_slug}-{suffix}"
            self.slug = candidate
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class Staff(TimeStampedModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="staff_profile",
    )
    display_name = models.CharField(max_length=120, blank=True)
    bio = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    services = models.ManyToManyField(
        Service,
        related_name="staff_members",
        blank=True,
    )

    class Meta:
        ordering = ["user__first_name", "user__last_name", "user__username"]

    def __str__(self) -> str:
        if self.display_name:
            return self.display_name
        full_name = self.user.get_full_name().strip()
        return full_name or self.user.username


class StaffAvailability(TimeStampedModel):
    WEEKDAY_CHOICES = [
        (0, "Monday"),
        (1, "Tuesday"),
        (2, "Wednesday"),
        (3, "Thursday"),
        (4, "Friday"),
        (5, "Saturday"),
        (6, "Sunday"),
    ]

    staff = models.ForeignKey(
        Staff,
        on_delete=models.CASCADE,
        related_name="availabilities",
    )
    weekday = models.PositiveSmallIntegerField(choices=WEEKDAY_CHOICES)
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_available = models.BooleanField(default=True)

    class Meta:
        ordering = ["staff", "weekday", "start_time"]
        constraints = [
            models.CheckConstraint(
                condition=Q(start_time__lt=models.F("end_time")),
                name="availability_start_before_end",
            )
        ]

    def clean(self):
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            raise ValidationError("Start time must be before end time.")

    def __str__(self) -> str:
        weekday = dict(self.WEEKDAY_CHOICES).get(self.weekday, "Unknown day")
        return f"{self.staff} - {weekday} ({self.start_time} to {self.end_time})"


class Booking(TimeStampedModel):
    STATUS_PENDING = "pending"
    STATUS_CONFIRMED = "confirmed"
    STATUS_CANCELED = "canceled"
    STATUS_COMPLETED = "completed"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_CONFIRMED, "Confirmed"),
        (STATUS_CANCELED, "Canceled"),
        (STATUS_COMPLETED, "Completed"),
    ]

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="bookings",
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.PROTECT,
        related_name="bookings",
    )
    staff = models.ForeignKey(
        Staff,
        on_delete=models.PROTECT,
        related_name="bookings",
    )
    start_at = models.DateTimeField()
    end_at = models.DateTimeField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
    )
    notes = models.TextField(blank=True)
    cancellation_reason = models.CharField(max_length=255, blank=True)
    canceled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["start_at"]
        indexes = [
            models.Index(fields=["staff", "start_at"]),
            models.Index(fields=["customer", "start_at"]),
            models.Index(fields=["status"]),
        ]

    def clean(self):
        if not self.start_at:
            return

        if not self.service_id:
            raise ValidationError({"service": "Service is required."})

        if not self.staff_id:
            raise ValidationError({"staff": "Staff member is required."})

        if not self.staff.is_active:
            raise ValidationError({"staff": "Selected staff member is inactive."})

        if not self.staff.services.filter(pk=self.service_id).exists():
            raise ValidationError({"staff": "Selected staff member does not offer this service."})

        self.end_at = self.start_at + timedelta(minutes=self.service.duration_minutes)

        if self.pk is None and self.start_at <= timezone.now():
            raise ValidationError({"start_at": "Booking start time must be in the future."})

        conflicting = (
            Booking.objects.exclude(pk=self.pk)
            .exclude(status=self.STATUS_CANCELED)
            .filter(staff=self.staff, start_at__lt=self.end_at, end_at__gt=self.start_at)
        )
        if conflicting.exists():
            raise ValidationError("This time slot is no longer available for the selected staff member.")

    def save(self, *args, **kwargs):
        if self.service_id and self.start_at:
            self.end_at = self.start_at + timedelta(minutes=self.service.duration_minutes)
        super().save(*args, **kwargs)

    def cancel(self, reason: str = ""):
        self.status = self.STATUS_CANCELED
        self.cancellation_reason = reason
        self.canceled_at = timezone.now()
        self.save(update_fields=["status", "cancellation_reason", "canceled_at", "updated_at"])

    def __str__(self) -> str:
        return f"Booking #{self.pk} - {self.service} ({self.start_at})"


class Payment(TimeStampedModel):
    STATUS_CREATED = "created"
    STATUS_REQUIRES_ACTION = "requires_action"
    STATUS_SUCCEEDED = "succeeded"
    STATUS_FAILED = "failed"
    STATUS_REFUNDED = "refunded"
    STATUS_CHOICES = [
        (STATUS_CREATED, "Created"),
        (STATUS_REQUIRES_ACTION, "Requires Action"),
        (STATUS_SUCCEEDED, "Succeeded"),
        (STATUS_FAILED, "Failed"),
        (STATUS_REFUNDED, "Refunded"),
    ]

    booking = models.OneToOneField(
        Booking,
        on_delete=models.CASCADE,
        related_name="payment",
    )
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    currency = models.CharField(max_length=12, default="usd")
    stripe_payment_intent_id = models.CharField(max_length=255, blank=True)
    stripe_client_secret = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_CREATED)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Payment for booking #{self.booking_id}: {self.status}"


class Review(TimeStampedModel):
    booking = models.OneToOneField(
        Booking,
        on_delete=models.CASCADE,
        related_name="review",
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        if self.booking_id and self.customer_id and self.booking.customer_id != self.customer_id:
            raise ValidationError("You can only review your own booking.")
        if self.booking_id and self.booking.status == Booking.STATUS_CANCELED:
            raise ValidationError("Canceled bookings cannot be reviewed.")
        if self.booking_id and self.booking.end_at > timezone.now():
            raise ValidationError("You can leave a review after the appointment has ended.")

    def __str__(self) -> str:
        return f"{self.rating}/5 for booking #{self.booking_id}"

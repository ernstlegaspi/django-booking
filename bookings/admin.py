from django.contrib import admin

from .models import Booking, Payment, Profile, Review, Service, Staff, StaffAvailability


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "phone", "preferred_contact", "updated_at")
    search_fields = ("user__username", "user__email", "phone")


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "duration_minutes", "price", "is_active", "updated_at")
    list_filter = ("is_active",)
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name", "description")


class StaffAvailabilityInline(admin.TabularInline):
    model = StaffAvailability
    extra = 1


@admin.register(Staff)
class StaffAdmin(admin.ModelAdmin):
    list_display = ("__str__", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("display_name", "user__username", "user__first_name", "user__last_name")
    filter_horizontal = ("services",)
    inlines = [StaffAvailabilityInline]


@admin.register(StaffAvailability)
class StaffAvailabilityAdmin(admin.ModelAdmin):
    list_display = ("staff", "weekday", "start_time", "end_time", "is_available")
    list_filter = ("weekday", "is_available")
    search_fields = ("staff__display_name", "staff__user__username")


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("id", "service", "staff", "customer", "start_at", "status")
    list_filter = ("status", "service")
    search_fields = (
        "service__name",
        "staff__display_name",
        "staff__user__username",
        "customer__username",
    )
    autocomplete_fields = ("customer", "service", "staff")
    readonly_fields = ("created_at", "updated_at")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("booking", "amount", "currency", "status", "updated_at")
    list_filter = ("status", "currency")
    search_fields = ("booking__id", "stripe_payment_intent_id")


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("booking", "customer", "rating", "created_at")
    list_filter = ("rating",)
    search_fields = ("booking__id", "customer__username", "comment")

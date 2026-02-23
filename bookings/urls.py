from django.urls import path

from . import views

app_name = "bookings"

urlpatterns = [
    path("", views.home, name="home"),
    path("signup/", views.signup_view, name="signup"),
    path("profile/", views.profile_view, name="profile"),
    path("services/", views.service_catalog, name="service_catalog"),
    path("book/start/", views.booking_start, name="booking_start"),
    path("book/schedule/", views.booking_schedule, name="booking_schedule"),
    path("book/confirm/", views.booking_confirm, name="booking_confirm"),
    path("bookings/<int:booking_id>/", views.booking_detail, name="booking_detail"),
    path("bookings/<int:booking_id>/cancel/", views.booking_cancel, name="booking_cancel"),
    path("bookings/<int:booking_id>/review/", views.review_create, name="review_create"),
    path("ops/dashboard/", views.ops_dashboard, name="ops_dashboard"),
    path("ops/services/", views.ops_services, name="ops_services"),
    path("ops/services/<int:service_id>/edit/", views.ops_service_edit, name="ops_service_edit"),
    path("ops/availability/", views.ops_availability, name="ops_availability"),
    path(
        "ops/availability/<int:availability_id>/edit/",
        views.ops_availability_edit,
        name="ops_availability_edit",
    ),
    path("ops/bookings/", views.ops_bookings, name="ops_bookings"),
    path(
        "ops/bookings/<int:booking_id>/status/",
        views.ops_booking_status,
        name="ops_booking_status",
    ),
]

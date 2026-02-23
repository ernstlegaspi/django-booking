from datetime import date, datetime

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.utils import timezone

from .models import Booking, Profile, Review, Service, Staff, StaffAvailability
from .services import get_available_slots


class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=True)
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "password1",
            "password2",
        )

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.first_name = self.cleaned_data.get("first_name", "")
        user.last_name = self.cleaned_data.get("last_name", "")
        if commit:
            user.save()
        return user


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["phone", "preferred_contact"]


class BookingStartForm(forms.Form):
    service = forms.ModelChoiceField(
        queryset=Service.objects.none(),
        empty_label="Select a service",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["service"].queryset = Service.objects.filter(is_active=True).order_by("name")


class BookingScheduleForm(forms.Form):
    staff = forms.ModelChoiceField(queryset=Staff.objects.none(), empty_label="Select a staff member")
    date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}),
        input_formats=["%Y-%m-%d"],
    )
    time = forms.ChoiceField(choices=(), label="Available Time")

    def __init__(self, service: Service, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.service = service
        self.fields["date"].widget.attrs["min"] = timezone.localdate().isoformat()

        staff_qs = Staff.objects.filter(is_active=True, services=service).select_related("user").distinct()
        self.fields["staff"].queryset = staff_qs
        self.fields["time"].choices = [("", "Select date and staff first")]

        selected_staff = None
        selected_date = None
        raw_staff = self.data.get("staff") or self.initial.get("staff")
        raw_date = self.data.get("date") or self.initial.get("date")

        if raw_staff:
            try:
                selected_staff = staff_qs.get(pk=int(raw_staff))
            except (TypeError, ValueError, Staff.DoesNotExist):
                selected_staff = None

        if raw_date:
            if isinstance(raw_date, date):
                selected_date = raw_date
            else:
                try:
                    selected_date = date.fromisoformat(str(raw_date))
                except ValueError:
                    selected_date = None

        if selected_staff and selected_date:
            slots = get_available_slots(
                staff=selected_staff,
                day=selected_date,
                duration_minutes=self.service.duration_minutes,
            )
            if slots:
                self.fields["time"].choices = [("", "Select time")] + [
                    (slot.strftime("%H:%M"), slot.strftime("%I:%M %p")) for slot in slots
                ]
            else:
                self.fields["time"].choices = [("", "No available slots for this date")]

    def clean(self):
        cleaned_data = super().clean()
        staff = cleaned_data.get("staff")
        day = cleaned_data.get("date")
        time_value = cleaned_data.get("time")
        if not staff or not day or not time_value:
            return cleaned_data

        if day < timezone.localdate():
            raise forms.ValidationError("Booking date cannot be in the past.")

        if not staff.services.filter(pk=self.service.pk).exists():
            raise forms.ValidationError("Selected staff member does not offer this service.")

        slots = get_available_slots(
            staff=staff,
            day=day,
            duration_minutes=self.service.duration_minutes,
        )
        slot_map = {slot.strftime("%H:%M"): slot for slot in slots}
        selected_slot = slot_map.get(time_value)
        if selected_slot is None:
            raise forms.ValidationError("Selected time slot is no longer available.")

        start_at = timezone.make_aware(
            datetime.combine(day, selected_slot),
            timezone.get_current_timezone(),
        )
        cleaned_data["start_at"] = start_at
        return cleaned_data


class BookingConfirmForm(forms.Form):
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 4, "placeholder": "Add special instructions (optional)"}),
    )
    pay_now = forms.BooleanField(
        required=False,
        label="Create Stripe payment intent now (optional)",
    )
    confirm = forms.BooleanField(label="I confirm this booking request")


class BookingCancelForm(forms.Form):
    cancellation_reason = forms.CharField(
        max_length=255,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Reason for cancellation"}),
    )


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ["rating", "comment"]
        widgets = {
            "comment": forms.Textarea(attrs={"rows": 4}),
        }


class ServiceForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = ["name", "description", "duration_minutes", "price", "is_active"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }


class StaffAvailabilityForm(forms.ModelForm):
    class Meta:
        model = StaffAvailability
        fields = ["staff", "weekday", "start_time", "end_time", "is_available"]
        widgets = {
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["staff"].queryset = Staff.objects.filter(is_active=True).select_related("user")


class BookingStatusForm(forms.ModelForm):
    class Meta:
        model = Booking
        fields = ["status", "cancellation_reason"]
        widgets = {
            "cancellation_reason": forms.TextInput(attrs={"placeholder": "Reason (required for cancel)"}),
        }

    def clean(self):
        cleaned_data = super().clean()
        status = cleaned_data.get("status")
        reason = cleaned_data.get("cancellation_reason", "").strip()
        if status == Booking.STATUS_CANCELED and not reason:
            self.add_error("cancellation_reason", "Cancellation reason is required.")
        return cleaned_data

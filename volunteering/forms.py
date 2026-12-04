
from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import Event, Shift, User, Zone


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        label="Username or email",
        widget=forms.TextInput(
            attrs={
                "autofocus": True,
                "autocomplete": "username",
            }
        ),
    )


class RegistrationForm(UserCreationForm):
    email = forms.EmailField()
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150, required=False)
    phone = forms.CharField(max_length=30, required=False)

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "An account with this email address already exists."
            )
        return email

    class Meta:
        model = User
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "phone",
        )

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.VOLUNTEER

        if commit:
            user.save()

        return user


class VolunteerForm(UserCreationForm):
    email = forms.EmailField()
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150, required=False)
    phone = forms.CharField(max_length=30, required=False)
    zone = forms.ModelChoiceField(
        queryset=Zone.objects.all(),
        required=False,
    )

    class Meta:
        model = User
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "phone",
            "zone",
        )

    def __init__(self, *args, **kwargs):
        self.editing = kwargs.get("instance") is not None
        super().__init__(*args, **kwargs)

        if self.editing:
            self.fields["password1"].required = False
            self.fields["password2"].required = False
            self.fields["password1"].help_text = (
                "Leave blank to keep the current password."
            )
            self.fields["password2"].help_text = ""

    def clean(self):
        cleaned = super().clean()

        if (
            self.editing
            and not cleaned.get("password1")
            and not cleaned.get("password2")
        ):
            self.cleaned_data.pop("password1", None)
            self.cleaned_data.pop("password2", None)

        return cleaned

    def clean_username(self):
        username = self.cleaned_data["username"]
        users = User.objects.filter(username=username)

        if self.editing:
            users = users.exclude(pk=self.instance.pk)

        if users.exists():
            raise forms.ValidationError(
                "A user with that username already exists."
            )

        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        users = User.objects.filter(email__iexact=email)

        if self.editing:
            users = users.exclude(pk=self.instance.pk)

        if users.exists():
            raise forms.ValidationError(
                "An account with this email address already exists."
            )

        return email

    def save(self, commit=True):
        if self.editing:
            user = forms.ModelForm.save(self, commit=False)
            password = self.cleaned_data.get("password1")

            if password:
                user.set_password(password)
        else:
            user = super().save(commit=False)

        user.role = User.Role.VOLUNTEER

        if commit:
            user.save()

        return user


class UserRoleForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("role", "zone")

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        zone = cleaned.get("zone")

        if role == User.Role.ZONE_LEAD and not zone:
            self.add_error(
                "zone",
                "A Zone Lead must be assigned to a zone.",
            )

        return cleaned


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = (
            "name",
            "description",
            "location",
            "start_at",
            "end_at",
            "zone",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "start_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "end_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
        }

    def __init__(self, *args, **kwargs):
        zone = kwargs.pop("zone", None)
        super().__init__(*args, **kwargs)

        if zone:
            self.fields["zone"].queryset = Zone.objects.filter(
                pk=zone.pk
            )
            self.fields["zone"].initial = zone


class ShiftForm(forms.ModelForm):
    class Meta:
        model = Shift
        fields = (
            "event",
            "title",
            "starts_at",
            "ends_at",
            "capacity",
            "instructions",
        )
        widgets = {
            "starts_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "ends_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
        }

    def __init__(self, *args, **kwargs):
        events = kwargs.pop("events", None)
        super().__init__(*args, **kwargs)

        if events is not None:
            self.fields["event"].queryset = events


class AssignmentRequestForm(forms.Form):
    shift = forms.ModelChoiceField(
        queryset=Shift.objects.none()
    )
    volunteer = forms.ModelChoiceField(
        queryset=User.objects.none(),
        required=False,
        label="Volunteer",
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["shift"].queryset = (
            Shift.objects.select_related("event")
            .order_by("starts_at")
        )

        if user.role == User.Role.VOLUNTEER:
            self.fields.pop("volunteer")
        else:
            volunteers = User.objects.filter(
                role=User.Role.VOLUNTEER,
                is_active=True,
            )

            if user.role == User.Role.ZONE_LEAD:
                volunteers = volunteers.filter(zone=user.zone)
                self.fields["shift"].queryset = (
                    self.fields["shift"].queryset.filter(
                        event__zone=user.zone
                    )
                )

            self.fields["volunteer"].queryset = volunteers.order_by(
                "first_name",
                "username",
            )

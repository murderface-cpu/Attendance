from datetime import datetime, time, timedelta

import django_filters
from django.db.models import Q

from ..models import DailyRecord, DeviceUser, Person, Punch, ShiftAssignment


class PersonFilter(django_filters.FilterSet):
    q = django_filters.CharFilter(method="search")

    class Meta:
        model = Person
        fields = ["department", "is_active"]

    def search(self, qs, name, value):
        return qs.filter(Q(name__icontains=value) | Q(external_id__icontains=value))


class DeviceUserFilter(django_filters.FilterSet):
    unmapped = django_filters.BooleanFilter(field_name="person", lookup_expr="isnull")

    class Meta:
        model = DeviceUser
        fields = ["device", "person"]


class PunchFilter(django_filters.FilterSet):
    unmapped = django_filters.BooleanFilter(field_name="person", lookup_expr="isnull")
    date_from = django_filters.DateFilter(method="filter_date_from")
    date_to = django_filters.DateFilter(method="filter_date_to")

    class Meta:
        model = Punch
        fields = ["person", "device", "source"]

    def _tz(self):
        return self.request.parser_context["view"].tenant.tz

    def filter_date_from(self, qs, name, value):
        return qs.filter(timestamp__gte=datetime.combine(value, time.min, tzinfo=self._tz()))

    def filter_date_to(self, qs, name, value):
        return qs.filter(timestamp__lt=datetime.combine(value + timedelta(days=1), time.min, tzinfo=self._tz()))


class AssignmentFilter(django_filters.FilterSet):
    active_on = django_filters.DateFilter(method="filter_active_on")

    class Meta:
        model = ShiftAssignment
        fields = ["person", "shift"]

    def filter_active_on(self, qs, name, value):
        return qs.filter(date_from__lte=value).filter(Q(date_to__isnull=True) | Q(date_to__gte=value))


class DailyRecordFilter(django_filters.FilterSet):
    date_from = django_filters.DateFilter(field_name="date", lookup_expr="gte")
    date_to = django_filters.DateFilter(field_name="date", lookup_expr="lte")
    department = django_filters.CharFilter(field_name="person__department")

    class Meta:
        model = DailyRecord
        fields = ["date", "person", "status"]

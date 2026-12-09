import django_filters
from django.db.models import Q

from ..models import DeviceUser, Person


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

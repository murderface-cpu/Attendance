import datetime

import pytest

from attendance import conf


def test_default_value():
    assert conf.get("WINDOW_BEFORE_MIN") == 240


def test_host_override(settings):
    settings.ATTENDANCE = {"WINDOW_BEFORE_MIN": 60}
    assert conf.get("WINDOW_BEFORE_MIN") == 60


def test_import_string_resolved(settings):
    settings.ATTENDANCE = {"TENANT_RESOLVER": "datetime.date"}
    assert conf.get("TENANT_RESOLVER") is datetime.date


def test_import_string_list_resolved(settings):
    settings.ATTENDANCE = {"AUTH_CLASSES": ["datetime.date", "datetime.time"]}
    assert conf.get("AUTH_CLASSES") == [datetime.date, datetime.time]


def test_unknown_setting():
    with pytest.raises(KeyError):
        conf.get("NOPE")

"""The fixed test code works only on a developer's own machine, for a channel that cannot send."""
import pytest

import server

LOCAL = 'mongodb://127.0.0.1:27017/?replicaSet=rs0'


@pytest.fixture
def dev(monkeypatch):
    monkeypatch.setattr(server, 'DEV_OTP_MODE', True)
    monkeypatch.setattr(server, 'DEV_OTP_CODE', '000000')
    monkeypatch.setattr(server, 'ON_RENDER', False)
    monkeypatch.setattr(server, 'MONGO_URL', LOCAL)
    monkeypatch.setattr(server, '_channel_configured', lambda channel: channel == 'email')
    monkeypatch.setattr(server.otp_service, 'generate_code', lambda: '482913')
    return monkeypatch


def test_phone_takes_the_test_code_and_email_a_real_one(dev):
    assert server._new_otp('phone') == '000000'
    assert server._new_otp('email') == '482913'


@pytest.mark.parametrize('name,value', [
    ('DEV_OTP_MODE', False),
    ('ON_RENDER', True),
    ('MONGO_URL', 'mongodb+srv://user:secret@cluster0.example.mongodb.net/?appName=x'),
    ('MONGO_URL', 'mongodb://localhost:secret@db.example.com:27017/app'),
    ('MONGO_URL', 'mongodb://127.0.0.1:27017,db.example.com:27017/app'),
    ('MONGO_URL', 'mongodb://localhost.example.com:27017/app'),
    ('_channel_configured', lambda channel: True),
])
def test_never_anywhere_else(dev, name, value):
    dev.setattr(server, name, value)
    assert server._new_otp('phone') == '482913'

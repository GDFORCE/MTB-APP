"""The fixed test code works only on a developer's own machine, for a channel that cannot send."""
import asyncio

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


SHARED = 'mongodb+srv://user:secret@cluster0.example.mongodb.net/?appName=x'


def test_a_tester_may_turn_it_on_for_the_shared_database(dev):
    dev.setattr(server, 'MONGO_URL', SHARED)
    assert server._new_otp('phone') == '482913'
    dev.setattr(server, 'DEV_OTP_SHARED_DB', True)
    assert server._new_otp('phone') == '000000'
    assert server._new_otp('phone', 'contact_change') == '000000'
    assert server._new_otp('email') == '482913'  # email can be sent
    # Never a way into an account that is already there, and never on the live server.
    for purpose in ('password_recovery', 'login_support'):
        assert server._new_otp('phone', purpose) == '482913'
    dev.setattr(server, 'ON_RENDER', True)
    assert server._new_otp('phone') == '482913'


def test_a_code_nobody_can_get_is_not_said_to_be_sent(dev):
    dev.setattr(server, 'MONGO_URL', SHARED)
    dev.setenv('MSG91_AUTHKEY', '')
    with pytest.raises(server.HTTPException) as refused:
        asyncio.run(server._deliver_otp('phone', '+919812345678', '482913'))
    assert refused.value.status_code == 503 and 'SMS is not set up' in refused.value.detail
    dev.setattr(server, 'DEV_OTP_SHARED_DB', True)
    asyncio.run(server._deliver_otp('phone', '+919812345678', '000000'))
    with pytest.raises(server.HTTPException):
        asyncio.run(server._deliver_otp('phone', '+919812345678', '482913', purpose='password_recovery'))

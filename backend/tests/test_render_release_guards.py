from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

import server


@pytest.mark.asyncio
@pytest.mark.parametrize('dev_otp,refresh_secret,message', [
    (False, '', 'separate JWT_SECRET'),
    (True, 'a' * 40, 'separate JWT_SECRET'),
])
async def test_render_rejects_unsafe_config_before_starting_workers(
    monkeypatch, dev_otp, refresh_secret, message
):
    monkeypatch.setattr(server, 'ON_RENDER', True)
    monkeypatch.setattr(server, 'DEV_OTP_MODE', dev_otp)
    monkeypatch.setenv('JWT_SECRET', 'a' * 40)
    monkeypatch.setenv('JWT_REFRESH_SECRET', refresh_secret)
    with pytest.raises(RuntimeError, match=message):
        await server.startup()


def test_the_test_code_never_works_on_render(monkeypatch):
    for name in ('ON_RENDER', 'DEV_OTP_MODE', 'DEV_OTP_SHARED_DB'):
        monkeypatch.setattr(server, name, True)
    for name in ('BREVO_API_KEY', 'MSG91_AUTHKEY'):
        monkeypatch.delenv(name, raising=False)
    for purpose in ('registration', 'contact_change', 'password_reset'):
        for channel in ('email', 'phone'):
            assert server._test_code_allowed(channel, purpose) is False


@pytest.mark.asyncio
async def test_render_disables_demo_seed_and_unverified_registration(monkeypatch):
    monkeypatch.setattr(server, 'ON_RENDER', True)
    monkeypatch.setattr(server, 'db', SimpleNamespace())
    transport = httpx.ASGITransport(app=server.app)
    async with httpx.AsyncClient(transport=transport, base_url='http://testserver') as client:
        assert (await client.post('/api/seed')).status_code == 404
        response = await client.post('/api/auth/register', json={
            'email': 'tester@example.com', 'password': 'example-long-password',
            'full_name': 'Test User', 'role': 'patient',
        })
        assert response.status_code == 404


@pytest.mark.asyncio
async def test_existing_demo_account_cannot_sign_in_or_use_session_on_render(monkeypatch):
    monkeypatch.setattr(server, 'ON_RENDER', True)
    monkeypatch.setattr(server, 'ALLOW_DEMO_LOGIN_ON_RENDER', False)
    monkeypatch.setattr(server, '_take_login_try', AsyncMock())
    monkeypatch.setattr(server, 'db', SimpleNamespace(users=SimpleNamespace(find_one=AsyncMock(return_value={
        'id': 'demo', 'email': 'sponsor@mtb.app', 'role': 'sponsor',
    }))))
    with pytest.raises(server.HTTPException) as login_error:
        await server.login(server.LoginIn(email='sponsor@mtb.app', password='example-long-password'), None)
    assert login_error.value.status_code == 401

    token = server.make_token('demo', 'sponsor', 'access')
    with pytest.raises(server.HTTPException) as session_error:
        await server.current_user(token)
    assert session_error.value.status_code == 401


def test_owner_can_allow_demo_accounts_on_render(monkeypatch):
    demo = {'email': 'pi@mtb.app'}
    monkeypatch.setattr(server, 'ON_RENDER', True)
    monkeypatch.setattr(server, 'ALLOW_DEMO_LOGIN_ON_RENDER', False)
    assert server._demo_account_on_render(demo) is True
    monkeypatch.setattr(server, 'ALLOW_DEMO_LOGIN_ON_RENDER', True)
    assert server._demo_account_on_render(demo) is False

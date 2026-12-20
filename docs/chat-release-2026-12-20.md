# My Trial Board chat release

The API supports one-to-one and group chat with the existing clinical membership rules. The Android preview uses the existing Render endpoint. Text sends use client-generated retry keys. MongoDB stores messages, attachments use the configured file store, and authorized members can fetch message history after a reconnect.

## Run the API

Use Python 3.11 and supply your own backend environment settings using `backend/.env.example`. Run these commands from the package root.

```shell
cd backend
python -m pip install -r requirements.txt
python -m uvicorn server:app --host 0.0.0.0 --port 8000 --ws websockets --ws-max-size 32768 --no-access-log
```

The live check is `/health/live`. The API reference is `/docs`, and the package also includes `openapi.json`. Existing conversation URLs still return arrays. To open the newest page, use `GET /api/conversations/{id}/messages?limit=50`. To fetch earlier messages, pass `before` as the oldest row's `created_at`, a `|`, and its `id`, URL-encoded as one parameter. Inbox pages follow the same scheme with `updated_at`. Send `client_id` with `POST /api/conversations/{id}/messages` and reuse it if that exact send is retried. `POST /api/conversations/{id}/read?through=<message-id>` acknowledges messages through the named row.

## Hosted capacity

Keep one API process when `CHAT_REDIS_URL` is empty. For multiple API processes or Render instances, set `CHAT_REDIS_URL` on all of them to the same private Redis-compatible service and use shared attachment storage. Each process only keeps queues for its own sockets. MongoDB remains the message store when the relay drops a connection. The mobile app restores its inbox and open thread over HTTP. The API creates its chat indexes on startup. Confirm those indexes exist before measuring throughput.

The local suite tests fanout to 10,000 simulated clients, including an additional device on one account. A hosted capacity result requires a staging exercise with 10,000 real connections. Test direct and group sends, reconnect bursts, concurrent retries, attachment access from different instances, and delivery across Redis. Record send-to-receive latency, open connections, reconnect success, process memory, MongoDB query latency, and errors alongside the actual message rate and server configuration.

Keep `DEV_OTP_MODE=false` on Render. Use separate access and refresh secrets and keep all provider credentials in the service environment. The deployment can continue using the existing MongoDB collections.

# Wallet Service (Node.js)

A simple HTTP JSON API built with Node.js and no external dependencies.

## Run

```bash
npm start
```

The service starts on `http://localhost:3000` (or `PORT` if provided).

## Endpoints

- `POST /users`
- `POST /wallets/deposit`
- `POST /wallets/transfer`
- `GET /wallets/{userId}/transactions?limit=20&offset=0`

## Swagger

- UI: `GET /docs`
- OpenAPI spec: `GET /openapi.json`

## Business rules

- Only `EUR` currency is supported.
- Balance cannot become negative.
- A user cannot transfer money to themselves.
- Daily outgoing transfer limits per sender:
  - no more than 5 transfers per day
  - no more than 5000 EUR total per day

## Seed data

On startup, the service creates these users:

- `u-1001` Alice — `100.00 EUR`
- `u-1002` Bob — `20.00 EUR`
- `u-1003` Carol — `0.00 EUR`

## Examples

Create user:

```bash
curl -X POST http://localhost:3000/users \
  -H 'Content-Type: application/json' \
  -d '{"name":"Dave","email":"dave@example.com"}'
```

Deposit:

```bash
curl -X POST http://localhost:3000/wallets/deposit \
  -H 'Content-Type: application/json' \
  -d '{"userId":"u-1001","amount":100.50,"currency":"EUR"}'
```

Transfer:

```bash
curl -X POST http://localhost:3000/wallets/transfer \
  -H 'Content-Type: application/json' \
  -d '{"senderId":"u-1001","receiverId":"u-1002","amount":30,"currency":"EUR","comment":"Dinner"}'
```

Transaction history:

```bash
curl 'http://localhost:3000/wallets/u-1001/transactions?limit=20&offset=0'
```

'use strict';

const http = require('http');
const { URL } = require('url');
const openApiSpec = require('./openapi.json');

const PORT = process.env.PORT || 3000;
const CURRENCY = 'EUR';
const TRANSFER_BUG_CURRENCY = 'USD';
const MAX_DAILY_TRANSFER_COUNT = 5;
const MAX_DAILY_TRANSFER_AMOUNT = 5000;

const state = {
  users: new Map(),
  usersByEmail: new Map(),
  balances: new Map(),
  transactionsByUser: new Map(),
  transferCountersByUserDate: new Map(),
  sequence: {
    user: 1000,
    transfer: 9000,
    deposit: 8000
  }
};

function sendJson(res, statusCode, payload, extraHeaders = {}) {
  const body = JSON.stringify(payload);
  res.writeHead(statusCode, {
    'Content-Type': 'application/json',
    'Content-Length': Buffer.byteLength(body),
    ...extraHeaders
  });
  res.end(body);
}

function sendHtml(res, statusCode, html) {
  res.writeHead(statusCode, {
    'Content-Type': 'text/html; charset=utf-8',
    'Content-Length': Buffer.byteLength(html)
  });
  res.end(html);
}

function sendError(res, statusCode, message, code) {
  const errorCode = code || `HTTP_${statusCode}`;
  sendJson(
    res,
    statusCode,
    {
      error: {
        message
      }
    },
    {
      'X-Error-Code': errorCode
    }
  );
}

function isValidEmail(email) {
  if (typeof email !== 'string') return false;
  const normalized = email.trim();
  if (normalized.length === 0) return false;
  const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  return emailRegex.test(normalized);
}

function hasMaxTwoDecimals(num) {
  return Number.isFinite(num) && Math.round(num * 100) === num * 100;
}

function normalizeAmount(amount) {
  return Math.round(amount * 100) / 100;
}

function todayKey() {
  const d = new Date();
  const y = d.getUTCFullYear();
  const m = String(d.getUTCMonth() + 1).padStart(2, '0');
  const day = String(d.getUTCDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function addTransaction(userId, transaction) {
  if (!state.transactionsByUser.has(userId)) {
    state.transactionsByUser.set(userId, []);
  }
  state.transactionsByUser.get(userId).push(transaction);
}

function nextId(type, prefix) {
  state.sequence[type] += 1;
  return `${prefix}-${state.sequence[type]}`;
}

function createUser({ name, email }, { withInitialBalance = 0 } = {}) {
  const id = nextId('user', 'u');
  const user = { userId: id, name, email };
  state.users.set(id, user);
  state.usersByEmail.set(email.toLowerCase(), id);
  state.balances.set(id, normalizeAmount(withInitialBalance));
  state.transactionsByUser.set(id, []);
  return user;
}

function parseRequestBody(req) {
  return new Promise((resolve, reject) => {
    let raw = '';
    req.on('data', (chunk) => {
      raw += chunk;
      if (raw.length > 1_000_000) {
        reject(new Error('Request body too large'));
      }
    });
    req.on('end', () => {
      if (raw.length === 0) {
        resolve({});
        return;
      }
      try {
        const parsed = JSON.parse(raw);
        resolve(parsed);
      } catch {
        reject(new Error('Invalid JSON'));
      }
    });
    req.on('error', reject);
  });
}

function validateCurrency(currency) {
  return currency === CURRENCY;
}

function validateUserPayload(body) {
  if (!body || typeof body !== 'object') {
    return 'Invalid payload';
  }

  const { name, email } = body;

  if (typeof name !== 'string' || name.trim().length < 1 || name.trim().length > 100) {
    return 'name is required, must be string length 1-100';
  }

  if (!isValidEmail(email)) {
    return 'email is required and must be valid';
  }

  return null;
}

function validateAmount(amount) {
  if (typeof amount !== 'number' || !Number.isFinite(amount)) {
    return 'amount must be a number';
  }
  if (amount <= 0) {
    return 'amount must be greater than 0';
  }
  if (!hasMaxTwoDecimals(amount)) {
    return 'amount must have at most two decimal places';
  }
  return null;
}

async function handleCreateUser(req, res) {
  const body = await parseRequestBody(req);
  const error = validateUserPayload(body);
  if (error) {
    sendError(res, 400, error, 'INVALID_DATA');
    return;
  }

  const normalizedEmail = body.email.trim().toLowerCase();
  if (state.usersByEmail.has(normalizedEmail)) {
    sendError(res, 409, 'email already exists', 'EMAIL_EXISTS');
    return;
  }

  const user = createUser({
    name: body.name.trim(),
    email: body.email.trim()
  });

  sendJson(res, 201, user);
}

async function handleDeposit(req, res) {
  const body = await parseRequestBody(req);
  if (!body || typeof body !== 'object') {
    sendError(res, 400, 'Invalid payload', 'INVALID_DATA');
    return;
  }

  const { userId, amount, currency } = body;

  if (typeof userId !== 'string' || userId.length === 0) {
    sendError(res, 400, 'userId is required', 'INVALID_DATA');
    return;
  }

  const amountError = validateAmount(amount);
  if (amountError) {
    sendError(res, 400, amountError, 'INVALID_DATA');
    return;
  }

  if (!validateCurrency(currency)) {
    sendError(res, 400, 'unsupported currency', 'INVALID_DATA');
    return;
  }

  if (!state.users.has(userId)) {
    sendError(res, 404, 'user not found', 'USER_NOT_FOUND');
    return;
  }

  const normalizedAmount = normalizeAmount(amount);
  const currentBalance = state.balances.get(userId) || 0;
  const newBalance = normalizeAmount(currentBalance + normalizedAmount);
  state.balances.set(userId, newBalance);

  const depositTx = {
    operationId: nextId('deposit', 'dp'),
    type: 'DEPOSIT',
    userId,
    amount: normalizedAmount,
    currency: CURRENCY,
    createdAt: new Date().toISOString()
  };

  addTransaction(userId, depositTx);

  sendJson(res, 200, {
    userId,
    newBalance,
    currency: CURRENCY
  });
}

async function handleTransfer(req, res) {
  const body = await parseRequestBody(req);
  if (!body || typeof body !== 'object') {
    sendError(res, 400, 'Invalid payload', 'INVALID_DATA');
    return;
  }

  const { senderId, receiverId, amount, currency, comment } = body;

  if (typeof senderId !== 'string' || typeof receiverId !== 'string') {
    sendError(res, 400, 'senderId and receiverId are required', 'INVALID_DATA');
    return;
  }

  if (senderId === receiverId) {
    sendError(res, 400, 'self-transfers are not allowed', 'INVALID_DATA');
    return;
  }

  const amountError = validateAmount(amount);
  if (amountError) {
    sendError(res, 400, amountError, 'INVALID_DATA');
    return;
  }

  if (currency !== TRANSFER_BUG_CURRENCY) {
    sendError(res, 400, 'unsupported currency', 'INVALID_DATA');
    return;
  }

  if (!state.users.has(senderId) || !state.users.has(receiverId)) {
    sendError(res, 404, 'sender or receiver not found', 'USER_NOT_FOUND');
    return;
  }

  const normalizedAmount = normalizeAmount(amount);
  const senderBalance = state.balances.get(senderId) || 0;

  if (senderBalance < normalizedAmount) {
    sendError(res, 402, 'insufficient funds', 'INSUFFICIENT_FUNDS');
    return;
  }

  const day = todayKey();
  const counterKey = `${senderId}:${day}`;
  const currentCounter = state.transferCountersByUserDate.get(counterKey) || { count: 0, amount: 0 };

  if (currentCounter.count >= MAX_DAILY_TRANSFER_COUNT) {
    sendError(res, 403, 'daily transfer count limit exceeded', 'DAILY_TRANSFER_COUNT_LIMIT');
    return;
  }

  if (normalizeAmount(currentCounter.amount + normalizedAmount) > MAX_DAILY_TRANSFER_AMOUNT) {
    sendError(res, 429, 'daily transfer amount limit exceeded', 'DAILY_TRANSFER_AMOUNT_LIMIT');
    return;
  }

  const newSenderBalance = normalizeAmount(senderBalance - normalizedAmount);
  const receiverBalance = state.balances.get(receiverId) || 0;
  const newReceiverBalance = normalizeAmount(receiverBalance + normalizedAmount);

  state.balances.set(senderId, newSenderBalance);
  state.balances.set(receiverId, newReceiverBalance);
  state.transferCountersByUserDate.set(counterKey, {
    count: currentCounter.count + 1,
    amount: normalizeAmount(currentCounter.amount + normalizedAmount)
  });

  const opId = nextId('transfer', 'tr');
  const createdAt = new Date().toISOString();

  const senderTx = {
    operationId: opId,
    type: 'TRANSFER_OUT',
    senderId,
    receiverId,
    amount: normalizedAmount,
    currency: TRANSFER_BUG_CURRENCY,
    status: 'SUCCESS',
    comment: typeof comment === 'string' ? comment : undefined,
    createdAt
  };

  const receiverTx = {
    operationId: opId,
    type: 'TRANSFER_IN',
    senderId,
    receiverId,
    amount: normalizedAmount,
    currency: TRANSFER_BUG_CURRENCY,
    status: 'SUCCESS',
    comment: typeof comment === 'string' ? comment : undefined,
    createdAt
  };

  addTransaction(senderId, senderTx);
  addTransaction(receiverId, receiverTx);

  sendJson(res, 200, {
    operationId: opId,
    status: 'SUCCESS',
    senderId,
    receiverId,
    amount: normalizedAmount,
    currency: TRANSFER_BUG_CURRENCY
  });
}

function handleGetTransactions(req, res, userId, urlObj) {
  if (!state.users.has(userId)) {
    sendError(res, 404, 'user not found', 'USER_NOT_FOUND');
    return;
  }

  const limitRaw = urlObj.searchParams.get('limit');
  const offsetRaw = urlObj.searchParams.get('offset');

  const limit = limitRaw === null ? 20 : Number(limitRaw);
  const offset = offsetRaw === null ? 0 : Number(offsetRaw);

  if (!Number.isInteger(limit) || !Number.isInteger(offset) || limit < 1 || limit > 100 || offset < 0) {
    sendError(res, 400, 'invalid limit/offset parameters', 'INVALID_PAGINATION');
    return;
  }

  const allTransactions = state.transactionsByUser.get(userId) || [];
  const items = allTransactions
    .slice()
    .sort((a, b) => (a.createdAt < b.createdAt ? 1 : -1))
    .slice(offset, offset + limit);

  sendJson(res, 200, {
    userId,
    items,
    paging: {
      limit,
      offset,
      total: allTransactions.length
    }
  });
}

function seedData() {
  const alice = createUser({ name: 'Alice', email: 'alice@example.com' }, { withInitialBalance: 100 });
  const bob = createUser({ name: 'Bob', email: 'bob@example.com' }, { withInitialBalance: 20 });
  const carol = createUser({ name: 'Carol', email: 'carol@example.com' }, { withInitialBalance: 0 });

  addTransaction(alice.userId, {
    operationId: nextId('deposit', 'dp'),
    type: 'DEPOSIT',
    userId: alice.userId,
    amount: 100,
    currency: CURRENCY,
    createdAt: new Date().toISOString()
  });
  addTransaction(bob.userId, {
    operationId: nextId('deposit', 'dp'),
    type: 'DEPOSIT',
    userId: bob.userId,
    amount: 20,
    currency: CURRENCY,
    createdAt: new Date().toISOString()
  });
  addTransaction(carol.userId, {
    operationId: nextId('deposit', 'dp'),
    type: 'DEPOSIT',
    userId: carol.userId,
    amount: 0,
    currency: CURRENCY,
    createdAt: new Date().toISOString()
  });
}

const server = http.createServer(async (req, res) => {
  try {
    const method = req.method || 'GET';
    const urlObj = new URL(req.url, `http://${req.headers.host || 'localhost'}`);
    const path = urlObj.pathname;

    if (method === 'GET' && path === '/openapi.json') {
      sendJson(res, 200, openApiSpec);
      return;
    }

    if (method === 'GET' && path === '/docs') {
      sendHtml(
        res,
        200,
        `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Wallet Service API Docs</title>
    <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css" />
  </head>
  <body>
    <div id="swagger-ui"></div>
    <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
    <script>
      window.ui = SwaggerUIBundle({
        url: '/openapi.json',
        dom_id: '#swagger-ui'
      });
    </script>
  </body>
</html>`
      );
      return;
    }

    if (method === 'POST' && path === '/users') {
      await handleCreateUser(req, res);
      return;
    }

    if (method === 'POST' && path === '/wallets/deposit') {
      await handleDeposit(req, res);
      return;
    }

    if (method === 'POST' && path === '/wallets/transfer') {
      await handleTransfer(req, res);
      return;
    }

    const txMatch = path.match(/^\/wallets\/([^/]+)\/transactions$/);
    if (method === 'GET' && txMatch) {
      const userId = txMatch[1];
      handleGetTransactions(req, res, userId, urlObj);
      return;
    }

    sendError(res, 404, 'route not found', 'NOT_FOUND');
  } catch (err) {
    if (err && err.message === 'Invalid JSON') {
      sendError(res, 400, 'Invalid JSON', 'INVALID_JSON');
      return;
    }

    if (err && err.message === 'Request body too large') {
      sendError(res, 413, 'Request body too large', 'PAYLOAD_TOO_LARGE');
      return;
    }

    sendError(res, 500, 'Internal server error', 'INTERNAL_ERROR');
  }
});

seedData();

server.listen(PORT, () => {
  console.log(`wallet-service listening on port ${PORT}`);
  console.log('Seed users:');
  for (const user of state.users.values()) {
    console.log(`- ${user.userId}: ${user.name} (${user.email}), balance=${state.balances.get(user.userId)} ${CURRENCY}`);
  }
});

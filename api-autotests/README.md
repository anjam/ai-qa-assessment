# API autotests (Kotlin + Spring Boot)

Проект для API-автотестов с:
- вручную реализованными DTO
- реализованным HTTP клиентом на Spring Boot (`RestClient`)

## Swagger
UI: `http://localhost:3000/docs`

Фактический JSON OpenAPI (по умолчанию):
- `http://localhost:3000/openapi.json`

## DTO
DTO уже реализованы в коде:
- `src/main/kotlin/com/unlimit/api/client/dto`

## Синхронизация со Swagger (опционально)
```bash
./gradlew regenerateApiArtifacts
```

Можно переопределить URL:
```bash
./gradlew regenerateApiArtifacts -PopenApiSpecUrl=http://localhost:3000/openapi.json
```

## Запуск тестов
```bash
./gradlew test
```

Во время `test` генерация не требуется.

Отдельный запуск реальных кейсов для `POST /users` из JSON:
```bash
./gradlew test --tests 'com.unlimit.api.tests.users.UsersPostFromJsonTest'
```

JSON тест-кейсов:
- `src/test/resources/testcases/users-post-test-cases.json`

## Allure отчет
Генерация HTML отчета:
```bash
./gradlew allureReport
```

Отчет будет в:
- `build/reports/allure-report/allureReport`

Логи каждого теста автоматически прикрепляются как вложение `test-log.txt`.

## Реализованный клиент
Класс:
- `com.unlimit.api.client.WalletServiceClient`

Базовый URL:
- `client.wallet-service.base-url` (по умолчанию `http://localhost:3000`)

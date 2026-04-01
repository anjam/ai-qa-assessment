# Wallet API — Test Automation Project

## Tech Stack
- **Language:** Kotlin 2.1, JVM 21
- **Build:** Gradle 8.8 (Kotlin DSL)
- **Test runner:** JUnit 5 (parameterized tests)
- **HTTP client:** REST Assured 5.5
- **Assertions:** AssertJ
- **Reporting:** Allure 2
- **JSON:** Jackson

## Project Structure
```
src/
  test/
    kotlin/com/unlimit/api/
      client/                          # REST Assured API client
        WalletApiRestAssuredClient.kt
      tests/
        support/                       # Shared infra: base class, models, extensions
          BaseJsonTest.kt
          TestCaseModels.kt
          TestLogExtension.kt
          RestAssuredTestLogFilter.kt
        users/                         # Tests per feature
        wallets/
    resources/
      testcases/                       # JSON-driven test case files
```

## Code Generation Rules

### 1. Everything is test code
ALL project code lives under `src/test/`. This project has NO production code.
Never place files in `src/main/kotlin` — the API client, models, and helpers are all test infrastructure.

### 2. No unnecessary frameworks
Do not add Spring Boot, Spring DI, or other heavy frameworks. This is a lightweight test project.
Dependencies: REST Assured, JUnit 5, Allure, AssertJ, Jackson — nothing more.

### 3. JSON test case format
Test cases are stored in `src/test/resources/testcases/<endpoint>-test-cases.json`.

**Structure rules:**
- `request.body` — nullable; used only for POST/PUT/PATCH requests
- `request.pathParams` — `Map<String, String>` for URL path parameters (e.g., `userId`)
- `request.queryParams` — `Map<String, Any>` for query parameters (e.g., `limit`, `offset`)
- `expectedResponse.body` — field-level checks; use `"$NOT_NULL$"` marker to assert field exists without value match
- Negative tests MUST include `expectedResponse.body.error.message` with the exact expected error string
- Never store LLM debug/metadata (`flags`, `debug`, `critic`) in test case files
- No magic placeholder strings like `"dynamic"` or `"x"` — use `null` for values to be injected at runtime

### 4. Assertions must be typed
Never assert on raw JSON strings with `contains("\"fieldName\"")`.
Always parse response body to `JsonNode` and use typed checks:
```kotlin
val json = mapper.readTree(response.body)
assertThat(json.has("userId")).withFailMessage("...").isTrue()
assertThat(json.path("status").asText()).isEqualTo("SUCCESS")
```

### 5. Preconditions must be validated
Every precondition step (create user, deposit, transfer) MUST assert its response status code.
A failed precondition must fail the test immediately with a clear message, not silently produce garbage data.
```kotlin
val resp = apiClient.createUser(name, email)
assertThat(resp.statusCode)
    .withFailMessage("Precondition failed: create user $email returned ${resp.statusCode}")
    .isEqualTo(201)
```

### 6. Tests must be independent and idempotent
- Tests that mutate state (deposit, transfer) MUST create fresh users via preconditions.
- Never rely on seed user balances being at initial values.
- Use `runId` (timestamp) to generate unique emails per test run.

### 7. API client rules
- All HTTP methods go through `WalletApiRestAssuredClient`.
- Never build JSON via string interpolation (`"""{"name":"$name"}"""`). Always use `ObjectMapper`/`JsonNode`.
- Never hardcode base URL. It is passed via `-Dbase.url=...` at launch. Run: `./gradlew test -Dbase.url=http://localhost:3000`
- Return raw `Response` from client methods; conversion to `ApiCallResult` happens in test classes.

### 8. Naming conventions
- Test class: `<Feature><Method>FromJsonTest` (e.g., `WalletDepositPostFromJsonTest`)
- Test method: `<feature><Method>Test` (e.g., `walletDepositPostTest`)
- JSON file: `<feature>-<method>-test-cases.json` (e.g., `wallet-deposit-post-test-cases.json`)
- Package: `com.unlimit.api.tests.<feature>` (e.g., `wallets`, `users`)

### 9. Allure annotations
Every test class must have: `@Epic("Wallet API")`, `@Feature`, `@Story`, `@DisplayName`.
Every API call and assertion block must be wrapped in `@Step`.

### 10. No dead code
Do not leave unused classes, constants, or imports. If a helper (e.g., `SeedUsers`) is not imported anywhere — delete it.

### 11. Test tags
- Every test class must have a `@Tag` annotation matching its feature: `@Tag("users")`, `@Tag("deposit")`, `@Tag("transfer")`, `@Tag("transactions")`.
- Run subset: `./gradlew test -Dbase.url=http://localhost:3000 -DincludeTags=deposit`

### 12. Retry for flaky tests
Use `retryOnFailure(maxRetries) { ... }` from `support/RetryExtension.kt` to wrap flaky integration test bodies. Do not use it by default — only for tests known to be flaky due to external dependencies.

---

## Commands

### `/qa-run`
Full QA pipeline for given requirements and Swagger URL.
See `.claude/commands/qa-run.md` for the complete step-by-step pipeline.

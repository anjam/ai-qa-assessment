package com.unlimit.api.tests.support

import com.fasterxml.jackson.databind.JsonNode
import com.fasterxml.jackson.databind.ObjectMapper
import com.fasterxml.jackson.databind.node.ObjectNode
import com.unlimit.api.client.WalletApiRestAssuredClient
import io.qameta.allure.Step
import org.assertj.core.api.Assertions.assertThat
import org.junit.jupiter.params.provider.Arguments
import java.util.stream.Stream

abstract class BaseJsonTest {

    companion object {
        val mapper: ObjectMapper = ObjectMapper().findAndRegisterModules()
    }

    protected val baseUrl: String = System.getProperty("base.url")
        ?: error("System property 'base.url' is required. Pass it via: ./gradlew test -Dbase.url=http://localhost:3000")
    protected val apiClient: WalletApiRestAssuredClient = WalletApiRestAssuredClient(baseUrl, listOf(RestAssuredTestLogFilter()))
    protected val runId: String = System.currentTimeMillis().toString()

    protected abstract val testCasesResource: String

    fun cases(): Stream<Arguments> {
        val raw = javaClass.classLoader.getResourceAsStream(testCasesResource)
            ?: error("Resource not found: $testCasesResource")
        val payload = mapper.readValue(raw, TestCasesPayload::class.java)
        TestLog.info("Loaded ${payload.testCases.size} test-cases from $testCasesResource")
        return payload.testCases.stream().map { tc ->
            Arguments.of(tc.id, tc.title, tc)
        }
    }

    @Step("Send POST {endpoint}")
    protected fun postResponse(endpoint: String, body: JsonNode): ApiCallResult {
        val response = apiClient.postJson(endpoint, body)
        return ApiCallResult(
            statusCode = response.statusCode,
            body = response.body.asString()
        )
    }

    @Step("Assert status code")
    protected fun assertStatusCode(tc: TestCase, response: ApiCallResult) {
        assertThat(response.statusCode)
            .withFailMessage("Expected status ${tc.expectedResponse.statusCode} but got ${response.statusCode}. Body: ${response.body}")
            .isEqualTo(tc.expectedResponse.statusCode)
    }

    @Step("Assert response body")
    protected fun assertBody(tc: TestCase, response: ApiCallResult, requestBody: JsonNode?) {
        assertThat(response.body).isNotBlank()
        val json = mapper.readTree(response.body)
        assertResponseStructure(tc, json)
        assertBodyFields(tc, json, requestBody)
    }

    @Step("Assert response structure")
    protected open fun assertResponseStructure(tc: TestCase, json: JsonNode) {
        if (tc.expectedResponse.status.equals("SUCCESS", ignoreCase = true)) {
            assertThat(json.has("userId"))
                .withFailMessage("Expected 'userId' in SUCCESS response but it was missing. Body: $json")
                .isTrue()
        } else if (tc.expectedResponse.status.equals("ERROR", ignoreCase = true)) {
            assertThat(json.has("error"))
                .withFailMessage("Expected 'error' in ERROR response but it was missing. Body: $json")
                .isTrue()
        }
    }

    @Step("Assert response body fields")
    protected fun assertBodyFields(tc: TestCase, actualBody: JsonNode, requestBody: JsonNode?) {
        val expectedBody = tc.expectedResponse.body ?: return
        if (!expectedBody.isObject) return

        expectedBody.fields().forEach { (key, expectedValue) ->
            val actualValue = actualBody.path(key)
            assertThat(actualValue.isMissingNode)
                .withFailMessage("Expected field '$key' in response body but it was missing")
                .isFalse()
            when {
                expectedValue.asText() == FIELD_EXISTS_MARKER -> {
                    assertThat(actualValue.isNull)
                        .withFailMessage("Field '$key' should not be null")
                        .isFalse()
                }
                expectedValue.isObject -> {
                    expectedValue.fields().forEach { (nestedKey, nestedExpected) ->
                        val nestedActual = actualValue.path(nestedKey)
                        assertThat(nestedActual.isMissingNode)
                            .withFailMessage("Expected nested field '$key.$nestedKey' but it was missing")
                            .isFalse()
                        if (nestedExpected.asText() != FIELD_EXISTS_MARKER) {
                            assertThat(nestedActual.asText())
                                .withFailMessage("Field '$key.$nestedKey': expected <${nestedExpected.asText()}> but was <${nestedActual.asText()}>")
                                .isEqualTo(nestedExpected.asText())
                        }
                    }
                }
                requestBody != null && requestBody.has(key) -> {
                    val sentValue = requestBody.path(key)
                    assertThat(actualValue)
                        .withFailMessage("Field '$key': expected <$sentValue> (from request) but was <$actualValue>")
                        .isEqualTo(sentValue)
                }
                else -> {
                    assertThat(actualValue)
                        .withFailMessage("Field '$key': expected <$expectedValue> but was <$actualValue>")
                        .isEqualTo(expectedValue)
                }
            }
        }
    }

    protected fun buildRequestBody(tc: TestCase): JsonNode {
        val original = tc.request.body ?: return mapper.createObjectNode()
        if (original !is ObjectNode || !original.has("email")) {
            return original
        }
        if (shouldSkipEmailUniquify(tc)) {
            return original
        }
        val email = original.path("email").asText()
        val patchedEmail = uniquifyEmail(email, tc.id)
        val copy = original.deepCopy<ObjectNode>()
        copy.put("email", patchedEmail)
        return copy
    }

    protected open fun shouldSkipEmailUniquify(tc: TestCase): Boolean = false

    protected fun uniquifyEmail(email: String, caseId: String): String {
        val at = email.indexOf('@')
        if (at <= 0) return email
        val local = email.substring(0, at)
        val domain = email.substring(at + 1)
        return "$local+$caseId-$runId@$domain"
    }

    protected fun extractEmail(action: String): String? {
        val regex = Regex("[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}")
        return regex.find(action)?.value
    }
}

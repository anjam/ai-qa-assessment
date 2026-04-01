package com.unlimit.api.tests.users

import com.unlimit.api.tests.support.ApiCallResult
import com.unlimit.api.tests.support.BaseJsonTest
import com.unlimit.api.tests.support.TestCase
import com.unlimit.api.tests.support.TestLog
import com.unlimit.api.tests.support.TestLogExtension
import com.fasterxml.jackson.databind.JsonNode
import io.qameta.allure.Epic
import io.qameta.allure.Feature
import io.qameta.allure.Step
import io.qameta.allure.Story
import io.qameta.allure.junit5.AllureJunit5
import org.assertj.core.api.Assertions.assertThat
import org.junit.jupiter.api.DisplayName
import org.junit.jupiter.api.Tag
import org.junit.jupiter.api.TestInstance
import org.junit.jupiter.api.extension.ExtendWith
import org.junit.jupiter.params.ParameterizedTest
import org.junit.jupiter.params.provider.MethodSource

@Epic("Wallet API")
@Feature("Users")
@Story("POST /users")
@Tag("users")
@DisplayName("POST /users from JSON test-cases")
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
@ExtendWith(AllureJunit5::class, TestLogExtension::class)
class UsersPostFromJsonTest : BaseJsonTest() {

    override val testCasesResource = "testcases/users-post-test-cases.json"

    override fun shouldSkipEmailUniquify(tc: TestCase): Boolean =
        tc.expectedResponse.statusCode == 409

    @ParameterizedTest(name = "{1}")
    @MethodSource("cases")
    fun usersPostTest(caseId: String, title: String, tc: TestCase) {
        TestLog.info("Run case: id=$caseId title=$title type=${tc.type}")
        runPreconditions(tc)

        val requestBody = buildRequestBody(tc)
        val response = createUser(requestBody)

        assertStatusCode(tc, response)
        assertBody(tc, response, requestBody)
    }

    @Step("Create user")
    private fun createUser(body: JsonNode): ApiCallResult {
        val response = apiClient.createUser(body)
        return ApiCallResult(
            statusCode = response.statusCode,
            body = response.body.asString()        )
    }

    override fun assertResponseStructure(tc: TestCase, json: JsonNode) {
        if (tc.expectedResponse.status.equals("SUCCESS", ignoreCase = true)) {
            assertThat(json.has("userId"))
                .withFailMessage("Expected 'userId' in response: $json")
                .isTrue()
            assertThat(json.has("email"))
                .withFailMessage("Expected 'email' in response: $json")
                .isTrue()
        } else if (tc.expectedResponse.status.equals("ERROR", ignoreCase = true)) {
            assertThat(json.has("error"))
                .withFailMessage("Expected 'error' in response: $json")
                .isTrue()
        }
    }

    @Step("Run preconditions for test case")
    private fun runPreconditions(tc: TestCase) {
        tc.preconditions.forEach { precondition ->
            val action = precondition.request.action.lowercase()
            TestLog.info("Precondition ${precondition.id}: ${precondition.title}")
            if ("already exists" in precondition.title.lowercase() || "create/setup user" in action) {
                val setupEmail = extractEmail(precondition.request.action)
                    ?: tc.request.body?.path("email")?.asText(null)
                if (setupEmail != null) {
                    val setupBody = mapper.createObjectNode()
                        .put("name", "Setup User")
                        .put("email", setupEmail)
                    val result = createUser(setupBody)
                    assertThat(result.statusCode)
                        .withFailMessage("Precondition failed: create user $setupEmail returned ${result.statusCode}. Body: ${result.body}")
                        .isIn(201, 409)
                    TestLog.info("Precondition setup create user: email=$setupEmail status=${result.statusCode}")
                }
            }
        }
    }
}

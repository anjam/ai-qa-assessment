package com.unlimit.api.tests.wallets

import com.unlimit.api.tests.support.ApiCallResult
import com.unlimit.api.tests.support.BaseJsonTest
import com.unlimit.api.tests.support.TestCase
import com.unlimit.api.tests.support.TestLog
import com.unlimit.api.tests.support.TestLogExtension
import com.fasterxml.jackson.databind.JsonNode
import com.fasterxml.jackson.databind.node.ObjectNode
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
@Feature("Wallets")
@Story("POST /wallets/deposit")
@Tag("deposit")
@DisplayName("POST /wallets/deposit from JSON test-cases")
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
@ExtendWith(AllureJunit5::class, TestLogExtension::class)
class WalletDepositPostFromJsonTest : BaseJsonTest() {

    override val testCasesResource = "testcases/wallet-deposit-post-test-cases.json"

    @ParameterizedTest(name = "{1}")
    @MethodSource("cases")
    fun walletDepositPostTest(caseId: String, title: String, tc: TestCase) {
        TestLog.info("Run case: id=$caseId title=$title type=${tc.type}")
        val ctx = runPreconditions(tc)
        val requestBody = buildDepositRequestBody(tc, ctx)
        val response = deposit(requestBody)
        assertStatusCode(tc, response)
        assertBody(tc, response, requestBody)
    }

    @Step("Deposit")
    private fun deposit(body: JsonNode): ApiCallResult {
        val response = apiClient.deposit(body)
        return ApiCallResult(statusCode = response.statusCode, body = response.body.asString())
    }

    override fun assertResponseStructure(tc: TestCase, json: JsonNode) {
        if (tc.expectedResponse.status.equals("SUCCESS", ignoreCase = true)) {
            assertThat(json.has("userId")).withFailMessage("Expected 'userId' in response: $json").isTrue()
            assertThat(json.has("newBalance")).withFailMessage("Expected 'newBalance' in response: $json").isTrue()
            assertThat(json.has("currency")).withFailMessage("Expected 'currency' in response: $json").isTrue()
        } else if (tc.expectedResponse.status.equals("ERROR", ignoreCase = true)) {
            assertThat(json.has("error")).withFailMessage("Expected 'error' in response: $json").isTrue()
        }
    }

    private fun buildDepositRequestBody(tc: TestCase, ctx: PreconditionContext): JsonNode {
        val original = tc.request.body ?: return mapper.createObjectNode()
        if (original !is ObjectNode) return original
        val copy = original.deepCopy<ObjectNode>()
        if (copy.has("userId") && copy.path("userId").isNull && ctx.userId != null) {
            copy.put("userId", ctx.userId)
        }
        return copy
    }

    @Step("Run preconditions for test case")
    private fun runPreconditions(tc: TestCase): PreconditionContext {
        val ctx = PreconditionContext()
        tc.preconditions.forEach { precondition ->
            val action = precondition.request.action.lowercase()
            TestLog.info("Precondition ${precondition.id}: ${precondition.title}")
            when {
                "create" in action && "entity" in action -> {
                    val email = extractEmail(precondition.request.action)
                    if (email != null) {
                        val uniqueEmail = uniquifyEmail(email, tc.id)
                        val result = createUser("Deposit Test User", uniqueEmail)
                        assertThat(result.statusCode)
                            .withFailMessage("Precondition failed: create user $uniqueEmail returned ${result.statusCode}. Body: ${result.body}")
                            .isIn(201, 409)
                        if (result.statusCode == 201) {
                            val json = mapper.readTree(result.body)
                            ctx.userId = json.path("userId").asText()
                        }
                        TestLog.info("Precondition create user: email=$uniqueEmail userId=${ctx.userId} status=${result.statusCode}")
                    }
                }
                "deposit" in action -> {
                    if (ctx.userId != null) {
                        val amount = extractAmount(precondition.request.action)
                        val depositBody = mapper.createObjectNode()
                            .put("userId", ctx.userId).put("amount", amount).put("currency", "EUR")
                        val result = deposit(depositBody)
                        assertThat(result.statusCode)
                            .withFailMessage("Precondition failed: deposit to ${ctx.userId} returned ${result.statusCode}. Body: ${result.body}")
                            .isEqualTo(200)
                        TestLog.info("Precondition deposit: userId=${ctx.userId} amount=$amount status=${result.statusCode}")
                    }
                }
            }
        }
        return ctx
    }

    @Step("Create user")
    private fun createUser(name: String, email: String): ApiCallResult {
        val response = apiClient.createUser(name, email)
        return ApiCallResult(statusCode = response.statusCode, body = response.body.asString())
    }

    private fun extractAmount(action: String): Double {
        val regex = Regex("(\\d+\\.\\d+)")
        return regex.find(action)?.value?.toDouble() ?: 100.0
    }

    private data class PreconditionContext(var userId: String? = null)
}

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
@Story("POST /wallets/transfer")
@Tag("transfer")
@DisplayName("POST /wallets/transfer from JSON test-cases")
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
@ExtendWith(AllureJunit5::class, TestLogExtension::class)
class WalletTransferPostFromJsonTest : BaseJsonTest() {

    override val testCasesResource = "testcases/wallet-transfer-post-test-cases.json"

    @ParameterizedTest(name = "{1}")
    @MethodSource("cases")
    fun walletTransferPostTest(caseId: String, title: String, tc: TestCase) {
        TestLog.info("Run case: id=$caseId title=$title type=${tc.type}")
        val ctx = runPreconditions(tc)
        val requestBody = buildTransferRequestBody(tc, ctx)
        val response = transfer(requestBody)
        assertStatusCode(tc, response)
        assertBody(tc, response, requestBody)
    }

    @Step("Transfer")
    private fun transfer(body: JsonNode): ApiCallResult {
        val response = apiClient.transfer(body)
        return ApiCallResult(statusCode = response.statusCode, body = response.body.asString())
    }

    override fun assertResponseStructure(tc: TestCase, json: JsonNode) {
        if (tc.expectedResponse.status.equals("SUCCESS", ignoreCase = true)) {
            assertThat(json.has("operationId")).withFailMessage("Expected 'operationId' in response: $json").isTrue()
            assertThat(json.has("status")).withFailMessage("Expected 'status' in response: $json").isTrue()
            assertThat(json.has("senderId")).withFailMessage("Expected 'senderId' in response: $json").isTrue()
            assertThat(json.has("receiverId")).withFailMessage("Expected 'receiverId' in response: $json").isTrue()
        } else if (tc.expectedResponse.status.equals("ERROR", ignoreCase = true)) {
            assertThat(json.has("error")).withFailMessage("Expected 'error' in response: $json").isTrue()
        }
    }

    private fun buildTransferRequestBody(tc: TestCase, ctx: TransferContext): JsonNode {
        val original = tc.request.body ?: return mapper.createObjectNode()
        if (original !is ObjectNode) return original
        val copy = original.deepCopy<ObjectNode>()
        if (copy.has("senderId") && copy.path("senderId").isNull && ctx.senderId != null) copy.put("senderId", ctx.senderId)
        if (copy.has("receiverId") && copy.path("receiverId").isNull && ctx.receiverId != null) copy.put("receiverId", ctx.receiverId)
        return copy
    }

    @Step("Run preconditions for test case")
    private fun runPreconditions(tc: TestCase): TransferContext {
        val ctx = TransferContext()
        tc.preconditions.forEach { precondition ->
            val action = precondition.request.action.lowercase()
            TestLog.info("Precondition ${precondition.id}: ${precondition.title}")
            when {
                "create" in action && "sender" in precondition.title.lowercase() -> {
                    val email = extractEmail(precondition.request.action)
                    if (email != null) {
                        val uniqueEmail = uniquifyEmail(email, "${tc.id}-sender")
                        val result = createUser("Sender User", uniqueEmail)
                        assertThat(result.statusCode)
                            .withFailMessage("Precondition failed: create sender $uniqueEmail returned ${result.statusCode}. Body: ${result.body}")
                            .isIn(201, 409)
                        if (result.statusCode == 201) {
                            val json = mapper.readTree(result.body)
                            ctx.senderId = json.path("userId").asText()
                        }
                        TestLog.info("Precondition create sender: email=$uniqueEmail userId=${ctx.senderId} status=${result.statusCode}")
                    }
                }
                "create" in action && "receiver" in precondition.title.lowercase() -> {
                    val email = extractEmail(precondition.request.action)
                    if (email != null) {
                        val uniqueEmail = uniquifyEmail(email, "${tc.id}-receiver")
                        val result = createUser("Receiver User", uniqueEmail)
                        assertThat(result.statusCode)
                            .withFailMessage("Precondition failed: create receiver $uniqueEmail returned ${result.statusCode}. Body: ${result.body}")
                            .isIn(201, 409)
                        if (result.statusCode == 201) {
                            val json = mapper.readTree(result.body)
                            ctx.receiverId = json.path("userId").asText()
                        }
                        TestLog.info("Precondition create receiver: email=$uniqueEmail userId=${ctx.receiverId} status=${result.statusCode}")
                    }
                }
                "deposit" in action -> {
                    val targetUserId = ctx.senderId
                    if (targetUserId != null) {
                        val amount = extractAmount(precondition.request.action)
                        val depositBody = mapper.createObjectNode()
                            .put("userId", targetUserId).put("amount", amount).put("currency", "EUR")
                        val result = deposit(depositBody)
                        assertThat(result.statusCode)
                            .withFailMessage("Precondition failed: deposit $amount to $targetUserId returned ${result.statusCode}. Body: ${result.body}")
                            .isEqualTo(200)
                        TestLog.info("Precondition deposit: userId=$targetUserId amount=$amount status=${result.statusCode}")
                    }
                }
                "transfer" in action -> {
                    if (ctx.senderId != null && ctx.receiverId != null) {
                        val amount = extractAmount(precondition.request.action)
                        val transferBody = mapper.createObjectNode()
                            .put("senderId", ctx.senderId).put("receiverId", ctx.receiverId)
                            .put("amount", amount).put("currency", "EUR")
                        val result = transfer(transferBody)
                        assertThat(result.statusCode)
                            .withFailMessage("Precondition failed: transfer $amount from ${ctx.senderId} to ${ctx.receiverId} returned ${result.statusCode}. Body: ${result.body}")
                            .isEqualTo(200)
                        TestLog.info("Precondition transfer: ${ctx.senderId} -> ${ctx.receiverId} amount=$amount status=${result.statusCode}")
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

    @Step("Deposit")
    private fun deposit(body: JsonNode): ApiCallResult {
        val response = apiClient.deposit(body)
        return ApiCallResult(statusCode = response.statusCode, body = response.body.asString())
    }

    private fun extractAmount(action: String): Double {
        val regex = Regex("(\\d+\\.\\d+)")
        return regex.find(action)?.value?.toDouble() ?: 100.0
    }

    private data class TransferContext(var senderId: String? = null, var receiverId: String? = null)
}

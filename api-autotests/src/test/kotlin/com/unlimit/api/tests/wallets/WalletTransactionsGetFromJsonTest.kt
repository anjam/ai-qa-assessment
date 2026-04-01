package com.unlimit.api.tests.wallets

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
@Feature("Wallets")
@Story("GET /wallets/{userId}/transactions")
@Tag("transactions")
@DisplayName("GET /wallets/{userId}/transactions from JSON test-cases")
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
@ExtendWith(AllureJunit5::class, TestLogExtension::class)
class WalletTransactionsGetFromJsonTest : BaseJsonTest() {

    override val testCasesResource = "testcases/wallet-transactions-get-test-cases.json"

    @ParameterizedTest(name = "{1}")
    @MethodSource("cases")
    fun walletTransactionsGetTest(caseId: String, title: String, tc: TestCase) {
        TestLog.info("Run case: id=$caseId title=$title type=${tc.type}")
        val userId = tc.request.pathParams["userId"] ?: error("pathParams.userId is required")
        val response = getTransactions(userId, tc.request.queryParams)
        assertStatusCode(tc, response)
        assertBody(tc, response, null)
    }

    @Step("Get transactions for user {userId}")
    private fun getTransactions(userId: String, queryParams: Map<String, Any>): ApiCallResult {
        val response = apiClient.getTransactions(userId, queryParams)
        return ApiCallResult(statusCode = response.statusCode, body = response.body.asString())
    }

    override fun assertResponseStructure(tc: TestCase, json: JsonNode) {
        if (tc.expectedResponse.status.equals("SUCCESS", ignoreCase = true)) {
            assertThat(json.has("userId")).withFailMessage("Expected 'userId' in response: $json").isTrue()
            assertThat(json.has("items")).withFailMessage("Expected 'items' in response: $json").isTrue()
            assertThat(json.has("paging")).withFailMessage("Expected 'paging' in response: $json").isTrue()
        } else if (tc.expectedResponse.status.equals("ERROR", ignoreCase = true)) {
            assertThat(json.has("error")).withFailMessage("Expected 'error' in response: $json").isTrue()
        }
    }
}

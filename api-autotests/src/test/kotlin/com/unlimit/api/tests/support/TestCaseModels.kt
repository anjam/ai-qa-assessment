package com.unlimit.api.tests.support

import com.fasterxml.jackson.annotation.JsonIgnoreProperties
import com.fasterxml.jackson.annotation.JsonProperty
import com.fasterxml.jackson.databind.JsonNode

const val FIELD_EXISTS_MARKER = "\$NOT_NULL\$"

@JsonIgnoreProperties(ignoreUnknown = true)
data class TestCasesPayload(
    @JsonProperty("test_cases")
    val testCases: List<TestCase>
)

@JsonIgnoreProperties(ignoreUnknown = true)
data class TestCase(
    val id: String,
    val endpoint: String,
    val method: String,
    val title: String,
    val type: String,
    val preconditions: List<TestPrecondition> = emptyList(),
    val request: TestRequest,
    val expectedResponse: ExpectedResponse
)

@JsonIgnoreProperties(ignoreUnknown = true)
data class TestPrecondition(
    val id: String = "",
    val title: String = "",
    val request: PreconditionRequest = PreconditionRequest(),
    val expectedResponse: ExpectedResponse = ExpectedResponse()
)

@JsonIgnoreProperties(ignoreUnknown = true)
data class PreconditionRequest(
    val action: String = ""
)

@JsonIgnoreProperties(ignoreUnknown = true)
data class TestRequest(
    val body: JsonNode? = null,
    val pathParams: Map<String, String> = emptyMap(),
    val queryParams: Map<String, Any> = emptyMap()
)

@JsonIgnoreProperties(ignoreUnknown = true)
data class ExpectedResponse(
    val statusCode: Int = 0,
    val status: String = "",
    val body: JsonNode? = null
)

data class ApiCallResult(
    val statusCode: Int,
    val body: String
)

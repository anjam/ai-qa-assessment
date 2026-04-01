package com.unlimit.api.client

import com.fasterxml.jackson.databind.JsonNode
import com.fasterxml.jackson.databind.ObjectMapper
import io.restassured.RestAssured.given
import io.restassured.filter.Filter
import io.restassured.http.ContentType
import io.restassured.response.Response
import io.restassured.specification.RequestSpecification

class WalletApiRestAssuredClient(
    private val baseUrl: String,
    private val filters: List<Filter> = emptyList()
) {
    private val mapper = ObjectMapper()

    fun postJson(endpoint: String, body: JsonNode): Response =
        baseSpec()
            .body(body.toString())
            .`when`()
            .post(endpoint)
            .then()
            .extract()
            .response()

    fun createUser(body: JsonNode): Response =
        postJson("/users", body)

    fun createUser(name: String, email: String): Response {
        val body = mapper.createObjectNode()
            .put("name", name)
            .put("email", email)
        return postJson("/users", body)
    }

    fun deposit(body: JsonNode): Response =
        postJson("/wallets/deposit", body)

    fun transfer(body: JsonNode): Response =
        postJson("/wallets/transfer", body)

    fun getTransactions(userId: String, queryParams: Map<String, Any?> = emptyMap()): Response {
        val spec = baseSpec()
        queryParams.forEach { (key, value) ->
            if (value != null) spec.queryParam(key, value)
        }
        return spec
            .`when`()
            .get("/wallets/$userId/transactions")
            .then()
            .extract()
            .response()
    }

    private fun baseSpec(): RequestSpecification {
        val spec = given()
            .baseUri(baseUrl)
            .contentType(ContentType.JSON)
        filters.forEach { spec.filter(it) }
        return spec
    }
}

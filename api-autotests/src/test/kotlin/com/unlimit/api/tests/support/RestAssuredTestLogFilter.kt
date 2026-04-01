package com.unlimit.api.tests.support

import io.restassured.filter.Filter
import io.restassured.filter.FilterContext
import io.restassured.response.Response
import io.restassured.specification.FilterableRequestSpecification
import io.restassured.specification.FilterableResponseSpecification

class RestAssuredTestLogFilter : Filter {
    override fun filter(
        requestSpec: FilterableRequestSpecification,
        responseSpec: FilterableResponseSpecification,
        ctx: FilterContext
    ): Response {
        TestLog.info("HTTP REQUEST: ${requestSpec.method} ${requestSpec.uri}")
        TestLog.info("HTTP REQUEST HEADERS: ${requestSpec.headers}")
        val requestBody = try {
            requestSpec.getBody<Any>()?.toString()
        } catch (_: Exception) {
            null
        }
        if (!requestBody.isNullOrBlank()) {
            TestLog.info("HTTP REQUEST BODY: $requestBody")
        }

        val response = ctx.next(requestSpec, responseSpec)

        TestLog.info("HTTP RESPONSE: status=${response.statusCode}")
        TestLog.info("HTTP RESPONSE HEADERS: ${response.headers}")
        TestLog.info("HTTP RESPONSE BODY: ${response.body.asString()}")

        return response
    }
}
